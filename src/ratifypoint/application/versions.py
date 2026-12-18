"""Store complete approved versions and the metadata needed for earlier views."""

from dataclasses import dataclass

from ..knowledge import Lifecycle, knowledge_hash
from ..knowledge.related import related_snapshot
from ..model import new_id, normalized
from ..model.form import Record
from ..model.time import now
from ..storage import Store, write_record
from ..storage.author import Author
from ..storage.files import write_records


@dataclass(frozen=True)
class Revision:
    """A complete new record and the exact versions it supersedes, if any."""

    contents: Record
    targets: tuple[Record, ...] = ()


def metadata_change(
    record: Record,
    author: Author,
    store: Store,
    stamp: str,
    evidence: dict[str, object] | None = None,
    /,
    **changes: object,
) -> Record:
    """Keep prior values of mutable fields without copying the knowledge body."""
    before = {key: record.get(key) for key in (*changes, "state_changed")}
    event = {"at": stamp, "before": before}
    return {
        **record,
        **changes,
        "metadata_history": [*(record.get("metadata_history") or []), event],
        "state_changed": {
            "by": author.as_record(store),
            "at": stamp,
            "confirmation": "elicitation",
            **({"provenance": evidence} if evidence else {}),
        },
    }


def publish(
    store: Store,
    author: Author,
    records: list[Record],
    revisions: list[Revision],
    producer: str | None,
    provenance: dict[str, object] | None = None,
) -> list[Record]:
    """Commit a confirmed set under one lock, timestamp and recovery journal."""
    stamp = now()
    current = {record["id"]: record for record in records}
    taken = {identity.partition("~")[2] for identity in current}
    created: list[dict[str, object]] = []
    retired: list[Record] = []
    for revision in revisions:
        record = revision.contents
        suffix = new_id(record["kind"], record["title"], taken)
        taken.add(suffix)
        identity = store.name + "~" + suffix
        saved = normalized(record)
        saved.update(
            id=identity,
            author=author.as_record(store),
            producer=producer,
            confirmation="elicitation",
            created_at=stamp,
            state="active",
            replaces=[r["id"] for r in revision.targets] or None,
        )
        if provenance:
            saved["provenance"] = provenance
        saved["knowledge_hash"] = knowledge_hash(saved)
        created.append(saved)
        current[identity] = saved
        for target in revision.targets:
            previous = metadata_change(
                target,
                author,
                store,
                stamp,
                state="replaced",
                replaced_by=identity,
                answered_by=None,
            )
            retired.append(previous)
            current[target["id"]] = previous
    # Each new record must see the final versions of its peers.
    lifecycle = Lifecycle(current.values(), stamp)
    for saved in created:
        saved["marks"] = {"related_review": related_snapshot(saved, lifecycle)}
    if len(created) == 1 and not retired:
        write_record(store.records, created[0])
    else:
        write_records(store, [*created, *retired])
    return list(created)
