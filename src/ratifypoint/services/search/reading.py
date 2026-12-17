"""Direct citation reads, confined to the selected stores and verified revision."""

import hashlib
import json
import posixpath
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

from .index import snapshot
from .source import Source, digest

REFERENCE = re.compile(
    r"(?P<store>[\w.-]+)~archive-(?P<alias>[a-f0-9]{16})\.(?P<key>[a-f0-9]{24})\.(?P<revision>[a-f0-9]{24})\.(?P<start>\d{1,15})\.(?P<end>\d{1,15})"
)
PAGE_CHARS = 6000


@dataclass(frozen=True)
class Citation:
    source: Source
    path: str
    revision: str

    def reference(self, start: int, end: int) -> str:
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
            resolved.append((name, destination.reference(0, 0)))
    return resolved


def read_range(db: sqlite3.Connection, doc: Citation, start: int, end: int) -> Reading:
    # End zero denotes a bounded document page starting at the supplied offset.
    total = int(
        db.execute(
            "SELECT coalesce(max(start+length(body)),0) FROM spans WHERE path=?",
            (doc.path,),
        ).fetchone()[0]
    )
    stop = end or total
    if not 0 <= start < stop <= total:
        raise ValueError(f"Invalid text coordinates for {doc.path}: {start}–{end}")
    finish = min(stop, start + PAGE_CHARS)
    rows = db.execute(
        "SELECT * FROM spans WHERE path=? AND start<? AND "
        "start+length(body)>? ORDER BY start",
        (doc.path, finish, start),
    ).fetchall()
    first = rows[0]
    offset = start - first["start"]
    text = "".join(row["body"] for row in rows)[offset : offset + finish - start]
    refs: dict[str, str] = {}
    if finish < stop:
        refs["continue"] = doc.reference(finish, end)
    if end:
        refs["document"] = doc.reference(0, 0)
        if first["section"]:
            a, b = db.execute(
                """SELECT
                    coalesce(max(start+length(body)) FILTER (WHERE start<?),0),
                    coalesce(min(start) FILTER (WHERE start>?),?)
                   FROM spans WHERE path=? AND section<>?""",
                (start, start, total, doc.path, first["section"]),
            ).fetchone()
            if (a, b) != (start, end):
                refs["section"] = doc.reference(a, b)
        if first["start"] > 0:
            prev = db.execute(
                "SELECT max(start) FROM spans WHERE path=? AND start<?",
                (doc.path, first["start"]),
            ).fetchone()[0]
            refs["previous"] = doc.reference(prev, first["start"])
        if stop < total:
            following = db.execute(
                "SELECT start,start+length(body) FROM spans WHERE "
                "path=? AND start>=? ORDER BY start LIMIT 1",
                (doc.path, stop),
            ).fetchone()
            if following:
                refs["next"] = doc.reference(*following)
    links = json.loads(
        db.execute("SELECT links FROM files WHERE path=?", (doc.path,)).fetchone()[0]
    )
    return Reading(
        doc,
        text,
        first["section"],
        first["location"],
        refs,
        resolve_links(db, doc, [name for name in links if name in text]),
    )


def read(sources: list[Source], identity: str) -> Reading:
    match = REFERENCE.fullmatch(identity)
    if match:
        for source in sources:
            if (
                source.store != match["store"]
                or digest(source.alias)[:16] != match["alias"]
            ):
                continue
            with snapshot(source) as db:
                row = db.execute(
                    "SELECT path,revision FROM files WHERE key=?", (match["key"],)
                ).fetchone()
                if not row or row["revision"][:24] != match["revision"]:
                    raise ValueError(
                        f"Archive revision unavailable for {identity}. Search again."
                    )
                doc = Citation(source, row["path"], row["revision"])
                doc.verify()
                return read_range(db, doc, int(match["start"]), int(match["end"]))
    raise ValueError(
        f"Unknown or unavailable archive reference {identity}. Search again."
    )
