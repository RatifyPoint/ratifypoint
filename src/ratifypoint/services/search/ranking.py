"""Hybrid retrieval over disposable indexes. Only selected sources are searched."""

import json
import re
import sqlite3
from collections import defaultdict
from contextlib import ExitStack
from dataclasses import dataclass, replace
from functools import cached_property
from pathlib import Path

from .config import ARCHIVE_LIMIT, ARCHIVE_MIN_SIMILARITY, EXCERPT_CHARS
from .excerpts import anchor, excerpt
from .hybrid import Query, scores
from .index import searchable, snapshot
from .reading import Citation
from .source import Source

POOL = 100
VERSION = re.compile(r"(?<![\d.])v?(\d+\.\d+(?:\.\d+)*)(?!\w|\.\d)", re.I)


@dataclass(frozen=True)
class Hit:
    citation: Citation
    start: int
    body: str
    section: str
    location: str
    score: float
    matching: bool
    modified: int
    metadata: str
    exact: bool = False
    match_offset: int = 0
    ordinal: int = 0
    document_chars: int = 0

    @cached_property
    def preview(self) -> str:
        return excerpt(self.body, self.match_offset)

    @property
    def identity(self) -> str:
        return self.citation.span(self.start, self.start + len(self.body))


@dataclass(frozen=True)
class Results:
    hits: list[Hit]
    warnings: list[str]
    more: bool = False


def versions(text: str) -> set[str]:
    return set(VERSION.findall(text.replace("_", " ")))


def search_source(
    source: Source,
    db: sqlite3.Connection,
    query: Query,
    limit: int,
    warnings: list[str],
) -> list[Hit]:
    if not searchable(db, source.alias, warnings):
        return []
    for path, warning in db.execute(
        "SELECT path,warning FROM files WHERE warning<>'' ORDER BY path"
    ):
        warnings.append(f"{source.alias}/{path}: {warning}")
    if not query.text:
        newest = db.execute(
            """SELECT spans.*,revision,modified,metadata
                   FROM spans JOIN files USING(path)
                     WHERE start=0 ORDER BY modified DESC,path LIMIT ?""",
            (limit,),
        )
        return [
            Hit(
                Citation(source, r["path"], r["revision"]),
                r["start"],
                r["body"],
                r["section"],
                r["location"],
                r["modified"],
                True,
                r["modified"],
                r["metadata"],
            )
            for r in newest
        ]

    matches = scores(db, query, ARCHIVE_MIN_SIMILARITY, limit, source.alias, warnings)
    if not matches:
        return []
    hits: list[Hit] = []
    requested = versions(query.text)
    rows = db.execute(
        """SELECT spans.*,revision,modified,metadata
                   FROM spans JOIN files USING(path)
                       WHERE spans.id IN (SELECT value FROM json_each(?))""",
        (json.dumps(sorted(matches)),),
    )
    for r in rows:
        path = r["path"]
        declared: set[str] = set()
        if requested:
            declared = versions(Path(path).stem)
            if not declared:
                edition = re.findall(
                    r"^(?:version|edition|title):[ \t]*(.*)$",
                    r["metadata"],
                    re.I | re.M,
                )
                declared = versions(" ".join(edition) or r["section"].split(" / ")[0])
            if declared and requested.isdisjoint(declared):
                continue
        score, matching = matches[r["id"]]
        exact = query.matches_exactly(path, r["metadata"], r["section"], r["body"])
        if requested & declared:
            score += 0.30
        hits.append(
            Hit(
                Citation(source, path, r["revision"]),
                r["start"],
                r["body"],
                r["section"],
                r["location"],
                score,
                matching,
                r["modified"],
                r["metadata"],
                exact,
            )
        )
    return hits


def _excerpt(hit: Hit, query: Query, structure: list[tuple[int, str, str, str]]) -> Hit:
    """Choose whole connector blocks at the match. Do not cross a section or row."""
    position = anchor(hit.body, query)
    if position is None or hit.document_chars <= EXCERPT_CHARS:
        return hit
    if query.matches_exactly(hit.section, Path(hit.citation.path).name):
        # The heading can repeat the search term before the actual requirement.
        return replace(hit, match_offset=position)
    offset = hit.start + min(position, len(hit.body) - 1)
    start = 0
    for i, (length, location, section, kind) in enumerate(structure):
        if start + length <= offset:
            start += length
            continue
        end = start + length
        if kind == "text" and length < 180:
            for neighbor in (i - 1, i + 1):
                if not 0 <= neighbor < len(structure):
                    continue
                size, _, heading, category = structure[neighbor]
                if (
                    category != "text"
                    or heading != section
                    or end - start + size > EXCERPT_CHARS
                ):
                    continue
                if neighbor < i:
                    start -= size
                else:
                    end += size
        # Connector blocks spanning multiple search windows keep the matched window.
        if start < hit.start or end > hit.start + len(hit.body):
            return replace(hit, match_offset=position)
        return replace(
            hit,
            start=start,
            match_offset=offset - start,
            body=hit.body[start - hit.start : end - hit.start],
            location=location,
            section=section,
        )
    raise ValueError(f"Inconsistent archive coordinates for {hit.citation.path}")


def search(sources: list[Source], query: Query, offset: int = 0) -> Results:
    """Reserve early slots for independent documents and retain each origin."""
    warnings: list[str] = []
    found: list[Hit] = []
    indexes: dict[Source, sqlite3.Connection] = {}
    with ExitStack() as stack:
        for source in sources:
            if not source.root.is_dir() or source.root.is_symlink():
                warnings.append(f"{source.alias}: source unavailable")
                continue
            if not source.index.is_file():
                continue
            try:
                db = stack.enter_context(snapshot(source))
                # Rank a stable candidate set across pages. Browsing has no
                # reranking pool and can advance through the whole inventory.
                limit = POOL if query.text else offset + ARCHIVE_LIMIT + 1
                found.extend(search_source(source, db, query, limit, warnings))
                indexes[source] = db
            except (OSError, sqlite3.Error) as error:
                warnings.append(f"{source.alias}: index unavailable ({error})")
        return _ranked_page(found, indexes, query, offset, warnings)


def _ranked_page(
    found: list[Hit],
    indexes: dict[Source, sqlite3.Connection],
    request: Query,
    offset: int,
    warnings: list[str],
) -> Results:
    """Select excerpts from exactly the index revisions used to rank the hits."""
    found.sort(
        key=lambda h: (
            not h.exact,
            -h.score,
            h.citation.source.store,
            h.citation.source.alias,
            h.citation.path,
            h.start,
        )
    )
    count: dict[Citation, int] = defaultdict(int)
    ranked: list[tuple[float, Hit]] = []
    seen: set[tuple[Citation, str, str]] = set()
    for hit in found:
        key = hit.citation, hit.section, hit.body
        if key in seen:
            continue
        seen.add(key)
        ranked.append((hit.score / (1 + 0.4 * count[hit.citation]), hit))
        count[hit.citation] += 1
    ranked.sort(key=lambda pair: (not pair[1].exact, -pair[0]))
    shown: list[Hit] = []
    structures: dict[Citation, tuple[list[tuple[int, str, str, str]], int]] = {}
    for ordinal, (score, hit) in enumerate(ranked[offset:], start=offset + 1):
        if len(shown) == ARCHIVE_LIMIT:
            return Results(shown, warnings, more=True)
        if hit.citation not in structures:
            try:
                hit.citation.verify()
                db = indexes[hit.citation.source]
                row = db.execute(
                    "SELECT structure FROM files WHERE path=?",
                    (hit.citation.path,),
                ).fetchone()
                blocks = json.loads(row["structure"])
                structures[hit.citation] = blocks, sum(block[0] for block in blocks)
            except (OSError, ValueError, sqlite3.Error) as error:
                warnings.append(f"{hit.citation.path}: cannot verify excerpt ({error})")
                continue
        structure, document_chars = structures[hit.citation]
        shown.append(
            _excerpt(
                replace(
                    hit, ordinal=ordinal, score=score, document_chars=document_chars
                ),
                request,
                structure,
            )
        )
    return Results(shown, warnings)
