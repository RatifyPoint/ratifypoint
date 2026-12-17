"""The only writer of the disposable per-source index."""

import hashlib
import json
import os
import sqlite3
import stat
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from threading import Event

from .connectors import extract, supported
from .documents import Document, passages
from .lexical import projection
from .source import Source, digest

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS files(
    path TEXT PRIMARY KEY, key TEXT NOT NULL UNIQUE, stamp TEXT NOT NULL,
    modified INTEGER NOT NULL, revision TEXT NOT NULL, metadata TEXT NOT NULL,
    links TEXT NOT NULL, warning TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS spans(
    id INTEGER PRIMARY KEY, path TEXT NOT NULL, start INTEGER NOT NULL,
    body TEXT NOT NULL, location TEXT NOT NULL, section TEXT NOT NULL,
    kind TEXT NOT NULL, embedding BLOB, UNIQUE(path,start));
CREATE INDEX IF NOT EXISTS pending ON spans(id) WHERE embedding IS NULL;
CREATE VIRTUAL TABLE IF NOT EXISTS terms USING fts5(body,section,title,properties);
CREATE TRIGGER IF NOT EXISTS remove_terms AFTER DELETE ON spans BEGIN
    DELETE FROM terms WHERE rowid=old.id;
END;
CREATE TABLE IF NOT EXISTS status(
    id INTEGER PRIMARY KEY CHECK(id=1), scanning INTEGER NOT NULL,
    error TEXT NOT NULL);
INSERT OR IGNORE INTO status VALUES(1,1,'');
"""


@contextmanager
def snapshot(source: Source) -> Iterator[sqlite3.Connection]:
    try:
        with closing(
            sqlite3.connect(source.index.as_uri() + "?mode=ro", uri=True)
        ) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            yield db
    except sqlite3.Error as exc:
        raise OSError(f"Cannot read index for {source.alias}: {exc}") from exc


@dataclass(frozen=True)
class File:
    name: str
    stamp: str
    modified: int

    @classmethod
    def inspect(cls, root: Path, path: Path) -> "File":
        info = path.stat(follow_symlinks=False)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError(f"Not a regular archive file: {path}")
        stamp = f"{info.st_ino}:{info.st_size}:{info.st_mtime_ns}:{info.st_ctime_ns}"
        return cls(path.relative_to(root).as_posix(), stamp, info.st_mtime_ns)


def walk_error(error: OSError) -> None:
    raise error


def inventory(root: Path) -> Iterator[File]:
    for name, folders, files in os.walk(root, onerror=walk_error):
        directory = Path(name)
        folders[:] = [
            f
            for f in folders
            if not f.startswith(".") and not (directory / f).is_symlink()
        ]
        for filename in sorted(files):
            path = directory / filename
            if filename.startswith((".", "~$")) or not supported(path):
                continue
            if path.is_file() and not path.is_symlink():
                yield File.inspect(root, path)


def replace(db: sqlite3.Connection, file: File, revision: str, doc: Document) -> None:
    """Readers see either the previous document or all new searchable spans."""
    with db:
        db.execute("DELETE FROM spans WHERE path=?", (file.name,))
        db.execute(
            "INSERT OR REPLACE INTO files VALUES(?,?,?,?,?,?,?,?)",
            (
                file.name,
                digest(file.name),
                file.stamp,
                file.modified,
                revision,
                doc.metadata,
                json.dumps(doc.links, ensure_ascii=False),
                ", ".join(doc.warnings),
            ),
        )
        title = projection(file.name)
        properties = projection(doc.metadata + " " + " ".join(doc.links))
        for part in passages(doc):
            cursor = db.execute(
                "INSERT INTO "
                "spans(path,start,body,location,section,kind) VALUES(?,?,?,?,?,?)",
                (
                    file.name,
                    part.start,
                    part.text,
                    part.location,
                    part.section,
                    part.kind,
                ),
            )
            db.execute(
                "INSERT INTO "
                "terms(rowid,body,section,title,properties) VALUES(?,?,?,?,?)",
                (
                    cursor.lastrowid,
                    projection(part.text),
                    projection(part.section),
                    title,
                    properties,
                ),
            )


def reconcile(db: sqlite3.Connection, source: Source, stop: Event) -> None:
    existing = dict(db.execute("SELECT path,stamp FROM files"))
    changed: list[File] = []
    for file in inventory(source.root):
        if stop.is_set():
            return
        if existing.pop(file.name, None) != file.stamp:
            changed.append(file)
    if not changed and not existing:
        with db:
            db.execute("UPDATE status SET scanning=0,error='' WHERE scanning=1")
        return
    with db:
        db.execute("UPDATE status SET scanning=1,error=''")
    for file in changed:
        if stop.is_set():
            return
        path = source.checked_file(file.name)
        raw = path.read_bytes()
        revision = hashlib.sha256(raw).hexdigest()
        try:
            document = extract(path, raw)
        except Exception as error:
            # Parser exceptions may include private source text.
            document = Document(
                [], warnings=(f"Extraction failed ({type(error).__name__})",)
            )
        if file != File.inspect(source.root, path):
            raise OSError(f"Archive file changed during indexing: {file.name}")
        replace(db, file, revision, document)
    if not source.root.is_dir() or source.root.is_symlink():
        raise OSError(f"Unavailable archive source: {source.alias}")
    with db:
        if existing:
            db.executemany("DELETE FROM spans WHERE path=?", ((p,) for p in existing))
            db.executemany("DELETE FROM files WHERE path=?", ((p,) for p in existing))
        db.execute("UPDATE status SET scanning=0,error=''")


def embed_batch(db: sqlite3.Connection) -> bool:
    """Only the source owner consumes the durable set of unembedded passages."""
    rows = db.execute(
        "SELECT id,section,body FROM spans WHERE embedding IS NULL ORDER BY id LIMIT 12"
    ).fetchall()
    if not rows:
        return False
    from .vectors import encoder

    texts = [
        f"{section[:180]}\n{body}" if section and section not in body else body
        for _, section, body in rows
    ]
    vectors = encoder().encode(texts)
    with db:
        db.executemany(
            "UPDATE spans SET embedding=? WHERE id=?",
            (
                (vector.tobytes(), row[0])
                for row, vector in zip(rows, vectors, strict=True)
            ),
        )
        db.execute("UPDATE status SET error='' WHERE error<>''")
    return True
