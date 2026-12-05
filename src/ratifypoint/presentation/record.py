"""A whole record for get_record."""

import json

from ..delivery import record_marks
from ..knowledge import Lifecycle
from ..model.form import FORM, Record
from ..model.scope import PATH_FIELDS, shown_scope

DETAILS = (
    "author",
    "created_at",
    "confirmation",
    "producer",
    "state",
    "marks",
)


def record_text(
    record: Record,
    lifecycle: Lifecycle,
    details: bool,
    history: bool,
) -> str:
    """`field: value` lines: all the knowledge; `details` adds who, when and how;
    `history` adds the versions. State is resolved at the lifecycle's date."""
    by_id = lifecycle.by_id
    lines = [f"[{record['id']}] {record['kind']}", *record_marks(record, lifecycle)]
    for field in FORM[record["kind"]]:
        value = record.get(field.name)
        if not value:
            continue
        # A link to a missing record is not shown; a problem line says so.
        if field.name == "question_id" and value not in by_id:
            continue
        if field.name == "related":
            known = [other for other in value if other in by_id]
            value = [f"{other} {by_id[other]['title']}" for other in known]
        if field.name in PATH_FIELDS:
            value = [shown_scope(path) for path in value]
        lines.append(f"{field.name}: {_value(value)}")
    if details:
        for name in DETAILS:
            if name == "state":
                lines.append(f"state: {lifecycle.states[record['id']]}")
                continue
            if record.get(name):
                lines.append(f"{name}: {_value(record[name])}")
    if history:
        lines.append("history:")
        for version in _versions(record, by_id):
            lines.append(
                f"- {version['created_at'][:10]} {version['author']['name']} "
                f"[{version['id']}] {lifecycle.states[version['id']]}: "
                f"{version['statement']}"
            )
            lines.extend(f"  {mark}" for mark in record_marks(version, lifecycle))
    return "\n".join(lines) + "\n"


def _value(value: object) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return "; ".join(value)
    return json.dumps(value, ensure_ascii=False)


def _versions(record: Record, by_id: dict[str, Record]) -> list[Record]:
    """All earlier versions through replaces (a merge replaces several), the record,
    then later ones through replaced_by; oldest first. A version that is not a
    project record (earlier versions kept personal records) is left out."""
    found = {record["id"]: record}
    waiting = [record]
    while waiting:
        current = waiting.pop()
        linked = list(current.get("replaces") or [])
        if current.get("replaced_by"):
            linked.append(current["replaced_by"])
        for other in linked:
            if other in by_id and other not in found:
                found[other] = by_id[other]
                waiting.append(by_id[other])
    return sorted(found.values(), key=lambda version: version["created_at"])
