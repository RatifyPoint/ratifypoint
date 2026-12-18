"""Ordered connector output for extraction, independent of search ranking."""

import hashlib
import json
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from .connectors import extract, supported
from .documents import Block, Document
from .index import inventory, snapshot
from .reading import Citation
from .source import Source


@dataclass(frozen=True)
class Material:
    citation: Citation

    @cached_property
    def document(self) -> Document:
        """Read only the selected revision when an operation needs its content."""
        if (document := _cached(self.citation)) is not None:
            return document
        path = self.citation.source.checked_file(self.citation.path)
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != self.citation.revision:
            raise ValueError(
                f"Archive file {self.citation.path} changed during reading"
            )
        try:
            return extract(path, raw)
        except Exception as error:
            raise ValueError(
                f"Cannot extract {self.citation.path} ({type(error).__name__})"
            ) from error

    @cached_property
    def text(self) -> str:
        return "".join(block.text for block in self.document.blocks)

    @cached_property
    def block_ends(self) -> list[int]:
        ends: list[int] = []
        cursor = 0
        for block in self.document.blocks:
            cursor += len(block.text)
            ends.append(cursor)
        return ends


def _paths(source: Source, paths: list[str]) -> list[str]:
    if source.root.is_symlink() or not source.root.is_dir():
        raise ValueError(f"Archive source {source.alias} unavailable")
    wanted = {Path(name) for name in paths}
    if not wanted or any(p.is_absolute() or ".." in p.parts for p in wanted):
        raise ValueError("Choose relative files or folders within the source")
    names: set[str] = set()
    for relative in sorted(wanted):
        path = source.root / relative
        if (
            any(part.startswith(".") for part in relative.parts)
            or path.resolve() != path
        ):
            raise ValueError(f"Hidden paths and links are unavailable: {relative}")
        if path.is_dir():
            files = {(relative / f.name).as_posix() for f in inventory(path)}
            if not files:
                raise ValueError(f"No readable archive files under {relative}")
            names.update(files)
        elif path.is_file() and supported(path) and not path.name.startswith("~$"):
            names.add(relative.as_posix())
        else:
            raise ValueError(f"Unavailable archive material: {relative}")
    return sorted(names)


def _cached(citation: Citation) -> Document | None:
    if not citation.source.index.exists():
        return None
    with snapshot(citation.source) as db:
        # The index writer creates the file before it publishes the schema.
        if not db.execute("SELECT 1 FROM sqlite_schema WHERE name='spans'").fetchone():
            return None
        row = db.execute(
            "SELECT structure,metadata,links,warning FROM files "
            "WHERE path=? AND revision=?",
            (citation.path, citation.revision),
        ).fetchone()
        if not row:
            return None
        text = "".join(
            r[0]
            for r in db.execute(
                "SELECT body FROM spans WHERE path=? ORDER BY start", (citation.path,)
            )
        )
        blocks = []
        cursor = 0
        for size, location, section, kind in json.loads(row["structure"]):
            blocks.append(Block(text[cursor : cursor + size], location, section, kind))
            cursor += size
        if cursor != len(text):
            raise ValueError(f"Inconsistent indexed structure for {citation.path}")
        warnings = (row["warning"],) if row["warning"] else ()
        return Document(
            blocks, row["metadata"], tuple(json.loads(row["links"])), warnings
        )


def materials(source: Source, paths: list[str]) -> list[Material]:
    """Pin the file list and byte revisions without loading all connector outputs."""
    selected: list[Material] = []
    for name in _paths(source, paths):
        with source.checked_file(name).open("rb") as stream:
            revision = hashlib.file_digest(stream, "sha256").hexdigest()
        selected.append(Material(Citation(source, name, revision)))
    return selected


def verify_selection(
    source: Source, paths: list[str], revisions: dict[str, str]
) -> None:
    """Refuse a different membership or byte revision at a review boundary."""
    if _paths(source, paths) != sorted(revisions):
        raise ValueError("Archive selection changed. Start again.")
    for name, revision in revisions.items():
        Citation(source, name, revision).verify()
