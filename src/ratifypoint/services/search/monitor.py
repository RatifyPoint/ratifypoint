"""One background writer per physical source, shared between MCP clients."""

import sqlite3
from collections.abc import Callable, Generator, Iterator
from contextlib import closing
from pathlib import Path
from threading import Event, Thread
from time import monotonic

from filelock import FileLock, Timeout

from .index import SCHEMA, embed_batch, reconcile
from .source import Source


class Worker:
    def __init__(self, source: Source) -> None:
        self.source = source
        self.stop = Event()
        self.error = ""
        self.thread = Thread(target=self.run, name="archive-index", daemon=True)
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
                self.error = f"Cannot update archive ({type(exc).__name__})"
                self.stop.wait(1)

    def changes(self) -> Generator[bool, None, None]:
        """Kernels can refuse new watches when other clients exhaust the user quota."""
        from watchfiles import watch

        try:
            for events in watch(
                self.source.root,
                stop_event=self.stop,
                watch_filter=None,
                yield_on_timeout=True,
                rust_timeout=80,
                debounce=200,
                step=30,
            ):
                yield bool(events)
        except OSError:
            if not self.source.root.is_dir():
                raise
            # Timed reconciliation uses the same revision checks on filesystems
            # without working notifications. Yield ticks to continue vector batches.
            last = monotonic()
            yield True
            while not self.stop.wait(0.08):
                changed = monotonic() - last >= 1
                if changed:
                    last = monotonic()
                yield changed

    def index(self) -> None:
        source = self.source
        if source.root.is_symlink() or not source.root.is_dir():
            raise FileNotFoundError(source.root)
        changes = self.changes()
        with closing(sqlite3.connect(source.index)) as db, closing(changes):
            db.executescript(SCHEMA)
            try:
                self.publish(db, changes)
            except Exception as exc:
                with db:
                    db.execute(
                        "UPDATE status SET error=?",
                        (f"Indexing failed ({type(exc).__name__})",),
                    )
                raise

    def publish(self, db: sqlite3.Connection, changes: Iterator[object]) -> None:
        source = self.source
        # Queue filesystem events throughout the initial scan.
        next(changes, None)
        if self.stop.is_set():
            return
        with db:
            db.execute("UPDATE status SET scanning=1,error=''")
        reconcile(db, source, self.stop)
        self.error = ""
        last = monotonic()
        pending = True
        for events in changes:
            if self.stop.is_set():
                return
            if not source.root.is_dir() or source.root.is_symlink():
                raise FileNotFoundError(source.root)
            if events or monotonic() - last > 60:
                reconcile(db, source, self.stop)
                pending = True
                last = monotonic()
            if pending and not self.stop.is_set():
                try:
                    pending = embed_batch(db)
                except Exception as exc:
                    with db:
                        db.execute(
                            "UPDATE status SET error=?",
                            (f"Semantic indexing failed ({type(exc).__name__})",),
                        )
                    pending = False


class Monitor:
    """Own watchers for the server lifetime. Requests resolve visibility afresh."""

    def __init__(self, resolve: Callable[[], Iterator[Source]]) -> None:
        self.resolve = resolve
        self.workers: dict[Path, Worker] = {}
        self.stop = Event()
        self.problem = ""
        self.thread = Thread(target=self.run, daemon=True, name="archive-sources")

    def start(self) -> None:
        self.thread.start()

    def error(self, source: Source) -> str:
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
                self.problem = f"Cannot resolve archive sources ({type(exc).__name__})"
            self.stop.wait(0.75)

    def close(self) -> None:
        self.stop.set()
        self.thread.join()
        for worker in self.workers.values():
            worker.stop.set()
        for worker in self.workers.values():
            worker.thread.join()
