"""Writing records: a new record and a new version of one (shared by save and edit)."""

from datetime import UTC, date, datetime

from ..knowledge import Lifecycle, knowledge_hash
from ..knowledge.related import related_snapshot
from ..model import new_id, normalized
from ..model.form import Record
from ..storage import Store, write_record
from ..storage.author import Author
from ..storage.files import write_records


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def create(
    store: Store,
    author: Author,
    records: list[Record],
    record: Record,
    producer: str | None,
    confirmation: str,
    replaces: list[Record] | None = None,
    provenance: dict[str, object] | None = None,
) -> Record:
    """Store a new record: id, author, time and the fingerprint of the knowledge
    are set here."""
    taken = {saved["id"].partition("~")[2] for saved in records}
    saved = normalized(record)
    saved["id"] = store.name + "~" + new_id(record["kind"], record["title"], taken)
    saved["author"] = author.as_record(store)
    saved["producer"] = producer
    saved["confirmation"] = confirmation
    saved["created_at"] = now()
    saved["state"] = "active"
    saved["replaces"] = [previous["id"] for previous in replaces] if replaces else None
    if provenance:
        saved["provenance"] = provenance
    saved["knowledge_hash"] = knowledge_hash(saved)
    saved["marks"] = {
        "related_review": related_snapshot(
            saved, Lifecycle([*records, saved], date.today().isoformat())
        )
    }
    if replaces:
        retired = [
            {
                **previous,
                "state": "replaced",
                "replaced_by": saved["id"],
                "answered_by": None,
                "state_changed": {
                    "by": saved["author"],
                    "at": saved["created_at"],
                    "confirmation": confirmation,
                },
            }
            for previous in replaces
        ]
        write_records(store, [saved, *retired])
    else:
        write_record(store.records, saved)
    return saved


def retire(
    store: Store,
    author: Author,
    old: Record,
    state: str,
    confirmation: str,
    replaced_by: str | None = None,
    answered_by: str | None = None,
    provenance: dict[str, object] | None = None,
) -> None:
    """Change the state of a record, with who, when and how."""
    changed = {
        **old,
        "state": state,
        "replaced_by": replaced_by,
        "answered_by": answered_by,
        "state_changed": {
            "by": author.as_record(store),
            "at": now(),
            "confirmation": confirmation,
            **({"provenance": provenance} if provenance else {}),
        },
    }
    write_record(store.records, changed)
