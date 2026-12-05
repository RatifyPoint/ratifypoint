"""A record as the user reads it: words, not JSON."""

import json

from ..model.form import FORM, Record
from ..model.scope import scopes_text

# Shown in lines of their own.
OWN_LINES = frozenset(
    {"title", "statement", "scopes", "exclusions", "areas", "question_id"}
)


def noun(kind: str) -> str:
    if kind == "adr":
        return "ADR"
    return kind


def head_lines(record: Record) -> list[str]:
    """What it is, where it applies and its essence on one line each: Claude Code
    shows only the first 3 lines of a window."""
    return [
        f"{noun(record['kind'])}: {record['title']}",
        f"Applies to: {scopes_text(record['scopes'], record.get('exclusions'))}",
        " ".join(record["statement"].split()),
    ]


def card(record: Record) -> str:
    """The whole record: the head, the other fields named in words and the tags."""
    lines = [
        f"{noun(record['kind'])}: {record['title']}",
        f"Applies to: {scopes_text(record['scopes'], record.get('exclusions'))}",
        record["statement"],
    ]
    for field in FORM[record["kind"]]:
        value = record.get(field.name)
        if value is None or value == "" or value == [] or field.name in OWN_LINES:
            continue
        shown = (
            json.dumps(value, ensure_ascii=False, indent=2)
            if field.name == "properties"
            else value_text(value)
        )
        lines.append(f"{field_label(field.name)}: {shown}")
    if record.get("question_id"):
        lines.append(f"Answers the question {record['question_id']}.")
    if record.get("areas"):
        lines.append(f"Tags (for search): {', '.join(record['areas'])}")
    return "\n".join(lines)


def field_label(name: str) -> str:
    return name.replace("_", " ").capitalize()


def value_text(value: object) -> str:
    """Lists by semicolons, objects as `name: value`; a profile property as
    `address: dev-1`."""
    if isinstance(value, list):
        return "; ".join(value_text(item) for item in value)
    if isinstance(value, dict) and set(value) == {"name", "value"}:
        return f"{value['name']}: {value_text(value['value'])}"
    if isinstance(value, dict):
        return ", ".join(f"{name}: {value_text(item)}" for name, item in value.items())
    return str(value)
