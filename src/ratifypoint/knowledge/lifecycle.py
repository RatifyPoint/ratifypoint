"""The effective state of each record at a date, including scheduled replacements."""

from collections.abc import Iterable
from datetime import datetime

from ..model.form import Record


class Lifecycle:
    """One dated view of stored records; reading it never changes their history.

    A replacement retires its predecessors when it starts, never before it was
    recorded. Future versions remain visible as future knowledge. Deleting a
    replacement does not restore its predecessors; restoration is explicit.
    """

    def __init__(self, records: Iterable[Record], today: str) -> None:
        self.records = list(records)
        self.by_id: dict[str, Record] = {
            record["id"]: record for record in self.records
        }
        self.today = today
        self.replacement_dates: dict[str, str] = {}
        self.states: dict[str, str] = {}
        for record in self.records:
            identity = record["id"]
            state = str(record["state"])
            if state == "replaced":
                successors = self.successors(record)
                if successors:
                    starts = min(
                        max(
                            datetime.fromisoformat(version["created_at"])
                            .astimezone()
                            .date()
                            .isoformat(),
                            version.get("effective_from") or "",
                        )
                        for version in successors
                    )
                    self.replacement_dates[identity] = starts
                    if starts > today:
                        state = "active"
            self.states[identity] = state
        self.in_effect: set[str] = {
            record["id"]
            for record in self.records
            if self.states[record["id"]] == "active"
            and (not record.get("effective_from") or record["effective_from"] <= today)
            and (
                not record.get("effective_until") or record["effective_until"] >= today
            )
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
            and (
                not record.get("effective_until") or record["effective_until"] >= today
            )
        ]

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
