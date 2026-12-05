"""Record files and project settings."""

import hashlib
import json
import os
import tempfile
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path

from ..model.form import (
    FORM,
    FORMAT_VERSION,
    LEGACY_FIELDS,
    SERVICE_ORDER,
    Record,
    normalized,
    stored_errors,
)
from ..model.json import JSONValue, json_value
from .project import Project

CONFLICT_MARKERS = ("<<<<<<< ", "=======", ">>>>>>> ")


class RecoveryError(Exception):
    """An interrupted approved write needs the user's original checkout or files."""


def write_record(folder: Path, record: Record) -> None:
    """Write `<folder>/<kind>/<id>.json`, replacing the file in one step:
    id, form fields, legacy fields it has, then service fields; empty values as
    null."""
    _write_json(folder / record["kind"] / f"{record['id']}.json", _stored(record))


def _stored(record: Record) -> dict[str, object]:
    known = {"id", "kind", *(field.name for field in FORM[record["kind"]])}
    unknown = set(record) - known - set(LEGACY_FIELDS) - set(SERVICE_ORDER)
    if unknown:
        raise ValueError(f"{record['id']}: unknown fields {sorted(unknown)}")
    data = {"id": record["id"], **normalized(record)}
    for name in LEGACY_FIELDS:
        if name in record:
            data[name] = record[name]
    for name in SERVICE_ORDER:
        data[name] = record.get(name)
    data["format_version"] = record.get("format_version", FORMAT_VERSION)
    return data


def write_records(project: Project, records: Sequence[Record]) -> None:
    """Publish an approved batch under the session lock, resumable after a crash."""
    journal = project.write_journal
    if journal.exists():
        raise RecoveryError(
            f"Cannot start another record write: recover {journal} first."
        )
    changes = []
    for record in records:
        path = project.records / record["kind"] / f"{record['id']}.json"
        changes.append({"before": _file_hash(path), "after": _stored(record)})
    _write_json(
        journal,
        {
            "base": str(project.base),
            "checkout": asdict(project.checkout())
            if project.mode == "shared"
            else None,
            "records": changes,
        },
    )
    recover_records(project)


def recover_records(project: Project) -> None:
    """Finish an interrupted approved batch under the session lock.

    A changed checkout or an external file edit blocks recovery rather than
    overwriting the new state. The journal remains available for explicit repair.
    """
    journal = project.write_journal
    if not journal.exists():
        return
    pending, problem = _read_json(project, journal)
    if problem:
        raise RecoveryError(f"Cannot recover approved record write: {problem}")
    assert pending is not None
    checkout = asdict(project.checkout()) if project.mode == "shared" else None
    if pending.get("base") != str(project.base) or pending.get("checkout") != checkout:
        raise RecoveryError(
            f"Cannot recover {journal}: the storage location, branch or commit "
            "changed. Return to the original checkout before reading or writing."
        )
    changes = pending.get("records")
    if not isinstance(changes, list) or not changes:
        raise RecoveryError(
            f"Cannot recover {journal}: records must be a non-empty list."
        )
    writes: list[tuple[Path, dict[str, JSONValue]]] = []
    for change in changes:
        if not isinstance(change, dict) or not isinstance(change.get("after"), dict):
            raise RecoveryError(
                f"Cannot recover {journal}: each change needs a record."
            )
        record = change["after"]
        assert isinstance(record, dict)
        errors = stored_errors(record)
        identity = record.get("id")
        kind = record.get("kind")
        if errors or not isinstance(identity, str) or kind not in FORM:
            raise RecoveryError(f"Cannot recover {journal}: invalid record: {errors}.")
        assert isinstance(kind, str)
        if identity in (".", "..") or "/" in identity or "\\" in identity:
            raise RecoveryError(
                f"Cannot recover {journal}: invalid record id {identity!r}."
            )
        path = project.records / kind / f"{identity}.json"
        before = change.get("before")
        if before is not None and not isinstance(before, str):
            raise RecoveryError(f"Cannot recover {journal}: invalid prior file hash.")
        current_hash = _file_hash(path)
        if current_hash == before:
            writes.append((path, record))
            continue
        current, error = _read_json(project, path) if path.exists() else (None, None)
        if error or current != record:
            raise RecoveryError(
                f"Cannot recover {journal}: {path} changed outside the approved "
                "write. Restore its original or approved contents before recovery."
            )
    for path, record in writes:
        _write_json(path, record)
    journal.unlink()


def _file_hash(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def read_records(project: Project, folder: Path) -> tuple[list[Record], list[str]]:
    """All readable records of a folder, and a line for each damaged file."""
    records: list[Record] = []
    problems = []
    for path in sorted(folder.glob("*/*.json")):
        data, problem = _read_json(project, path)
        if problem:
            problems.append(problem)
            continue
        assert data is not None
        if "see_also" in data:
            problems.append(
                f"{project.shown(path)} uses the old see_also field. "
                "Migrate this project's record files to related "
                "before using RatifyPoint 3."
            )
            continue
        violations = stored_errors(data)
        if data.get("id") != path.stem or data.get("kind") != path.parent.name:
            violations.append("Record id or kind does not match its file path.")
        if violations:
            problems.append(f"{project.shown(path)} is invalid: {' '.join(violations)}")
            continue
        records.append(data)
    return records, problems


def read_language(project: Project) -> tuple[str | None, list[str]]:
    """The records language; none while settings are missing or damaged."""
    if not project.settings.exists():
        return None, []
    data, problem = _read_json(project, project.settings)
    if problem:
        return None, [problem]
    assert data is not None
    language = data.get("language")
    if not isinstance(language, str) or not language.strip():
        return None, [
            f"{project.shown(project.settings)}: language must be non-empty text."
        ]
    return language, []


def write_language(project: Project, language: str) -> None:
    _write_json(project.settings, {"language": language})


def _read_json(
    project: Project, path: Path
) -> tuple[dict[str, JSONValue] | None, str | None]:
    shown = project.shown(path)
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as error:
        return None, (
            f"{shown} is not valid UTF-8 (byte {error.start}). "
            "Fix: restore or correct the file."
        )
    if any(line.startswith(CONFLICT_MARKERS) for line in text.splitlines()):
        return None, (
            f"{shown} has Git merge conflict markers. "
            "Fix: resolve the merge conflict in this file."
        )
    try:
        data = json_value(json.loads(text), shown)
    except json.JSONDecodeError as error:
        fix = "correct the file"
        if project.in_git(path):
            fix = "correct the file or restore it from Git"
        return None, f"{shown} is not valid JSON (line {error.lineno}). Fix: {fix}."
    except ValueError as error:
        return None, str(error)
    if not isinstance(data, dict):
        return (
            None,
            f"{shown} must contain a JSON object. Fix: restore or correct the file.",
        )
    return data, None


def _write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False
    ) as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
        file.write("\n")
    os.replace(file.name, path)
