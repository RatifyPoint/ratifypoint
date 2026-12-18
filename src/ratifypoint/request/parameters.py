"""Validated operation inputs. Protocol envelopes never reach these contracts."""

from dataclasses import dataclass
from pathlib import Path

from ..model.form import KINDS, STATES
from ..model.json import JSONValue
from ..model.time import instant
from ..presentation import errors_text
from . import CommandError

SEARCH_KINDS = (*KINDS, "archive")
MAX_PATHS = 10
MAX_RECORDS = 20


@dataclass(frozen=True)
class GetContextParams:
    """Empty paths request the starting context."""

    paths: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if len(self.paths) > MAX_PATHS:
            raise CommandError(
                f"paths: expected at most {MAX_PATHS} file or folder paths."
            )
        for path in self.paths:
            if "\x00" in path or ".." in Path(path).parts:
                raise CommandError(
                    f"Invalid file path {path!r}: use a path within a project."
                )


@dataclass(frozen=True, kw_only=True)
class StoreSelection:
    """An explicit selection restricts the read or change to one connected store."""

    store: str | None = None


@dataclass(frozen=True)
class GetRecordParams(StoreSelection):
    ids: tuple[str, ...]
    details: bool = False
    history: bool = False
    fields: tuple[str, ...] | None = None
    as_of: str | None = None
    known_at: str | None = None

    def __post_init__(self) -> None:
        if self.known_at is not None and self.as_of is None:
            raise CommandError("known_at requires as_of.")
        for name, stamp in (("as_of", self.as_of), ("known_at", self.known_at)):
            if stamp is not None:
                try:
                    object.__setattr__(self, name, instant(stamp))
                except ValueError as exc:
                    raise CommandError(f"{name}: {exc}") from exc
        if not self.ids:
            raise CommandError("ids: at least 1 needed. Fix: add ids.")
        if len(self.ids) > MAX_RECORDS:
            raise CommandError(
                f"ids: {len(self.ids)} items, limit {MAX_RECORDS}. "
                f"Fix: keep {MAX_RECORDS} or fewer."
            )
        if self.fields is not None:
            if not self.fields:
                raise CommandError(
                    "fields: expected a non-empty list of JSON Pointer strings."
                )
            if self.details or self.history:
                raise CommandError(
                    "fields: select fields or request details/history, not both."
                )


def _unknown(
    name: str, entries: tuple[str, ...], allowed: tuple[str, ...]
) -> list[str]:
    return [
        f'{name}[{number}]: "{entry}" is not allowed. Fix: use {", ".join(allowed)}.'
        for number, entry in enumerate(entries, start=1)
        if entry not in allowed
    ]


@dataclass(frozen=True)
class SearchRecordsParams(StoreSelection):
    query: str
    kinds: tuple[str, ...]
    states: tuple[str, ...]
    archive_offset: int = 0

    @property
    def includes_records(self) -> bool:
        return not self.kinds or any(kind != "archive" for kind in self.kinds)

    @property
    def includes_archive(self) -> bool:
        return not self.kinds or "archive" in self.kinds

    def __post_init__(self) -> None:
        if self.archive_offset < 0:
            raise CommandError("archive_offset must be non-negative")
        errors = _unknown("kinds", self.kinds, SEARCH_KINDS) + _unknown(
            "states", self.states, STATES
        )
        if errors:
            raise CommandError(errors_text(errors))


@dataclass(frozen=True)
class GetRecordFormParams(StoreSelection):
    kinds: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.kinds:
            raise CommandError("kinds: at least 1 needed. Fix: add kinds.")
        errors = _unknown("kinds", self.kinds, KINDS)
        if errors:
            raise CommandError(errors_text(errors))


@dataclass(frozen=True)
class SaveRecordParams(StoreSelection):
    """An owned JSON proposal. Scope and link checks require its destination."""

    record: dict[str, JSONValue]


@dataclass(frozen=True)
class EditRecordParams(StoreSelection):
    """The edit plan is validated against the current versions of its targets."""

    edit: dict[str, JSONValue]


@dataclass(frozen=True)
class StoreOptions:
    """None preserves existing selectors. An empty tuple clears them."""

    language: str | None
    applies_to: tuple[str, ...] | None

    def fields(self) -> dict[str, JSONValue]:
        settings: dict[str, JSONValue] = {}
        if self.language is not None:
            settings["language"] = self.language
        if self.applies_to is not None:
            settings["applies_to"] = list(self.applies_to)
        return settings


@dataclass(frozen=True)
class CreateStoreParams:
    name: str | None
    path: Path | None
    project: str | None
    options: StoreOptions


@dataclass(frozen=True)
class UpdateStoreParams:
    name: str
    options: StoreOptions


@dataclass(frozen=True)
class ConnectStoreParams:
    path: Path


@dataclass(frozen=True)
class DisconnectStoreParams:
    name: str


@dataclass(frozen=True)
class ExtractionParams(StoreSelection):
    request: dict[str, JSONValue]


@dataclass(frozen=True)
class ArchiveParams(StoreSelection):
    alias: str
    path: Path | None


@dataclass(frozen=True)
class IntegrationParams:
    client: str
