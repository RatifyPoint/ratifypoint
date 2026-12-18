"""Compact agent forms derived from the record validator's field definitions."""

import json

from ..model.form import DEFAULT_TEXT_LIMIT, HEAD, KIND_FIELDS, TAIL, Field

KIND_MEANINGS = {
    "rule": "binding obligation or prohibition",
    "recommendation": "preferred practice",
    "decision": "approved choice",
    "adr": "architecture decision with rationale and tradeoffs",
    "fact": "observation",
    "risk": "possible adverse outcome",
    "procedure": "repeatable steps and safeguards",
    "question": "unresolved issue, grants no permission",
    "profile": "one entity's current parameters and restrictions",
}

HINTS = {
    "title": "include the key point",
    "statement": "current terms and exceptions",
    "scopes": 'narrowest file, folder/ or glob. "." project, "./" entire store. No !',
    "exclusions": "excluded paths or globs",
    "areas": "reuse topic labels",
    "additions": "background only",
    "effective_from": "set when start is known, else registration",
    "effective_until": "exclusive instant or inclusive day",
    "question_id": "closes this question",
    "related": "linked IDs",
    "type": "for forbidden, state the prohibited action",
    "when": "condition or event",
    "decided_by": "if different from author",
    "known_how": "verified requires observed_at",
    "key": "same key with different values flags conflict",
    "entity_type": "lowercase",
    "properties": "complete JSON object, preserve existing fields, never secrets",
}

KIND_RULES = {
    "adr": "Give at least two options or no_alternatives_because, never both.",
    "profile": "Find and update an existing entity first. Include its name in title.",
    "procedure": "Keep safeguards. Reference shared procedures instead of copying.",
    "question": "Only include explicit interim instructions.",
}

EXAMPLES: dict[str, dict[str, object]] = {
    "rule": {"title": "Build", "statement": "Use make.", "type": "required"},
    "recommendation": {"title": "Reviews", "statement": "Prefer small changes."},
    "decision": {"title": "Cache TTL", "statement": "Use a 10 minute TTL."},
    "adr": {
        "title": "Storage",
        "statement": "Use SQLite.",
        "context": "Offline app",
        "decision_drivers": ["Portability"],
        "no_alternatives_because": "Required by client",
        "chosen_option": "SQLite",
        "rationale": "Embedded",
        "consequences": {"positive": ["Offline"], "negative": ["One writer"]},
    },
    "fact": {
        "title": "Runtime",
        "statement": "Uses Python 3.12.",
        "known_how": "user-stated",
    },
    "risk": {"title": "Quota", "statement": "Exports may exhaust disk space."},
    "procedure": {
        "title": "Build",
        "statement": "Build locally.",
        "steps": ["Run make."],
    },
    "question": {"title": "Owner", "statement": "Who approves exports?"},
    "profile": {
        "title": "Server dev",
        "statement": "Development host.",
        "entity_type": "server",
        "entity_name": "dev",
        "properties": {"cpu": {"cores": 48}},
    },
}


def form_text(kinds: list[str], language: str | None) -> str:
    """Share the common contract across all requested kinds."""
    lines = [
        "One primary record with kind. Extra records go in review.add. "
        "Classify each point. Distinguish proposals, approvals and activation.",
        f"* required. Text ≤{DEFAULT_TEXT_LIMIT} chars per value unless shown. "
        "Dates YYYY-MM-DD or timestamps with seconds and Z or UTC offset.",
    ]
    if language:
        lines.append(f"Write records in {language}.")
    lines.extend(_field_line(field) for field in HEAD + TAIL)
    for kind in dict.fromkeys(kinds):
        lines.append(f"\nkind: {kind} — {KIND_MEANINGS[kind]}")
        lines.extend(_field_line(field) for field in KIND_FIELDS[kind])
        if kind in KIND_RULES:
            lines.append(KIND_RULES[kind])
        example = {"kind": kind, **EXAMPLES[kind], "scopes": ["."]}
        lines.append("Example: " + json.dumps(example, ensure_ascii=False))
    return "\n".join(lines) + "\n"


def errors_text(errors: list[str]) -> str:
    """`N errors. Fix and call again.` and one line per error."""
    count = f"{len(errors)} errors"
    if len(errors) == 1:
        count = "1 error"
    return "\n".join([f"{count}. Fix and call again.", *errors]) + "\n"


def _field_line(field: Field) -> str:
    name = field.name + ("*" if field.required else "")
    shape = field.type
    if field.values:
        shape = "|".join(field.values)
    elif field.fields:
        shape = "{" + ", ".join(_field_line(f) for f in field.fields) + "}"
    elif field.type == "boundary":
        shape = "date/time"
    elif field.type in ("texts", "paths"):
        shape = "text" if field.type == "texts" else "path"
    if field.type in ("texts", "paths", "objects"):
        shape = f"[{shape}]"
    if field.max_items is not None:
        shape += f" {field.min_items}–{field.max_items}"
    elif field.min_items:
        shape += f" ≥{field.min_items}"
    if field.limit != DEFAULT_TEXT_LIMIT:
        shape += f" ≤{field.limit} chars"
    hint = HINTS.get(field.name)
    return f"{name} {shape}" + (f" — {hint}" if hint else "")
