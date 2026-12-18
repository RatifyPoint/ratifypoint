"""Review the versions named by related without treating them as dependencies."""

import hashlib
import json

from ..model.form import Record
from .integrity import knowledge_hash
from .lifecycle import Lifecycle


def related_snapshot(record: Record, lifecycle: Lifecycle) -> dict[str, str]:
    """Fingerprint linked knowledge and its successors, excluding review metadata.

    Confirming either record must not cause another review by itself. Knowledge,
    replacement and validity changes do; links keep their original version IDs.
    """
    snapshot = {}
    for identity in record.get("related") or []:
        target = lifecycle.by_id.get(identity)
        versions = [] if target is None else [target, *lifecycle.successors(target)]
        contents = [
            {
                "id": version["id"],
                "knowledge": knowledge_hash(version),
                "state": lifecycle.states[version["id"]],
                "in_effect": version["id"] in lifecycle.in_effect,
            }
            for version in versions
        ]
        text = json.dumps(contents, sort_keys=True, separators=(",", ":"))
        snapshot[identity] = hashlib.sha256(text.encode()).hexdigest()
    return snapshot


def related_changes(record: Record, lifecycle: Lifecycle) -> list[str]:
    """Linked IDs needing a review, never a verdict that this record is invalid."""
    previous = (record.get("marks") or {}).get("related_review")
    if previous is not None and (
        not isinstance(previous, dict)
        or not all(
            isinstance(key, str) and isinstance(value, str)
            for key, value in previous.items()
        )
    ):
        raise ValueError(
            f"{record['id']}: marks.related_review must map IDs to fingerprints."
        )
    changed = []
    for identity, digest in related_snapshot(record, lifecycle).items():
        # Migrated links need an initial review: the originally reviewed
        # contents were not recorded.
        if previous is None or previous.get(identity) != digest:
            changed.append(identity)
    return changed


def incoming_links(lifecycle: Lifecycle, targets: list[Record]) -> list[str]:
    """Find visible records citing any original in the affected version chains."""
    affected = {record["id"] for record in targets}
    pending = list(targets)
    while pending:
        for previous in pending.pop().get("replaces") or []:
            if previous in lifecycle.by_id and previous not in affected:
                affected.add(previous)
                pending.append(lifecycle.by_id[previous])
    return sorted(
        record["id"]
        for record in lifecycle.delivered
        if record["id"] not in affected
        and affected.intersection(record.get("related") or [])
    )
