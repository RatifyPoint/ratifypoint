"""Local extraction journal. No archive bytes, embeddings or authority to write."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Literal, Self, get_args
from uuid import uuid4

from pydantic import Field, model_validator

from .contracts import (
    Actors,
    Changes,
    Classification,
    Conditions,
    Contract,
    Corrections,
    Entities,
    Identity,
    KindChoice,
    LocatedFindings,
    Operation,
    Polarity,
    Reconciliation,
    Relation,
    Scope,
    Selection,
    Stage,
    Status,
    Timing,
)
from .fragments import FilePlan


class Run(Contract):
    """One immutable source selection, plus typed results of completed tasks."""

    id: str = Field(default_factory=lambda: uuid4().hex, pattern=r"^[a-f0-9]{32}$")
    selection: Selection
    binding: str
    revisions: dict[str, str]
    memory: str
    version: int = Field(default=0, ge=0)
    issued: list[str] = Field(default_factory=list)
    phase: Stage | Literal["review", "cancelled"] = "discover"
    plans: dict[str, FilePlan] = Field(default_factory=dict)
    continuation: int = Field(default=0, ge=0)
    discover: dict[str, LocatedFindings] = Field(default_factory=dict)
    corrections: Corrections | None = None
    classify: dict[str, Classification] = Field(default_factory=dict)
    status: dict[str, Status] = Field(default_factory=dict)
    polarity: dict[str, Polarity] = Field(default_factory=dict)
    entities: dict[str, Entities] = Field(default_factory=dict)
    actors: dict[str, Actors] = Field(default_factory=dict)
    time: dict[str, Timing] = Field(default_factory=dict)
    conditions: dict[str, Conditions] = Field(default_factory=dict)
    reconcile: dict[str, Reconciliation] = Field(default_factory=dict)
    scope: dict[str, Scope] = Field(default_factory=dict)
    kind: dict[str, KindChoice] = Field(default_factory=dict)
    operation: dict[str, Operation] = Field(default_factory=dict)
    identity: dict[str, Identity] = Field(default_factory=dict)
    relate: dict[str, Relation] = Field(default_factory=dict)
    propose: dict[str, Changes] = Field(default_factory=dict)
    outcomes: dict[str, Literal["applied", "skipped", "duplicate", "revise"]] = Field(
        default_factory=dict
    )
    reused: int = 0

    def completed_rows(self) -> dict[str, int]:
        """Count accepted outputs, including deterministic dispositions."""
        return {name: len(getattr(self, name)) for name in get_args(Stage)}

    def reconsider(self, cid: str) -> None:
        """Invalidate only this claim's project-specific decisions and their packet."""
        self.propose.pop(cid, None)
        self.operation.pop(cid, None)
        self.kind.pop(cid, None)
        self.scope.pop(cid, None)
        self.reconcile.pop(cid, None)
        self.issued = []
        self.phase = "reconcile"

    def meaning(self, cid: str) -> dict[str, object]:
        """Compose the typed independent facets for linked claims and review."""
        parts = (
            self.classify[cid],
            self.status[cid],
            self.polarity[cid],
            self.entities[cid],
            self.actors[cid],
            self.time[cid],
            self.conditions[cid],
        )
        return {
            key: field
            for part in parts
            for key, field in part.model_dump(
                mode="json", exclude_none=True, exclude_defaults=True
            ).items()
        }

    @model_validator(mode="after")
    def valid(self) -> Self:
        if not self.revisions or not self.binding or not self.memory:
            raise ValueError("Incomplete extraction snapshot")
        if not self.plans.keys() <= self.revisions.keys():
            raise ValueError(f"Unknown source in extraction {self.id}")
        if self.corrections or self.continuation:
            if self.phase not in ("discover", "cancelled") or len(self.issued) != 1:
                raise ValueError(f"No pending discovery range for extraction {self.id}")
        return self


class Journal:
    """Optimistic generation checks span independent CLI/MCP processes."""

    def __init__(self, db: sqlite3.Connection) -> None:
        self.db = db
        self.pending: dict[str, str] = {}

    def load(self, identifier: str) -> Run:
        row = self.db.execute(
            "SELECT body FROM runs WHERE id=?", (identifier,)
        ).fetchone()
        if row is None:
            raise ValueError(
                f"Unknown extraction run {identifier} for this project/store"
            )
        return Run.model_validate_json(row[0])

    def cached(self, key: str) -> str | None:
        row = self.db.execute(
            "SELECT answer FROM answers WHERE key=?", (key,)
        ).fetchone()
        return row[0] if row else None

    def reserve(self, run: Run) -> None:
        """Only after approval, exclude concurrent cancellation until save or close."""
        self.db.execute("BEGIN IMMEDIATE")
        if self.load(run.id).version != run.version:
            raise ValueError(f"Extraction {run.id} changed during approval")

    def save(self, run: Run) -> None:
        with self.db:
            run.version += 1
            if run.version == 1:
                self.db.execute(
                    "INSERT INTO runs VALUES(?,?,?)",
                    (run.id, run.version, run.model_dump_json()),
                )
            elif not self.db.execute(
                "UPDATE runs SET version=?,body=? WHERE id=? AND version=?",
                (run.version, run.model_dump_json(), run.id, run.version - 1),
            ).rowcount:
                raise ValueError(f"Run {run.id} changed concurrently. Resume.")
            self.db.executemany(
                "INSERT OR REPLACE INTO answers VALUES(?,?,?)",
                ((key, answer, run.id) for key, answer in self.pending.items()),
            )

    def clear(self, identifier: str) -> None:
        with self.db:
            if not self.db.execute(
                "DELETE FROM runs WHERE id=?", (identifier,)
            ).rowcount:
                raise ValueError(f"Unknown extraction run {identifier}")
            self.db.execute("DELETE FROM answers WHERE owner=?", (identifier,))


@contextmanager
def journal(directory: Path) -> Iterator[Journal]:
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        with closing(sqlite3.connect(directory / "runs.sqlite3")) as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS runs(
                id TEXT PRIMARY KEY, version INTEGER NOT NULL, body TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS answers(
                key TEXT PRIMARY KEY, answer TEXT NOT NULL, owner TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS by_owner ON answers(owner);
            """)
            yield Journal(db)
    except sqlite3.Error as exc:
        raise ValueError(f"Cannot access local extraction journal: {exc}") from exc
