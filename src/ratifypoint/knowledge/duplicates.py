"""Duplicates: the same essence in the same place, whatever the kind."""

import json
from collections.abc import Iterable
from dataclasses import dataclass

from ..model.form import LEGACY_FIELDS, SERVICE_FIELDS, Record
from ..model.profile import profile_properties
from ..model.time import boundary
from .lifecycle import Lifecycle

# Strongest first: of two duplicates the stronger kind stays.
WEIGHT = (
    "rule",
    "adr",
    "decision",
    "recommendation",
    "procedure",
    "fact",
    "risk",
    "question",
)

# Not details: set by RatifyPoint, kept from earlier versions, or not knowledge
# (the title).
NOT_DETAILS = SERVICE_FIELDS | set(LEGACY_FIELDS) | {"kind", "title"}


@dataclass(frozen=True)
class Duplicate:
    """The saved record a new one repeats, the kind to keep, and whether the new
    record adds anything."""

    record: Record
    kind: str
    news: bool


def duplicate_of(
    new: Record, records: Iterable[Record], today: str
) -> Duplicate | None:
    """The active record that `new` duplicates, from the same storage."""
    lifecycle = Lifecycle(records, today)
    return matching_record(
        new, (r for r in lifecycle.records if lifecycle.states[r["id"]] == "active")
    )


def matching_record(new: Record, eligible: Iterable[Record]) -> Duplicate | None:
    """Compare approved contents or simultaneous proposals without synthetic IDs."""
    for record in eligible:
        if not _same_place(new, record):
            continue
        if not _periods_overlap(new, record):
            continue
        if new["kind"] == "profile" or record["kind"] == "profile":
            if not same_entity(new, record):
                continue
            return Duplicate(record, "profile", _new_properties(new, record))
        if not _same_essence(new, record):
            continue
        kind = min(new["kind"], record["kind"], key=WEIGHT.index)
        return Duplicate(record, kind, _has_details(new, record))
    return None


def normalize_text(text: str) -> str:
    """Case, spacing, line breaks and a final dot do not matter."""
    return " ".join(text.lower().split()).removesuffix(".")


def same_entity(a: Record, b: Record) -> bool:
    """Two profiles of one entity: same type and name."""
    if a["kind"] != "profile" or b["kind"] != "profile":
        return False
    same_type = normalize_text(a["entity_type"]) == normalize_text(b["entity_type"])
    same_name = normalize_text(a["entity_name"]) == normalize_text(b["entity_name"])
    return same_type and same_name


def properties(record: Record) -> dict[str, str]:
    """Canonical JSON values: keys, scalar types and nested structure matter."""
    return {
        name: json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)
        for name, value in profile_properties(record["properties"]).items()
    }


def _same_place(a: Record, b: Record) -> bool:
    same_scopes = set(a["scopes"]) == set(b["scopes"])
    same_exclusions = set(a.get("exclusions") or []) == set(b.get("exclusions") or [])
    return same_scopes and same_exclusions


def _periods_overlap(a: Record, b: Record) -> bool:
    for first, second in ((a, b), (b, a)):
        start, end = first.get("effective_from"), second.get("effective_until")
        if start and end and boundary(start) >= boundary(end, end=True):
            return False
    return True


def _same_essence(a: Record, b: Record) -> bool:
    return normalize_text(a["statement"]) == normalize_text(b["statement"])


def _has_details(new: Record, saved: Record) -> bool:
    """True if `new` has a filled field that `saved` lacks or states differently."""
    for name, value in new.items():
        if name in NOT_DETAILS:
            continue
        if value in (None, "", []):
            continue
        if not _same_value(value, saved.get(name)):
            return True
    return False


def _same_value(a: object, b: object) -> bool:
    if isinstance(a, str) and isinstance(b, str):
        return normalize_text(a) == normalize_text(b)
    if isinstance(a, list) and isinstance(b, list):
        if all(isinstance(item, str) for item in a + b):
            return {normalize_text(x) for x in a} == {normalize_text(x) for x in b}
    return a == b


def _new_properties(new: Record, saved: Record) -> bool:
    saved_properties = properties(saved)
    for name, value in properties(new).items():
        if saved_properties.get(name) != value:
            return True
    return False
