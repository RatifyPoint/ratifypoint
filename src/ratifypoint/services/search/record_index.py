"""Project stored knowledge onto the same passage and term indexes as documents."""

import json
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from threading import Event

from ...model.form import FORM, Record
from .config import RECORD_MIN_SIMILARITY
from .documents import Block, Document
from .excerpts import anchor, excerpt
from .hybrid import Query, scores
from .index import SCHEMA, File, finish_scan, replace, searchable, snapshot
from .lexical import folded, projection
from .source import RecordSource, digest

CONTENT_FIELDS = ("statement", "areas", "steps", "entity_name")


def _texts(pointer: str, value: object) -> Iterator[tuple[str, str]]:
    """Keep a JSON Pointer for each searchable string, including nested fields."""
    if isinstance(value, str):
        yield pointer, value
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _texts(f"{pointer}/{index}", item)
    elif isinstance(value, dict):
        for name, item in value.items():
            key = name.replace("~", "~0").replace("/", "~1")
            yield from _texts(f"{pointer}/{key}", item)


def _content(record: Record) -> Iterator[tuple[str, str]]:
    for name in CONTENT_FIELDS:
        yield from _texts(f"/{name}", record.get(name))


def _metadata(record: Record) -> Iterator[tuple[str, str]]:
    for field in FORM[record["kind"]]:
        if field.name != "title" and field.name not in CONTENT_FIELDS:
            yield from _texts(f"/{field.name}", record.get(field.name))


def strings(record: Record) -> Iterator[str]:
    """Only values from the public form participate in text search."""
    yield record["title"]
    for _, text in _content(record):
        yield text
    for _, text in _metadata(record):
        yield text


def revision(record: Record) -> str:
    """Include editable tags and links, which the approval fingerprint excludes."""
    fields = [record.get(field.name) for field in FORM[record["kind"]]]
    return digest(json.dumps(fields, ensure_ascii=False, sort_keys=True))


def document(record: Record) -> Document:
    """Embed the substance of a record. Keep other form values lexical only."""
    content = "\n".join(text for _, text in _content(record))
    metadata = "\n".join(text for _, text in _metadata(record))
    return Document([Block(content, "", record["title"])], metadata)


@dataclass(frozen=True)
class Evidence:
    """An excerpt of a public field addressable by get_record."""

    pointer: str
    text: str


@dataclass(frozen=True)
class PassageMatch:
    """Coordinates in the same revision and content projection as the index."""

    score: float
    start: int
    end: int

    def evidence(self, record: Record, query: Query) -> Evidence | None:
        """Prefer a literal or well-covered field, then the strongest semantic span."""
        best = (False, 0, 0)
        selected: tuple[str, str, int] | None = None
        for pointer, text, overlap, offset in self._fields(record):
            literal = query.matches_exactly(text) or any(
                phrase in folded(text) for phrase in query.phrases
            )
            coverage = len(query.words.intersection(projection(text).split()))
            rank = literal, coverage, overlap
            if rank > best:
                best = rank
                selected = pointer, text, offset
        if selected is None:
            return None
        pointer, text, offset = selected
        if pointer in {"/statement", "/title"}:
            return None
        position = anchor(text, query)
        return Evidence(
            pointer, excerpt(text, offset if position is None else position)
        )

    def _fields(self, record: Record) -> Iterator[tuple[str, str, int, int]]:
        # The title and metadata are indexed on every span. Body fields are
        # separated by one newline and can extend across multiple spans.
        yield "/title", record["title"], 0, 0
        start = 0
        for pointer, text in _content(record):
            end = start + len(text)
            overlap = min(self.end, end) - max(self.start, start)
            if overlap > 0:
                yield pointer, text, overlap, max(0, self.start - start)
            start = end + 1
        for pointer, text in _metadata(record):
            yield pointer, text, 0, 0


def reconcile_records(
    db: sqlite3.Connection, source: RecordSource, stop: Event
) -> None:
    """Only parse changed files. Damaged or removed revisions lose their postings."""
    existing = dict(db.execute("SELECT path, stamp FROM files"))
    for path in sorted(source.root.glob("*/*.json")):
        if stop.is_set():
            return
        if path.is_symlink() or path.parent.is_symlink():
            continue
        file = File.inspect(source.root, path)
        if existing.get(file.name) == file.stamp:
            del existing[file.name]
            continue
        record = source.read(path)
        if record is None:
            continue
        existing.pop(file.name, None)
        replace(db, file, revision(record), document(record), title=record["title"])
    finish_scan(db, existing.keys())


def _indexed_passages(
    db: sqlite3.Connection, current: Mapping[str, str]
) -> dict[int, tuple[str, int, int]]:
    """Only a live revision may contribute evidence, even during a branch switch."""
    indexed: dict[int, tuple[str, int, int]] = {}
    for row, path, saved, start, length in db.execute(
        "SELECT spans.id,path,revision,start,length(body) "
        "FROM spans JOIN files USING(path)"
    ):
        identity = Path(path).stem
        if current.get(identity) == saved:
            indexed[row] = identity, start, start + length
    return indexed


def record_scores(
    source: RecordSource,
    records: Mapping[str, Record],
    query: Query,
    warnings: list[str],
) -> dict[str, PassageMatch]:
    """Never serve a removed or changed record from a previous checkout."""
    current = {key: revision(record) for key, record in records.items()}
    ranked: dict[str, PassageMatch] = {}
    if source.index.is_file():
        try:
            with snapshot(source) as db:
                if searchable(db, source.store, warnings):
                    indexed = _indexed_passages(db, current)
                    ranked = _best_passages(db, query, indexed, source.store, warnings)
                    for key, _, _ in indexed.values():
                        current.pop(key, None)
        except OSError as error:
            warnings.append(f"{source.store}: {error}")

    # A save, checkout or first search can precede the background writer.
    # Search just the missing revisions with the same FTS projection, without
    # waiting for inference or writing to the background worker's index.
    if current:
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript(SCHEMA)
            for key, fingerprint in current.items():
                record = records[key]
                file = File(f"{key}.json", fingerprint, 0)
                replace(db, file, fingerprint, document(record), title=record["title"])
            indexed = _indexed_passages(db, current)
            ranked.update(_best_passages(db, query, indexed, source.store, warnings))
    return ranked


def _best_passages(
    db: sqlite3.Connection,
    query: Query,
    indexed: dict[int, tuple[str, int, int]],
    store: str,
    warnings: list[str],
) -> dict[str, PassageMatch]:
    """One long procedure consumes just one slot regardless of matching steps."""
    if not indexed:
        return {}
    matches = scores(
        db,
        query,
        RECORD_MIN_SIMILARITY,
        len(indexed),
        store,
        warnings,
        eligible=set(indexed),
    )
    best: dict[str, PassageMatch] = {}
    for row, (score, _) in matches.items():
        key, start, end = indexed[row]
        previous = best.get(key)
        if previous is None or (score, -start) > (previous.score, -previous.start):
            best[key] = PassageMatch(score, start, end)
    return best
