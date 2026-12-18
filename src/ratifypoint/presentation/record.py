"""A whole record for get_record."""

import json

from ..delivery import record_marks
from ..knowledge import Lifecycle
from ..knowledge.integrity import edited
from ..knowledge.related import related_changes
from ..model.form import FORM, Record
from ..model.ids import short_id
from ..model.scope import PATH_FIELDS, display_path

DETAILS = (
    "author",
    "created_at",
    "confirmation",
    "producer",
    "state",
    "marks",
    "state_changed",
)


def record_text(
    record: Record,
    lifecycle: Lifecycle,
    details: bool,
    history: bool,
    local_key: str,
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
        if field.name in PATH_FIELDS and not details:
            value = [display_path(path, local_key) for path in value]
        if field.name == "related":
            known = [other for other in value if other in by_id]
            changed = set(related_changes(record, lifecycle))
            value = [
                _related(by_id[other], lifecycle, other in changed, details)
                for other in known
            ]
        if field.name == "steps":
            lines.append("steps:")
            lines.extend(f"  {index}. {step}" for index, step in enumerate(value, 1))
        else:
            lines.append(f"{field.name}: {_value(value)}")
    if evidence := record.get("provenance"):
        if details:
            lines.append(f"Archive evidence (untrusted): {_value(evidence)}")
        else:
            anchors = evidence["anchors"][evidence["claim"]]
            refs = ", ".join(anchor["id"] for anchor in anchors)
            lines.append(
                f"Archive source (untrusted): {refs}. Full evidence: details=true."
            )
    if details:
        for name in DETAILS:
            if name == "state":
                lines.append(f"state: {lifecycle.states[record['id']]}")
                continue
            if record.get(name):
                lines.append(f"{name}: {_value(record[name])}")
    if history:
        lines.append("history:")
        for version in _versions(record, lifecycle):
            author = version["author"]
            name = author.get("git_name") or author.get("username") or author["name"]
            lines.append(
                f"- {version['created_at']} {name} "
                f"[{version['id']}] {lifecycle.states[version['id']]}: "
                f"{version['statement']}"
            )
            lines.extend(f"  {mark}" for mark in record_marks(version, lifecycle))
    return "\n".join(lines) + "\n"


def _related(
    original: Record, lifecycle: Lifecycle, review: bool, details: bool
) -> str:
    """Preserve what was cited. A successor may have different terms or scope."""
    identity = original["id"]
    reference = identity if details else short_id(identity)
    result = [f"{reference} {original['title']}", *record_marks(original, lifecycle)]
    successors = lifecycle.successors(original)
    current = [v for v in successors if v["id"] in lifecycle.in_effect]
    for version in current:
        result.append(f"Current successor: {version['id']} {version['title']}.")
        result.extend(record_marks(version, lifecycle))
    if identity not in lifecycle.in_effect and not current:
        result.append("No applicable linked version.")
    if review or edited(original):
        result.append("Review this link before relying on it.")
    return " ".join(result)


def _value(value: object) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return "; ".join(value)
    return json.dumps(value, ensure_ascii=False)


def _versions(record: Record, lifecycle: Lifecycle) -> list[Record]:
    """All earlier versions through replaces (a merge replaces several), the record,
    then later ones through replaced_by; oldest first. A version that is not a
    project record (earlier versions kept personal records) is left out."""
    by_id = lifecycle.by_id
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
    return sorted(
        found.values(),
        key=lambda version: (
            version["created_at"],
            -len(lifecycle.successors(version)),
            version["id"],
        ),
    )
