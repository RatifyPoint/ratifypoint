"""The only writer of the disposable per-source index."""

import hashlib
import json
import os
import sqlite3
import stat
from collections.abc import Collection, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from threading import Event

from .connectors import extract, supported
from .documents import Document, passages
from .lexical import projection
from .source import RecordSource, Source, digest

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS files(
    path TEXT PRIMARY KEY, key TEXT NOT NULL UNIQUE, document BLOB UNIQUE NOT NULL,
    stamp TEXT NOT NULL,
    modified INTEGER NOT NULL, revision TEXT NOT NULL, metadata TEXT NOT NULL,
    links TEXT NOT NULL, warning TEXT NOT NULL, structure TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS spans(
    id INTEGER PRIMARY KEY, path TEXT NOT NULL, start INTEGER NOT NULL,
    body TEXT NOT NULL, location TEXT NOT NULL, section TEXT NOT NULL,
    kind TEXT NOT NULL, input_hash BLOB NOT NULL, UNIQUE(path,start));
CREATE INDEX IF NOT EXISTS by_input ON spans(input_hash);
CREATE TABLE IF NOT EXISTS vectors(
    id INTEGER PRIMARY KEY, input_hash BLOB UNIQUE NOT NULL, embedding BLOB);
CREATE INDEX IF NOT EXISTS pending ON vectors(id) WHERE embedding IS NULL;
CREATE TABLE IF NOT EXISTS removed(input_hash BLOB PRIMARY KEY);
CREATE VIRTUAL TABLE IF NOT EXISTS terms USING fts5(body,section,title,properties);
CREATE TRIGGER IF NOT EXISTS remove_terms AFTER DELETE ON spans BEGIN
    DELETE FROM terms WHERE rowid=old.id;
    INSERT OR IGNORE INTO removed VALUES(old.input_hash);
END;
CREATE TABLE IF NOT EXISTS status(
    id INTEGER PRIMARY KEY CHECK(id=1), scanning INTEGER NOT NULL,
    error TEXT NOT NULL);
INSERT OR IGNORE INTO status VALUES(1,1,'');
"""


@contextmanager
def snapshot(source: Source | RecordSource) -> Iterator[sqlite3.Connection]:
    try:
        with closing(
            sqlite3.connect(source.index.as_uri() + "?mode=ro", uri=True)
        ) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            yield db
    except sqlite3.Error as exc:
        raise OSError(f"Cannot read index for {source.alias}: {exc}") from exc


def searchable(db: sqlite3.Connection, label: str, warnings: list[str]) -> bool:
    """Read committed postings during a build and surface actual writer failures."""
    if not db.execute("SELECT 1 FROM sqlite_schema WHERE name='status'").fetchone():
        return False
    state = db.execute("SELECT error FROM status").fetchone()
    if state and state["error"]:
        warnings.append(f"{label}: {state['error']}")
    return True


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


def document_key(path: str, revision: str) -> bytes:
    """A document can be cited across rebuilds independently of window sizes."""
    return hashlib.sha256(f"{path}\0{revision}".encode()).digest()[:12]


def encoder_input(section: str, body: str) -> str:
    """The cache and the encoder must see exactly the same heading prefix."""
    return f"{section[:180]}\n{body}" if section and section not in body else body


def replace(
    db: sqlite3.Connection, file: File, revision: str, doc: Document, *, title: str
) -> None:
    """Readers see either the previous document or all new searchable spans."""
    with db:
        db.execute("DELETE FROM spans WHERE path=?", (file.name,))
        db.execute("DELETE FROM files WHERE path=?", (file.name,))
        db.execute(
            "INSERT INTO files VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                file.name,
                digest(file.name),
                document_key(file.name, revision),
                file.stamp,
                file.modified,
                revision,
                doc.metadata,
                json.dumps(doc.links, ensure_ascii=False),
                ", ".join(doc.warnings),
                json.dumps(
                    [
                        [len(block.text), block.location, block.section, block.kind]
                        for block in doc.blocks
                    ],
                    ensure_ascii=False,
                ),
            ),
        )
        title = projection(title)
        properties = projection(doc.metadata + " " + " ".join(doc.links))
        for part in passages(doc):
            text = encoder_input(part.section, part.text)
            fingerprint = hashlib.sha256(text.encode()).digest()
            db.execute(
                "INSERT OR IGNORE INTO vectors(input_hash) VALUES(?)", (fingerprint,)
            )
            cursor = db.execute(
                "INSERT INTO "
                "spans(path,start,body,location,section,kind,input_hash) "
                "VALUES(?,?,?,?,?,?,?)",
                (
                    file.name,
                    part.start,
                    part.text,
                    part.location,
                    part.section,
                    part.kind,
                    fingerprint,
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
    existing = {
        name: (stamp, revision)
        for name, stamp, revision in db.execute("SELECT path,stamp,revision FROM files")
    }
    changed: list[tuple[File, str | None]] = []
    for file in inventory(source.root):
        if stop.is_set():
            return
        previous = existing.pop(file.name, None)
        if previous is None or previous[0] != file.stamp:
            changed.append((file, previous[1] if previous else None))
    if (
        not changed
        and not existing
        and not db.execute("SELECT 1 FROM removed LIMIT 1").fetchone()
    ):
        with db:
            db.execute("UPDATE status SET scanning=0,error='' WHERE scanning=1")
        return
    with db:
        db.execute("UPDATE status SET scanning=1,error=''")
    for file, previous_revision in changed:
        if stop.is_set():
            return
        path = source.checked_file(file.name)
        raw = path.read_bytes()
        revision = hashlib.sha256(raw).hexdigest()
        document = None
        if revision != previous_revision:
            try:
                document = extract(path, raw)
            except Exception as error:
                # Parser exceptions may include private source text.
                document = Document(
                    [], warnings=(f"Extraction failed ({type(error).__name__})",)
                )
        if file != File.inspect(source.root, path):
            raise OSError(f"Archive file changed during indexing: {file.name}")
        if document is None:
            with db:
                db.execute(
                    "UPDATE files SET stamp=?,modified=? WHERE path=?",
                    (file.stamp, file.modified, file.name),
                )
            continue
        replace(db, file, revision, document, title=file.name)
    if not source.root.is_dir() or source.root.is_symlink():
        raise OSError(f"Unavailable archive source: {source.alias}")
    finish_scan(db, existing.keys())


def finish_scan(db: sqlite3.Connection, deleted: Collection[str]) -> None:
    """Remove orphaned vectors only after copies and renames have claimed them."""
    with db:
        if deleted:
            db.executemany("DELETE FROM spans WHERE path=?", ((p,) for p in deleted))
            db.executemany("DELETE FROM files WHERE path=?", ((p,) for p in deleted))
        db.execute(
            "DELETE FROM vectors WHERE input_hash IN (SELECT input_hash FROM removed) "
            "AND NOT EXISTS (SELECT 1 FROM spans "
            "WHERE spans.input_hash=vectors.input_hash)"
        )
        db.execute("DELETE FROM removed")
        db.execute("UPDATE status SET scanning=0,error=''")


def embed_batch(db: sqlite3.Connection) -> bool:
    """Only the source owner consumes the durable set of unembedded passages."""
    # Dynamic INT8 inference is sensitive to batch composition. Preserve the
    # original passage order on a fresh build, including across restarts.
    rows = db.execute(
        """SELECT v.input_hash,s.section,s.body FROM vectors v JOIN spans s
           ON s.id=(SELECT id FROM spans WHERE input_hash=v.input_hash LIMIT 1)
           WHERE v.embedding IS NULL ORDER BY v.id LIMIT 12"""
    ).fetchall()
    if not rows:
        return False
    from .vectors import encoder

    texts = [encoder_input(section, body) for _, section, body in rows]
    vectors = encoder().encode(texts)
    with db:
        db.executemany(
            "UPDATE vectors SET embedding=? WHERE input_hash=?",
            (
                (vector.tobytes(), row[0])
                for row, vector in zip(rows, vectors, strict=True)
            ),
        )
        db.execute("UPDATE status SET error='' WHERE error<>''")
    return True
