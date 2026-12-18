"""Direct citation reads, confined to the selected stores and verified revision."""

import hashlib
import json
import posixpath
import re
import sqlite3
from base64 import urlsafe_b64decode, urlsafe_b64encode
from contextlib import ExitStack
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from urllib.parse import unquote

from ...model.provenance import ARCHIVE_REFERENCE
from .index import document_key, snapshot
from .source import Source, digest

PAGE_CHARS = 32_000
COMPACT = re.compile(r"a:([A-Za-z0-9_-]{16})(?:\.(?:(toc)|(\d{1,15})\.(\d{1,15})))?")


def is_archive(identity: str) -> bool:
    return identity.startswith("a:") or "~archive-" in identity


def _namespace(source: Source, key: bytes) -> bytes:
    """Reversible namespace for indexed lookups in a cache shared by store aliases.

    This disambiguates sources, never grants access. Only visible sources are tried.
    """
    mask = hashlib.sha256(f"{source.store}\0{source.alias}".encode()).digest()
    return bytes(
        left ^ right for left, right in zip(key, mask[: len(key)], strict=True)
    )


@dataclass(frozen=True)
class Citation:
    source: Source
    path: str
    revision: str

    @cached_property
    def handle(self) -> str:
        key = _namespace(self.source, document_key(self.path, self.revision))
        return "a:" + urlsafe_b64encode(key).decode("ascii")

    def span(self, start: int, end: int) -> str:
        return f"{self.handle}.{start}.{end}"

    def reference(self, start: int, end: int) -> str:
        """Durable evidence references retain the explicit revision prefix."""
        return f"{self.source.identity(self.path)}.{self.revision[:24]}.{start}.{end}"

    def verify(self) -> None:
        path = self.source.checked_file(self.path)
        with path.open("rb") as handle:
            if hashlib.file_digest(handle, "sha256").hexdigest() != self.revision:
                raise ValueError(f"{self.path} changed since indexing. Search again.")


@dataclass(frozen=True)
class Reading:
    citation: Citation
    text: str
    section: str
    location: str
    navigation: dict[str, str]
    links: list[tuple[str, str]]
    modified: int
    metadata: str


def resolve_links(
    db: sqlite3.Connection, doc: Citation, links: list[str]
) -> list[tuple[str, str]]:
    """Resolve unique local wiki names and paths using the index alone."""
    resolved: list[tuple[str, str]] = []
    for name in links:
        target = unquote(name.split("#", 1)[0])
        if not target or "://" in target:
            continue
        path = Path(target)
        if path.is_absolute():
            continue
        relative = Path(doc.path).parent / path
        variants = {path.as_posix(), posixpath.normpath(relative.as_posix())}
        if not path.suffix:
            variants |= {p + ".md" for p in variants}
        placeholders = ",".join("?" for _ in variants)
        hits = db.execute(
            f"SELECT path,revision FROM files WHERE path IN ({placeholders})",
            tuple(variants),
        ).fetchall()
        if not hits and len(path.parts) == 1:
            hits = db.execute(
                "SELECT path,revision FROM files WHERE "
                "substr(path,-length(?))=? LIMIT 2",
                ("/" + path.stem + ".md", "/" + path.stem + ".md"),
            ).fetchall()
        if len(hits) == 1:
            destination = Citation(doc.source, *hits[0])
            resolved.append((name, destination.handle))
    return resolved


def _outline(doc: Citation, structure: str) -> str:
    """Group adjacent blocks under one heading and retain connector offsets."""
    sections: list[tuple[int, str]] = []
    offset = 0
    for size, _, section, _ in json.loads(structure):
        if not sections or sections[-1][1] != section:
            sections.append((offset, section))
        offset += size
    lines = []
    for i, (position, title) in enumerate(sections):
        end = sections[i + 1][0] if i + 1 < len(sections) else offset
        if end > position:
            name = " ".join(title.splitlines()) or "Untitled"
            lines.append(f"[{doc.span(position, end)}] {name}")
    return "\n".join(lines)


def read_range(
    db: sqlite3.Connection,
    doc: Citation,
    file: sqlite3.Row,
    start: int,
    end: int,
    outline: bool,
) -> Reading:
    """Read an exact span or a bounded page of the connector's original text."""
    if outline:
        return Reading(
            doc,
            _outline(doc, file["structure"]),
            "",
            "outline",
            {},
            [],
            file["modified"],
            file["metadata"],
        )
    last = db.execute(
        "SELECT start+length(body) FROM spans WHERE path=? ORDER BY start DESC LIMIT 1",
        (doc.path,),
    ).fetchone()
    total = last[0] if last else 0
    stop = end or total
    if not 0 <= start < stop <= total:
        raise ValueError(f"Invalid text coordinates for {doc.path}: {start}–{stop}")
    finish = min(stop, start + PAGE_CHARS)
    rows = db.execute(
        "SELECT start,body,section,location FROM spans WHERE path=? AND start<? AND "
        "start+length(body)>? ORDER BY start",
        (doc.path, finish, start),
    ).fetchall()
    if not rows:
        raise ValueError(f"Missing indexed text for {doc.path} at {start}")
    first = rows[0]
    offset = start - first["start"]
    text = "".join(row["body"] for row in rows)[offset : offset + finish - start]
    if len(text) != finish - start:
        raise ValueError(f"Incomplete text for {doc.path}: {start}–{finish}")
    refs: dict[str, str] = {}
    if finish < stop:
        refs["continue"] = doc.span(finish, end)
    if end and first["section"]:
        a, b = db.execute(
            """SELECT coalesce(max(start+length(body)) FILTER (WHERE start<?),0),
                    coalesce(min(start) FILTER (WHERE start>?),?)
                FROM spans WHERE path=? AND section<>?""",
            (start, start, total, doc.path, first["section"]),
        ).fetchone()
        if (a, b) != (start, stop) and (a, b) != (0, total) and b >= stop:
            refs["section"] = doc.span(a, b)
    if total > PAGE_CHARS and any(
        section for _, _, section, _ in json.loads(file["structure"])
    ):
        refs["outline"] = doc.handle + ".toc"
    links = [name for name in json.loads(file["links"]) if name in text]
    return Reading(
        doc,
        text,
        first["section"] if end else "",
        first["location"],
        refs,
        resolve_links(db, doc, links),
        file["modified"],
        file["metadata"],
    )


def read_many(sources: list[Source], identities: list[str]) -> dict[str, Reading]:
    """Pin a single index snapshot per source and verify each requested file once."""
    readings: dict[str, Reading] = {}
    verified: set[Citation] = set()
    with ExitStack() as stack:
        snapshots = {
            source: stack.enter_context(snapshot(source))
            for source in sources
            if source.index.is_file()
        }
        for identity in identities:
            short = COMPACT.fullmatch(identity)
            original = ARCHIVE_REFERENCE.fullmatch(identity)
            if not short and not original:
                raise ValueError(f"Invalid archive reference {identity}")
            matches: list[tuple[Source, sqlite3.Row]] = []
            for source, db in snapshots.items():
                if short:
                    key = _namespace(source, urlsafe_b64decode(short[1]))
                    row = db.execute(
                        "SELECT * FROM files WHERE document=?", (key,)
                    ).fetchone()
                elif (
                    original
                    and source.store == original["store"]
                    and digest(source.alias)[:16] == original["alias"]
                ):
                    row = db.execute(
                        "SELECT * FROM files WHERE key=? AND substr(revision,1,24)=?",
                        (original["key"], original["revision"]),
                    ).fetchone()
                else:
                    continue
                if row:
                    matches.append((source, row))
            if len(matches) > 1:
                raise ValueError(
                    f"Ambiguous archive reference {identity}. Select a store."
                )
            if not matches:
                raise ValueError(
                    f"Archive revision unavailable for {identity}. Search again."
                )
            source, file = matches[0]
            citation = Citation(source, file["path"], file["revision"])
            if citation not in verified:
                citation.verify()
                verified.add(citation)
            if short:
                start, end = int(short[3] or 0), int(short[4] or 0)
            else:
                assert original
                start, end = int(original["start"]), int(original["end"])
            readings[identity] = read_range(
                snapshots[source], citation, file, start, end, bool(short and short[2])
            )
    return readings
