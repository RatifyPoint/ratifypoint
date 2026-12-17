"""Hybrid retrieval over disposable indexes. Only selected sources are searched."""

import json
import re
import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING

from .index import snapshot
from .lexical import folded, terms
from .reading import Citation
from .source import Source

if TYPE_CHECKING:
    from .vectors import Vector

LIMIT = 10
POOL = 100
VERSION = re.compile(r"(?<![\d.])v?(\d+\.\d+(?:\.\d+)*)(?!\w|\.\d)", re.I)
QUOTED = re.compile(r'"([^"]+)"')


@dataclass(frozen=True)
class Hit:
    citation: Citation
    start: int
    body: str
    section: str
    location: str
    score: float
    matching: bool

    @property
    def identity(self) -> str:
        return self.citation.reference(self.start, self.start + len(self.body))


@dataclass(frozen=True)
class Results:
    hits: list[Hit]
    warnings: list[str]
    more: bool


@dataclass(frozen=True)
class Query:
    """Normalize and encode once for all visible sources within this request."""

    text: str

    @cached_property
    def phrases(self) -> tuple[str, ...]:
        return tuple(folded(p) for p in QUOTED.findall(self.text))

    @cached_property
    def exact(self) -> str:
        return folded(self.text.strip('"'))

    @cached_property
    def requested_versions(self) -> set[str]:
        return versions(self.text)

    @cached_property
    def expression(self) -> str:
        return " OR ".join(f'"{word}"' for word in sorted(set(terms(self.text))))

    @cached_property
    def vector(self) -> "Vector":
        from .vectors import encoder

        return encoder().encode([self.text], query=True).reshape(-1)


def candidates(db: sqlite3.Connection, query: Query, limit: int) -> dict[int, float]:
    if not query.expression:
        return {}
    # Verify quoted text before cutting the candidate set. A long manual can
    # contain hundreds of high-ranking matches for individual words.
    if query.phrases:

        def contains(path: str, metadata: str, section: str, body: str) -> bool:
            text = folded(" ".join((path, metadata, section, body)))
            return all(p in text for p in query.phrases)

        db.create_function("contains_phrases", 4, contains, deterministic=True)
        rows = db.execute(
            """SELECT terms.rowid, -bm25(terms,1,1.6,2,0.6) AS score
               FROM terms JOIN spans ON terms.rowid=spans.id JOIN files USING(path)
               WHERE terms MATCH ? AND
                  contains_phrases(path,metadata,spans.section,spans.body)
               ORDER BY score DESC,terms.rowid LIMIT ?""",
            (query.expression, limit),
        )
    else:
        rows = db.execute(
            """SELECT rowid,-bm25(terms,1,1.6,2,0.6) AS score FROM terms
               WHERE terms MATCH ? ORDER BY score DESC,rowid LIMIT ?""",
            (query.expression, limit),
        )
    return dict(rows)


def semantic(db: sqlite3.Connection, vector: "Vector", limit: int) -> dict[int, float]:
    import numpy as np

    scores: dict[int, float] = {}
    rows = db.execute("SELECT id,embedding FROM spans WHERE embedding IS NOT NULL")
    while batch := rows.fetchmany(2048):
        matrix = np.frombuffer(b"".join(r[1] for r in batch), dtype=np.float32).reshape(
            len(batch), -1
        )
        similarities = np.einsum("ij,j->i", matrix, vector)
        for i in np.argsort(-similarities, kind="stable")[:limit]:
            scores[batch[i][0]] = float(similarities[i])
    return dict(sorted(scores.items(), key=lambda pair: -pair[1])[:limit])


def versions(text: str) -> set[str]:
    return set(VERSION.findall(text.replace("_", " ")))


def search_source(
    source: Source,
    db: sqlite3.Connection,
    query: Query,
    limit: int,
    warnings: list[str],
) -> list[Hit]:
    if not db.execute("SELECT 1 FROM sqlite_schema WHERE name='status'").fetchone():
        warnings.append(f"{source.alias}: indexing pending")
        return []
    state = db.execute("SELECT scanning,error FROM status").fetchone()
    if not state or state["scanning"]:
        warnings.append(f"{source.alias}: scanning")
    if state and state["error"]:
        warnings.append(f"{source.alias}: {state['error']}")
    if db.execute("SELECT 1 FROM spans WHERE embedding IS NULL LIMIT 1").fetchone():
        warnings.append(f"{source.alias}: semantic indexing pending")
    for path, warning in db.execute(
        "SELECT path,warning FROM files WHERE warning<>'' ORDER BY path"
    ):
        warnings.append(f"{source.alias}/{path}: {warning}")
    if not query.text:
        newest = db.execute(
            """SELECT spans.*,revision,modified FROM spans JOIN files USING(path)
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
            )
            for r in newest
        ]

    lexical = candidates(db, query, limit)
    dense: dict[int, float] = {}
    if (
        not query.phrases
        and db.execute(
            "SELECT 1 FROM spans WHERE embedding IS NOT NULL LIMIT 1"
        ).fetchone()
    ):
        try:
            dense = semantic(db, query.vector, limit)
        except Exception as exc:
            warnings.append(
                f"{source.alias}: semantic search unavailable ({type(exc).__name__})"
            )
    ids = lexical.keys() | dense.keys()
    if not ids:
        return []
    strongest = max(lexical.values(), default=0.0)
    # A single frequent word can win BM25 in a small source. Retain its raw
    # strength so that normalizing by the best hit cannot make it conclusive.
    text_weight = 0.20 + 0.48 * strongest / (strongest + 6)
    ranks = {row: rank for rank, row in enumerate(dense)}
    hits: list[Hit] = []
    requested = query.requested_versions
    rows = db.execute(
        """SELECT spans.*,revision,metadata FROM spans JOIN files USING(path)
                       WHERE spans.id IN (SELECT value FROM json_each(?))""",
        (json.dumps(sorted(ids)),),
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
        text = folded(" ".join((path, r["metadata"], r["section"], r["body"])))
        exact = query.exact in text
        row = r["id"]
        keyword = lexical.get(row, 0) / strongest if strongest else 0.0
        similarity = dense.get(row, 0)
        # Scores from the two encoders have different ranges. Rank keeps
        # cross-language evidence competitive when only distractors share terms.
        support = 1 / (1 + ranks[row] / 3) if row in ranks else 0.0
        score = text_weight * keyword + (0.88 - text_weight) * support
        score += 0.12 * similarity
        if exact:
            score += 1.1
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
                row in lexical,
            )
        )
    return hits


def search(sources: list[Source], query: str, offset: int = 0) -> Results:
    """Reserve early slots for independent documents and retain each origin."""
    warnings: list[str] = []
    found: list[Hit] = []
    request = Query(query.strip())
    for source in sources:
        if not source.root.is_dir() or source.root.is_symlink():
            warnings.append(f"{source.alias}: source unavailable")
            continue
        if not source.index.is_file():
            warnings.append(f"{source.alias}: indexing pending")
            continue
        try:
            with snapshot(source) as db:
                found.extend(
                    search_source(source, db, request, POOL + offset, warnings)
                )
        except OSError as error:
            warnings.append(f"{source.alias}: index unavailable ({error})")
    found.sort(
        key=lambda h: (
            -h.score,
            h.citation.source.store,
            h.citation.source.alias,
            h.citation.path,
            h.start,
        )
    )
    count: dict[Citation, int] = defaultdict(int)
    ranked: list[tuple[float, Hit]] = []
    for hit in found:
        ranked.append((hit.score / (1 + 0.4 * count[hit.citation]), hit))
        count[hit.citation] += 1
    ranked.sort(key=lambda pair: -pair[0])
    shown: list[Hit] = []
    verified: set[Citation] = set()
    for _, hit in ranked[offset : offset + LIMIT]:
        if hit.citation not in verified:
            try:
                hit.citation.verify()
            except (OSError, ValueError):
                warnings.append(
                    f"{hit.citation.path}: source changed or unavailable, search again"
                )
                continue
            verified.add(hit.citation)
        shown.append(hit)
    return Results(shown, warnings, len(ranked) > offset + LIMIT)
