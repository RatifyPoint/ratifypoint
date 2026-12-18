"""Shared CLI and MCP request vocabulary for an explicit extraction run."""

from typing import Annotated, Literal

from pydantic import Field, TypeAdapter

from .contracts import Contract, Selection, Text


class Start(Selection):
    action: Literal["start"]


class Inspect(Contract):
    action: Literal["status", "resume", "next", "review", "cancel", "clear"]
    run: Text
    offset: int = Field(default=0, ge=0)


class Submit(Contract):
    action: Literal["submit"]
    run: Text
    batch: Text
    rows: list[dict[str, object]] = Field(min_length=1)


class SelectDraft(Contract):
    action: Literal["apply", "revise"]
    run: Text
    proposal: Text


class Extend(Contract):
    """Show more of the same revision after an unfinished discovery quote."""

    action: Literal["extend"]
    run: Text
    batch: Text
    fragment: Text


class Reconsider(Contract):
    """Reopen project choices for an item blocked before review."""

    action: Literal["reconsider"]
    run: Text
    batch: Text
    claim: Text


Command = Start | Inspect | Submit | SelectDraft | Reconsider | Extend
REQUEST: TypeAdapter[Command] = TypeAdapter(
    Annotated[Command, Field(discriminator="action")]
)
