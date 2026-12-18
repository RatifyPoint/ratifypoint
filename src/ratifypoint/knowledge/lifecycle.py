"""The effective state of each record at a date, including scheduled replacements."""

from collections.abc import Iterable

from ..model.form import Record, stored_errors
from ..model.time import boundary


def _as_known(record: Record, at: str, known_at: str) -> Record:
    """Undo later service edits. A replacement has its own effective time."""
    history = list(record.get("metadata_history") or [])
    projected = dict(record)
    while history:
        event = history[-1]
        limit = known_at if projected["state"] == "replaced" else min(at, known_at)
        if event["at"] <= limit:
            break
        projected.update(event["before"])
        history.pop()
    projected["metadata_history"] = history
    if errors := stored_errors(projected):
        raise ValueError(f"{record['id']}: invalid historical record: {errors[0]}")
    change = projected.get("state_changed")
    if change and change["at"] > known_at:
        # Older files carry the retirement time but no prior metadata.
        if projected["state"] in ("replaced", "outdated"):
            projected.update(state="active", replaced_by=None)
        projected["state_changed"] = None
    return projected


class Lifecycle:
    """Resolve effective time independently of when a version was registered."""

    def __init__(
        self, records: Iterable[Record], at: str, *, known_at: str | None = None
    ) -> None:
        self.at = at
        self.records: list[Record] = []
        self.earlier: dict[str, list[str]] = {}
        for record in records:
            if known_at is None:
                self.records.append(record)
            elif record["created_at"] <= known_at:
                self.records.append(_as_known(record, at, known_at))
            else:
                # A caller may only have the newest ID. Follow its ancestry
                # without disclosing contents registered after the cutoff.
                self.earlier[record["id"]] = record.get("replaces") or []
        self.by_id = {record["id"]: record for record in self.records}
        self.starts: dict[str, str] = {}
        self.expired: set[str] = set()
        for record in self.records:
            identity = record["id"]
            start = record.get("effective_from")
            self.starts[identity] = boundary(start) if start else record["created_at"]
            end = record.get("effective_until")
            if end and boundary(end, end=True) <= at:
                self.expired.add(identity)
        self.replacement_dates: dict[str, str] = {}
        self.states: dict[str, str] = {}
        for record in self.records:
            identity = record["id"]
            state = str(record["state"])
            if state == "replaced":
                successors = self.successors(record)
                if successors:
                    starts = min(self.starts[v["id"]] for v in successors)
                    self.replacement_dates[identity] = starts
                    if starts > at:
                        state = "active"
            self.states[identity] = state
        self.in_effect = {
            key
            for key, state in self.states.items()
            if state == "active" and self.starts[key] <= at and key not in self.expired
        }
        closed = set()
        for record in self.records:
            if record["id"] in self.in_effect and record.get("question_id"):
                closed.add(record["question_id"])
            if record.get("answered_by") in self.in_effect:
                closed.add(record["id"])
        self.closed: set[str] = closed
        for identity in closed:
            if self.states.get(identity) == "active":
                self.states[identity] = "closed"
        self.in_effect -= closed
        self.delivered = [
            record
            for record in self.records
            if self.states[record["id"]] == "active"
            and record["id"] not in self.expired
        ]

    def applicable(self, identity: str) -> list[Record]:
        """Follow a version forward, or back to its predecessors before a merge."""
        pending = [identity]
        visited: set[str] = set()
        matches = []
        while pending:
            key = pending.pop()
            if key in visited:
                continue
            visited.add(key)
            if key not in self.by_id:
                pending.extend(self.earlier.get(key, []))
                continue
            record = self.by_id[key]
            if key in self.in_effect:
                matches.append(record)
            elif self.states[key] == "replaced":
                pending.extend(
                    v["id"]
                    for v in self.successors(record)
                    if self.starts[v["id"]] <= self.at
                )
            elif self.starts[key] > self.at:
                pending.extend(record.get("replaces") or [])
        return matches

    def successors(self, record: Record) -> list[Record]:
        """Later versions in order; missing links are reported separately."""
        versions = []
        seen = {record["id"]}
        current = record
        while current.get("replaced_by"):
            identity = current["replaced_by"]
            if identity in seen:
                raise ValueError(
                    f"Replacement history of {record['id']} cycles through {identity}."
                )
            seen.add(identity)
            if identity not in self.by_id:
                break
            current = self.by_id[identity]
            versions.append(current)
        return versions
