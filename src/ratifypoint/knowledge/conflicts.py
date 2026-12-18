"""Mechanical conflicts, closed questions and broken links."""

from collections.abc import Iterable
from itertools import combinations

from ..model.form import Record
from .duplicates import normalize_text, properties, same_entity
from .lifecycle import Lifecycle


def conflicts(lifecycle: Lifecycle) -> dict[str, set[str]]:
    """Active records marked as conflicting, each with the ids it conflicts with."""
    active = [
        record
        for record in lifecycle.records
        if record["id"] in lifecycle.in_effect
        and (
            record.get("replaces")
            or record["kind"] == "profile"
            or (record["kind"] == "fact" and record.get("key"))
        )
    ]
    found: dict[str, set[str]] = {}
    for a, b in combinations(active, 2):
        if not _conflict(a, b):
            continue
        if _cleared(a, b):
            continue
        found.setdefault(a["id"], set()).add(b["id"])
        found.setdefault(b["id"], set()).add(a["id"])
    return found


def open_questions(lifecycle: Lifecycle) -> dict[str, list[str]]:
    """For each record, the open questions linked to it by related, either way:
    a doubt about it that the user has not resolved yet."""
    records = lifecycle.records
    questions = set()
    for record in records:
        if record["kind"] != "question" or record["id"] not in lifecycle.in_effect:
            continue
        questions.add(record["id"])
    found: dict[str, set[str]] = {}
    for record in records:
        for other in record.get("related") or []:
            if record["id"] in questions:
                found.setdefault(other, set()).add(record["id"])
            if other in questions:
                found.setdefault(record["id"], set()).add(other)
    return {record_id: sorted(ids) for record_id, ids in found.items()}


def broken_links(checked: Iterable[Record], everything: Iterable[Record]) -> list[str]:
    """Links of active `checked` records to records not in `everything`."""
    known = {record["id"] for record in everything}
    problems = []
    for record in checked:
        for other in [*(record.get("replaces") or []), record.get("replaced_by")]:
            if other and other not in known:
                problems.append(
                    f"{record['id']} has a missing version {other}. "
                    "Fix: restore the missing record from your backup or Git."
                )
        if record.get("state") != "active":
            continue
        links = [("question_id", record.get("question_id"))]
        links += [("related", other) for other in record.get("related") or []]
        for field, other in links:
            if other is None or other in known:
                continue
            problems.append(
                f"{record['id']} links to {other}, which does not exist. Fix: "
                "restore that record, or remove the link with edit_record replace "
                f'and clear: ["{field}"].'
            )
    return problems


def _conflict(a: Record, b: Record) -> bool:
    # Two new versions of one record: whichever way their scopes lie.
    if set(a.get("replaces") or []) & set(b.get("replaces") or []):
        return True
    # A deeper scope overrides a broader one, so only a shared scope conflicts.
    if not set(a["scopes"]) & set(b["scopes"]):
        return False
    if a["kind"] == "fact" and b["kind"] == "fact":
        return _facts_differ(a, b)
    if same_entity(a, b):
        return _properties_differ(a, b)
    return False


def _facts_differ(a: Record, b: Record) -> bool:
    if not a.get("key") or not b.get("key"):
        return False
    if normalize_text(a["key"]) != normalize_text(b["key"]):
        return False
    return normalize_text(a.get("value") or "") != normalize_text(b.get("value") or "")


def _properties_differ(a: Record, b: Record) -> bool:
    b_properties = properties(b)
    for name, value in properties(a).items():
        if name in b_properties and b_properties[name] != value:
            return True
    return False


def _cleared(a: Record, b: Record) -> bool:
    """The user said the pair does not conflict, on either record."""
    a_cleared = (a.get("marks") or {}).get("not_conflict", [])
    b_cleared = (b.get("marks") or {}).get("not_conflict", [])
    return b["id"] in a_cleared or a["id"] in b_cleared
