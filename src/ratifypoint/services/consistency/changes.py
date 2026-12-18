"""Small, exact edits addressed to one immutable source version."""

from collections import defaultdict
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, TypeAdapter

from ...model.form import FORM, Record


class Review(BaseModel):
    """Disposition of candidates for one store and one approval."""

    model_config = ConfigDict(extra="forbid", strict=True)

    keep: list[str] = []
    replace: list[str] = []
    edit: dict[str, dict[str, JsonValue]] = {}
    hold: dict[str, Annotated[str, Field(min_length=1)]] = {}
    add: list[dict[str, JsonValue]] = []
    entities: list[Annotated[str, Field(min_length=1)]] = []


class TextEdit(BaseModel):
    """The source fragment must occur exactly once, including whitespace."""

    model_config = ConfigDict(extra="forbid", strict=True)

    field: str
    old: str = Field(min_length=1)
    new: str


class StepEdit(BaseModel):
    """Step numbers refer to the source procedure, before any edits."""

    model_config = ConfigDict(extra="forbid", strict=True)

    step: int = Field(ge=1)
    op: Literal["before", "after", "replace", "remove"]
    text: str | None = Field(default=None, min_length=1)


_EDITS: TypeAdapter[list[TextEdit | StepEdit]] = TypeAdapter(
    Annotated[list[TextEdit | StepEdit], Field(min_length=1)]
)


def patched_fields(base: Record, patches: object) -> dict[str, object]:
    """Apply disjoint operations against the original, never intermediate text."""
    updates: dict[str, object] = {}
    changes: dict[str, list[tuple[int, int, str]]] = defaultdict(list)
    steps: dict[int, StepEdit] = {}
    fields = {f.name for f in FORM[base["kind"]] if f.type in ("line", "text")}
    for edit in _EDITS.validate_python(patches, strict=True):
        if isinstance(edit, StepEdit):
            if not base.get("steps") or edit.step > len(base["steps"]):
                raise ValueError(
                    f"step {edit.step} is missing. Read the current steps."
                )
            if (edit.op == "remove") != (edit.text is None):
                raise ValueError(f"step {edit.step}: supply text except for remove.")
            if edit.step in steps:
                raise ValueError(f"step {edit.step}: supply one operation per step.")
            steps[edit.step] = edit
            continue
        source = base.get(edit.field)
        if edit.field not in fields or not isinstance(source, str):
            raise ValueError(f"{edit.field}: expected an existing text field.")
        index = source.find(edit.old)
        if index == -1 or source.find(edit.old, index + 1) != -1:
            raise ValueError(
                f"{edit.field}: old must match exactly once. Read the current field."
            )
        changes[edit.field].append((index, index + len(edit.old), edit.new))

    for field, spans in changes.items():
        text = base[field]
        limit = len(text)
        for start, end, replacement in sorted(spans, reverse=True):
            if end > limit:
                raise ValueError(f"{field}: overlapping edits.")
            text = text[:start] + replacement + text[end:]
            limit = start
        updates[field] = text

    if steps:
        sequence = list(base["steps"])
        for number in sorted(steps, reverse=True):
            operation = steps[number]
            start = number if operation.op == "after" else number - 1
            end = number - 1 if operation.op == "before" else number
            sequence[start:end] = [operation.text] if operation.text is not None else []
        updates["steps"] = sequence
    return updates
