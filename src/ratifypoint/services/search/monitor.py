"""One background writer per physical source, shared between MCP clients."""

import sqlite3
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Event, Thread

from filelock import FileLock, Timeout

from .index import SCHEMA, embed_batch, reconcile
from .record_index import reconcile_records
from .source import RecordSource, Source


class Worker:
    def __init__(self, source: Source | RecordSource) -> None:
        self.source = source
        self.stop = Event()
        self.error = ""
        self.thread = Thread(target=self.run, name="search-index", daemon=True)
        self.thread.start()

    def run(self) -> None:
        lock = FileLock(self.source.index.with_suffix(".lock"))
        while not self.stop.is_set():
            try:
                self.source.index.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with lock.acquire(timeout=0):
                    self.index()
            except Timeout:
                self.error = ""
                self.stop.wait(0.5)
            except Exception as exc:
                self.error = f"Cannot update index ({type(exc).__name__})"
                self.stop.wait(1)

    def watch(self, changed: Event, finished: Event) -> None:
        """Coalesce notifications while the writer is scanning or embedding."""
        try:
            from watchfiles import watch

            armed = False
            for events in watch(
                self.source.root,
                stop_event=finished,
                watch_filter=None,
                debounce=200,
                step=30,
                yield_on_timeout=True,
                rust_timeout=200,
            ):
                if self.stop.is_set():
                    return
                # Cover edits between starting the first scan and arming the watch.
                if events or not armed:
                    changed.set()
                    armed = True
        except OSError:
            # The OS can refuse watches when another process exhausts the quota.
            if not self.source.root.is_dir():
                raise
            while not self.stop.is_set() and not finished.wait(1):
                changed.set()
        finally:
            changed.set()

    def index(self) -> None:
        source = self.source
        if source.root.is_symlink() or not source.root.is_dir():
            raise FileNotFoundError(source.root)
        with (
            closing(sqlite3.connect(source.index)) as db,
            ThreadPoolExecutor(
                max_workers=1, thread_name_prefix="search-watch"
            ) as watcher,
        ):
            db.executescript(SCHEMA)
            changed = Event()
            finished = Event()
            notifications = watcher.submit(self.watch, changed, finished)
            try:
                with db:
                    db.execute("UPDATE status SET scanning=1,error=''")
                while True:
                    changed.clear()
                    if self.stop.is_set() or notifications.done():
                        break
                    self.publish(db, changed)
                    changed.wait(60)
                notifications.result()
            except Exception as exc:
                with db:
                    db.execute(
                        "UPDATE status SET error=?",
                        (f"Indexing failed ({type(exc).__name__})",),
                    )
                raise
            finally:
                finished.set()

    def publish(self, db: sqlite3.Connection, changed: Event) -> None:
        """Publish text first. New file events preempt the next vector batch."""
        source = self.source
        if not source.root.is_dir() or source.root.is_symlink():
            raise FileNotFoundError(source.root)
        if isinstance(source, RecordSource):
            reconcile_records(db, source, self.stop)
        else:
            reconcile(db, source, self.stop)
        self.error = ""
        try:
            while not changed.is_set() and not self.stop.is_set():
                if not embed_batch(db):
                    break
        except Exception as exc:
            with db:
                db.execute(
                    "UPDATE status SET error=?",
                    (f"Semantic indexing failed ({type(exc).__name__})",),
                )


class Monitor:
    """Own watchers for the server lifetime. Requests resolve visibility afresh."""

    def __init__(self, resolve: Callable[[], Iterator[Source | RecordSource]]) -> None:
        self.resolve = resolve
        self.workers: dict[Path, Worker] = {}
        self.stop = Event()
        self.problem = ""
        self.thread = Thread(target=self.run, daemon=True, name="search-sources")

    def start(self) -> None:
        self.thread.start()

    def error(self, source: Source | RecordSource) -> str:
        worker = self.workers.get(source.index)
        return worker.error if worker else ""

    def has_errors(self) -> bool:
        return any(w.error for w in self.workers.copy().values())

    def run(self) -> None:
        while not self.stop.is_set():
            try:
                wanted = {
                    s.index: s
                    for s in self.resolve()
                    if s.root.is_dir() and not s.root.is_symlink()
                }
                for key in self.workers.keys() - wanted.keys():
                    worker = self.workers.pop(key)
                    worker.stop.set()
                    worker.thread.join()
                for key in wanted.keys() - self.workers.keys():
                    self.workers[key] = Worker(wanted[key])
                self.problem = ""
            except (OSError, ValueError) as exc:
                self.problem = f"Cannot resolve search sources ({type(exc).__name__})"
            self.stop.wait(0.75)

    def close(self) -> None:
        self.stop.set()
        self.thread.join()
        for worker in self.workers.values():
            worker.stop.set()
        for worker in self.workers.values():
            worker.thread.join()
