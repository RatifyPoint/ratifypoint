"""The nine record kinds, their fields and the form check.

FORM is the table of fields that both the form check and get_record_form
read. Rules spanning several fields (ADR options, fact observed_at, profile
entity_type, date order) are not in the table: see _kind_errors.
"""

import difflib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import PurePosixPath, PureWindowsPath
from typing import Any

from pydantic import ValidationError

from .json import json_value
from .profile import profile_properties
from .provenance import Provenance
from .scope import STORE_WIDE
from .time import boundary

# A saved record: form fields plus the fields RatifyPoint sets.
Record = Mapping[str, Any]
DEFAULT_TEXT_LIMIT = 1000


@dataclass(frozen=True)
class Field:
    """One field of a record.

    `type` selects the validator in `_CHECKS`. `limit` counts characters,
    per item for lists.
    """

    name: str
    type: str
    required: bool = False
    limit: int = DEFAULT_TEXT_LIMIT
    values: tuple[str, ...] = ()
    min_items: int = 0
    max_items: int | None = None
    fields: tuple["Field", ...] = ()


LEVELS = ("low", "medium", "high")
# The states of a record; "closed" is computed for questions.
STATES = ("active", "outdated", "replaced", "closed")
MAX_RELATED = 10
FORMAT_VERSION = 4

# Set by RatifyPoint, in file order; the agent never
# sends them.
SERVICE_ORDER = (
    "author",
    "producer",
    "confirmation",
    "created_at",
    "state",
    "replaced_by",
    "replaces",
    "answered_by",
    "marks",
    "state_changed",
    "metadata_history",
    "provenance",
    "knowledge_hash",
    "format_version",
)
SERVICE_FIELDS = frozenset({"id", *SERVICE_ORDER})
# Fields of records saved by earlier versions: kept as they are, never read.
LEGACY_FIELDS = ("source",)

HEAD = (
    Field("title", "line", required=True, limit=120),
    Field("statement", "text", required=True),
)

TAIL = (
    Field("scopes", "paths", required=True, min_items=1, max_items=32),
    Field("exclusions", "paths", max_items=32),
    Field("areas", "texts", max_items=5),
    Field("additions", "text", limit=20000),
    Field("effective_from", "boundary"),
    Field("effective_until", "boundary"),
    Field("question_id", "text"),
    Field("related", "texts", max_items=MAX_RELATED),
)

KIND_FIELDS: dict[str, tuple[Field, ...]] = {
    "rule": (
        Field("type", "enum", required=True, values=("required", "forbidden")),
        Field("when", "text"),
        Field("why", "text"),
        Field("how_to_verify", "text"),
    ),
    "recommendation": (
        Field("when", "text"),
        Field("why", "text"),
        Field("when_to_deviate", "text"),
    ),
    "decision": (Field("decided_by", "text"),),
    "adr": (
        Field("context", "text", required=True),
        Field("decision_drivers", "texts", required=True, min_items=1),
        # Exactly one of options (2+) and no_alternatives_because: checked below.
        Field(
            "options",
            "objects",
            fields=(
                Field("name", "text", required=True),
                Field("pros", "texts", required=True, min_items=1),
                Field("cons", "texts", required=True, min_items=1),
            ),
        ),
        Field("no_alternatives_because", "text"),
        Field("chosen_option", "text", required=True),
        Field("rationale", "text", required=True),
        Field(
            "consequences",
            "object",
            required=True,
            fields=(
                Field("positive", "texts", required=True, min_items=1),
                Field("negative", "texts", required=True, min_items=1),
            ),
        ),
        Field("decided_by", "text"),
    ),
    "fact": (
        Field(
            "known_how",
            "enum",
            required=True,
            values=(
                "verified",
                "user-stated",
                "agent-inferred",
                "assumption",
                "source-stated",
            ),
        ),
        Field("observed_at", "boundary"),
        Field("key", "text"),
        Field("value", "text"),
    ),
    "risk": (
        Field("likelihood", "enum", values=LEVELS),
        Field("impact", "enum", values=LEVELS),
        Field("mitigation", "text"),
    ),
    "procedure": (
        Field("trigger", "text"),
        Field("steps", "texts", required=True, limit=500, min_items=1, max_items=50),
        Field("expected_result", "text"),
        Field("preconditions", "text"),
        Field("abort_when", "text"),
        Field("must_not", "text"),
        Field("rollback", "text"),
    ),
    "question": (
        Field("until_answered", "text"),
        Field("resolution_criteria", "text"),
        Field("ask", "text"),
    ),
    "profile": (
        Field("entity_type", "text", required=True),
        Field("entity_name", "text", required=True),
        Field(
            "properties",
            "json_object",
            required=True,
            min_items=1,
        ),
    ),
}

KINDS = tuple(KIND_FIELDS)

FORM: dict[str, tuple[Field, ...]] = {
    kind: HEAD + KIND_FIELDS[kind] + TAIL for kind in KINDS
}


def form_errors(record: Mapping[str, object]) -> list[str]:
    """All form errors of one record, as `<field>: <problem>. Fix: <what to do>.`"""
    kind = record.get("kind")
    if kind is None:
        return [f"kind: required field is missing. Fix: add kind ({_or(KINDS)})."]
    if not isinstance(kind, str) or kind not in FORM:
        return [f'kind: "{kind}" is not allowed. Fix: use {_or(KINDS)}.']
    fields = {name: value for name, value in record.items() if name != "kind"}
    return _object_errors(fields, FORM[kind], "", kind) + _kind_errors(kind, record)


def normalized(record: Mapping[str, object]) -> dict[str, object]:
    """The record in form order, empty values as null. Only for a valid record."""
    kind = str(record["kind"])
    result: dict[str, object] = {"kind": kind}
    for field in FORM[kind]:
        value = record.get(field.name)
        if value == "" or value == []:
            value = None
        result[field.name] = value
    return result


def stored_errors(record: Mapping[str, object]) -> list[str]:
    """Validate stored knowledge and service fields without changing fingerprints."""
    knowledge = {
        name: value
        for name, value in record.items()
        if name not in SERVICE_FIELDS and name not in LEGACY_FIELDS
    }
    if record.get("kind") == "profile":
        try:
            knowledge["properties"] = profile_properties(record.get("properties"))
        except ValueError as error:
            return [str(error)]
    errors = form_errors(knowledge)
    service = {name: record[name] for name in SERVICE_ORDER if name in record}
    service["id"] = record.get("id")
    service.pop("format_version", None)
    errors += _object_errors(
        service,
        (
            Field("id", "text", required=True),
            Field("author", "author", required=True),
            Field("producer", "text"),
            Field(
                "confirmation", "enum", required=True, values=("agent", "elicitation")
            ),
            Field("created_at", "timestamp", required=True),
            Field(
                "state",
                "enum",
                required=True,
                values=("active", "replaced", "outdated"),
            ),
            Field("replaced_by", "text"),
            Field(
                "metadata_history",
                "objects",
                fields=(
                    Field("at", "timestamp", required=True),
                    Field("before", "json_object", required=True, min_items=1),
                ),
            ),
            Field("replaces", "texts"),
            Field("answered_by", "text"),
            Field("knowledge_hash", "text", required=True),
            Field("provenance", "json_object"),
            Field(
                "marks",
                "object",
                fields=(
                    Field("checked", "timestamp"),
                    Field("not_conflict", "texts"),
                    Field("related_review", "json_object"),
                ),
            ),
            Field(
                "state_changed",
                "object",
                fields=(
                    Field("by", "author", required=True),
                    Field("provenance", "json_object"),
                    Field("at", "timestamp", required=True),
                    Field(
                        "confirmation",
                        "enum",
                        required=True,
                        values=("agent", "elicitation"),
                    ),
                ),
            ),
        ),
        "",
        "stored record",
    )
    history = service.get("metadata_history")
    if not errors and isinstance(history, list):
        mutable = {
            "state",
            "replaced_by",
            "answered_by",
            "state_changed",
            "marks",
            "areas",
            "related",
            "knowledge_hash",
        }
        for event in history:
            if set(event["before"]) - mutable:
                errors.append("metadata_history: cannot overwrite immutable fields.")
    for owner in (record, record.get("state_changed")):
        if isinstance(owner, Mapping) and "provenance" in owner:
            try:
                evidence = Provenance.model_validate(owner["provenance"])
            except ValidationError as exc:
                errors.append(
                    "provenance: " + exc.errors(include_input=False)[0]["msg"]
                )
            else:
                if set(evidence.fields) - knowledge.keys():
                    errors.append("provenance: unknown record fields.")
    version = record.get("format_version")
    if type(version) is not int or version != FORMAT_VERSION:
        errors.append(f"format_version: expected {FORMAT_VERSION}, got {version!r}.")
    if record.get("state") == "replaced" and not record.get("replaced_by"):
        errors.append("replaced_by: a replaced record must name its successor.")
    return errors


def _object_errors(
    value: Mapping[str, object], fields: tuple[Field, ...], prefix: str, owner: str
) -> list[str]:
    names = [field.name for field in fields]
    errors = []
    for key in value:
        if key in names:
            continue
        if key in SERVICE_FIELDS:
            errors.append(f"{prefix}{key}: set by RatifyPoint. Fix: remove this field.")
            continue
        close = difflib.get_close_matches(key, names, n=1)
        hint = f" or use {close[0]}" if close else ""
        errors.append(
            f"{prefix}{key}: unknown field for {owner}. Fix: remove it{hint}."
        )
    for field in fields:
        errors += _value_errors(field, value.get(field.name), prefix + field.name)
    return errors


def _value_errors(field: Field, value: object, name: str) -> list[str]:
    if value is None or value == "":
        if not field.required:
            return []
        hint = f" ({_or(field.values)})" if field.values else ""
        return [f"{name}: required field is missing. Fix: add {field.name}{hint}."]
    return _CHECKS[field.type](field, value, name)


def _text(field: Field, value: object, name: str) -> list[str]:
    if not isinstance(value, str):
        return [_type_error(field, name, "a string")]
    if len(value) > field.limit:
        return [
            f"{name}: {len(value)} chars, limit {field.limit}. "
            f"Fix: shorten to {field.limit} chars or less."
        ]
    return []


def _line(field: Field, value: object, name: str) -> list[str]:
    errors = _text(field, value, name)
    if isinstance(value, str) and "\n" in value:
        errors.append(f"{name}: must be one line. Fix: remove the line breaks.")
    return errors


def _boundary(field: Field, value: object, name: str) -> list[str]:
    if isinstance(value, str):
        try:
            boundary(value, end=field.name == "effective_until")
        except (ValueError, OverflowError):
            pass
        else:
            return []
    return [f"{name}: expected YYYY-MM-DD or a timestamp with seconds and UTC offset."]


def _timestamp(field: Field, value: object, name: str) -> list[str]:
    if isinstance(value, str):
        try:
            datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            pass
        else:
            return []
    return [f"{name}: expected a UTC timestamp YYYY-MM-DDTHH:MM:SSZ."]


def _enum(field: Field, value: object, name: str) -> list[str]:
    if value not in field.values:
        return [f'{name}: "{value}" is not allowed. Fix: use {_or(field.values)}.']
    return []


def _texts(field: Field, value: object, name: str) -> list[str]:
    return _string_list(field, value, name, _text)


def _paths(field: Field, value: object, name: str) -> list[str]:
    return _string_list(field, value, name, _scope_path)


def _scope_path(field: Field, value: str, name: str) -> list[str]:
    errors = _text(field, value, name)
    if _outside_project(value):
        errors.append(
            f'{name}: path "{value}" is outside the project. '
            "Fix: use a path from the project root."
        )
    # Negation would hide where a record does not apply; exclusions say it.
    if value.startswith("!"):
        errors.append(f'{name}: "!" is not allowed. Fix: use exclusions instead.')
    if value != STORE_WIDE and (
        not value.startswith("./")
        or "//" in value
        or "\\" in value
        or ":" in value
        or "/./" in value
    ):
        errors.append(f"{name}: expected a project-qualified file or folder scope.")
    return errors


def _string_list(
    field: Field,
    value: object,
    name: str,
    check: Callable[[Field, str, str], list[str]],
) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        return [_type_error(field, name, "a list of strings")]
    errors = _count_errors(field, len(value), name)
    for number, item in enumerate(value, start=1):
        errors += check(field, item, f"{name}[{number}]")
    return errors


def _outside_project(path: str) -> bool:
    """True for an absolute path (POSIX or Windows) or a path climbing out with ..."""
    return (
        PurePosixPath(path).is_absolute()
        or PureWindowsPath(path).is_absolute()
        or ".." in PurePosixPath(path).parts
    )


def _object(field: Field, value: object, name: str) -> list[str]:
    if not isinstance(value, dict):
        return [_type_error(field, name, "an object")]
    return _object_errors(value, field.fields, f"{name}.", field.name)


def _author(field: Field, value: object, name: str) -> list[str]:
    if not isinstance(value, dict):
        return [_type_error(field, name, "an object")]
    # A historical author can coexist with a new state_changed.by on the same record.
    fields: tuple[Field, ...]
    if "name" in value:
        fields = (Field("name", "text", required=True), Field("email", "text"))
    else:
        fields = (
            Field("username", "text", required=True),
            Field("git_name", "text"),
            Field("git_email", "text"),
        )
    return _object_errors(value, fields, f"{name}.", field.name)


def _objects(field: Field, value: object, name: str) -> list[str]:
    if not isinstance(value, list):
        return [_type_error(field, name, "a list of objects")]
    errors = _count_errors(field, len(value), name)
    for number, item in enumerate(value, start=1):
        errors += _object(field, item, f"{name}[{number}]")
    return errors


def _json_object(field: Field, value: object, name: str) -> list[str]:
    if not isinstance(value, dict):
        return [
            _type_error(field, name, "a JSON object with keys chosen for this entity")
        ]
    try:
        json_value(value, name)
    except ValueError as error:
        return [str(error)]
    return _count_errors(field, len(value), name)


_CHECKS: dict[str, Callable[[Field, object, str], list[str]]] = {
    "text": _text,
    "line": _line,
    "boundary": _boundary,
    "timestamp": _timestamp,
    "enum": _enum,
    "texts": _texts,
    "paths": _paths,
    "object": _object,
    "author": _author,
    "objects": _objects,
    "json_object": _json_object,
}


def _kind_errors(kind: str, record: Mapping[str, object]) -> list[str]:
    """Rules that span several fields."""
    errors = []
    start, end = record.get("effective_from"), record.get("effective_until")
    if isinstance(start, str) and isinstance(end, str) and start and end:
        try:
            ordered = boundary(start) < boundary(end, end=True)
        except (ValueError, OverflowError):
            pass  # Individual field errors already identify invalid bounds.
        else:
            if not ordered:
                errors.append("effective_from: must precede the end of validity.")
    if kind == "adr":
        errors += _adr_errors(record)
    if kind == "fact" and record.get("known_how") == "verified":
        if not record.get("observed_at"):
            errors.append(
                "observed_at: required when known_how is verified. "
                "Fix: add the date it was checked."
            )
    entity_type = record.get("entity_type")
    if kind == "profile" and isinstance(entity_type, str):
        if entity_type != entity_type.lower():
            errors.append(
                f'entity_type: must be lowercase. Fix: use "{entity_type.lower()}".'
            )
    return errors


def _adr_errors(record: Mapping[str, object]) -> list[str]:
    options = record.get("options")
    no_alternatives = record.get("no_alternatives_because")
    if options and no_alternatives:
        return [
            "options: set together with no_alternatives_because. "
            "Fix: keep only one of them."
        ]
    if not options and not no_alternatives:
        return [
            "options: required field is missing. "
            "Fix: add the options considered, or set no_alternatives_because."
        ]
    if isinstance(options, list) and len(options) < 2:
        return [
            f"options: {len(options)} option, at least 2 needed. "
            "Fix: add the options considered, or set no_alternatives_because."
        ]
    return []


def _count_errors(field: Field, count: int, name: str) -> list[str]:
    if count < field.min_items:
        return [f"{name}: at least {field.min_items} needed. Fix: add {field.name}."]
    if field.max_items is not None and count > field.max_items:
        return [
            f"{name}: {count} items, limit {field.max_items}. "
            f"Fix: keep {field.max_items} or fewer."
        ]
    return []


def _type_error(field: Field, name: str, expected: str) -> str:
    return f"{name}: must be {expected}. Fix: send {field.name} as {expected}."


def _or(values: tuple[str, ...]) -> str:
    return ", ".join(values[:-1]) + " or " + values[-1]
