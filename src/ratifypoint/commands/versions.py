"""Writing records: a new record and a new version of one (shared by save and edit)."""

import subprocess
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from ..knowledge import Lifecycle, knowledge_hash
from ..knowledge.related import related_snapshot
from ..model import new_id, normalized
from ..model.form import Record
from ..storage import Project, read_records, write_record
from ..storage.files import write_records


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def author(root: Path) -> dict[str, str]:
    """The author from the user's Git settings."""
    return {"name": _config(root, "user.name"), "email": _config(root, "user.email")}


def create(
    project: Project,
    record: Record,
    producer: str | None,
    confirmation: str,
    replaces: list[Record] | None = None,
) -> dict[str, Any]:
    """Store a new record: id, author, time and the fingerprint of the knowledge
    are set here."""
    records, _ = read_records(project, project.records)
    taken = {saved["id"] for saved in records}
    saved: dict[str, Any] = normalized(record)
    saved["id"] = new_id(saved["kind"], saved["title"], taken)
    saved["author"] = author(project.root)
    saved["producer"] = producer
    saved["confirmation"] = confirmation
    saved["created_at"] = now()
    saved["state"] = "active"
    saved["replaces"] = [previous["id"] for previous in replaces] if replaces else None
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
        write_records(project, [saved, *retired])
    else:
        write_record(project.records, saved)
    return saved


def retire(
    project: Project,
    old: Record,
    state: str,
    confirmation: str,
    replaced_by: str | None = None,
    answered_by: str | None = None,
) -> None:
    """Change the state of a record, with who, when and how."""
    changed = {
        **old,
        "state": state,
        "replaced_by": replaced_by,
        "answered_by": answered_by,
        "state_changed": {
            "by": author(project.root),
            "at": now(),
            "confirmation": confirmation,
        },
    }
    write_record(project.records, changed)


def _config(root: Path, key: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(root), "config", "--get", key],
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()
