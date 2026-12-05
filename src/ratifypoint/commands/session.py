"""A server session: the project, its records and the read-only commands."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path, PurePosixPath, PureWindowsPath

from filelock import FileLock

from ..delivery import Context, path_context, record_marks, start_context
from ..knowledge import Lifecycle, broken_links
from ..model.form import KINDS, STATES, Record
from ..model.json import at_pointer
from ..presentation import errors_text, form_text, record_text, search_text
from ..storage import Project, open_project, read_language, read_records
from ..storage.files import RecoveryError, recover_records
from ..storage.project import Checkout


class CommandError(Exception):
    """The agent's input is wrong; the text says what to fix."""


@dataclass(frozen=True)
class Window:
    """A short form header and complete details shown with its question.
    `field` names a free-text input; no options means a text-only form."""

    text: str
    options: tuple[str, ...]
    question: str
    details: str = ""
    field: str | None = None


@dataclass(frozen=True)
class Answer:
    """An MCP form reply; protocol rejection never grants write permission."""

    option: str
    text: str = ""
    checkout: Checkout | None = None


# Shows a window and returns the answer; None when no window can be shown.
Ask = Callable[[Window], Answer | None]


class Session:
    """One per server process: the project of the folder it started in."""

    def __init__(self, start: Path, home: Path, client: str | None, ask: Ask) -> None:
        self.project: Project = open_project(start, home)
        self.lock = FileLock(self.project.lock_file)
        self.client = client
        self._ask = ask

    def ask(self, window: Window) -> Answer:
        """Require a valid direct client answer before any mutation."""
        checkout = self.project.checkout()
        answer = self._ask(window)
        if answer is None:
            reason = "the MCP client cannot show confirmation forms"
        elif answer.option == "decline":
            reason = (
                "the MCP client declined the request; it may not have shown a window"
            )
        elif answer.option == "close":
            reason = "the MCP client cancelled the confirmation request"
        elif answer.option == "invalid":
            reason = f"invalid confirmation response: {answer.text}"
        elif answer.option not in (window.options or ("other",)):
            reason = f"unexpected confirmation choice {answer.option!r}"
        else:
            return replace(answer, checkout=checkout)
        raise CommandError(
            f"Not applied: {window.text.splitlines()[0].rstrip('.')}. {reason}. "
            "Direct user confirmation is required. Enable MCP elicitation in your "
            "client; Codex must allow mcp_elicitations rather than use "
            "approval_policy=never. "
            "Do not retry unless the user asks.\n"
        )

    def file(self, path: str) -> Path:
        return self.project.root / path

    @contextmanager
    def storage(self) -> Iterator[None]:
        """Hold one process lock and finish any interrupted approved record write."""
        with self.lock:
            try:
                recover_records(self.project)
            except RecoveryError as error:
                raise CommandError(str(error)) from error
            yield

    @contextmanager
    def writing(self, answer: Answer) -> Iterator[None]:
        """Serialize validation and writes after approval, never the user dialog."""
        with self.storage():
            if answer.checkout != self.project.checkout():
                raise CommandError(
                    "Not applied: the Git branch or commit changed while awaiting "
                    "confirmation. Read the current context and propose again.\n"
                )
            yield

    def records(self) -> tuple[list[Record], list[str]]:
        """The project's records, and lines about damaged files and broken
        links."""
        with self.storage():
            records, problems = read_records(self.project, self.project.records)
            return records, problems + broken_links(records, records)

    def context(self) -> Context:
        records, problems = self.records()
        _, damaged = read_language(self.project)
        return Context(
            records=records,
            today=date.today().isoformat(),
            problems=problems + damaged,
            set_up=self.project.set_up,
        )

    def project_context(self, paths: list[str]) -> str:
        errors = []
        if len(paths) > 10:
            errors.append(
                f"paths: {len(paths)} items, limit 10. Fix: keep 10 or fewer."
            )
        normal = []
        for number, path in enumerate(paths, start=1):
            folder_or_file = self.normal_path(path)
            if folder_or_file is None:
                errors.append(
                    f'paths[{number}]: path "{path}" is outside the project. '
                    "Fix: use a path from the project root."
                )
                continue
            # The project root is the start context.
            if folder_or_file:
                normal.append(folder_or_file)
        if errors:
            raise CommandError(errors_text(errors))
        if not normal:
            return start_context(self.context())
        return path_context(self.context(), normal)

    def normal_path(self, path: str) -> str | None:
        """A path from the project root, a folder ending with "/", "" for the root;
        None when it is outside the project."""
        if PurePosixPath(path).is_absolute() or PureWindowsPath(path).is_absolute():
            absolute = Path(path)
            if not absolute.is_relative_to(self.project.root):
                return None
            path = absolute.relative_to(self.project.root).as_posix()
        parts = PurePosixPath(path).parts
        if ".." in parts:
            return None
        if not parts:
            return ""
        normal = "/".join(parts)
        if (self.project.root / normal).is_dir() or path.endswith("/"):
            normal += "/"
        return normal

    def record(
        self, ids: list[str], details: bool, history: bool, fields: object = None
    ) -> str | dict[str, object]:
        records, problems = self.records()
        by_id = {record["id"]: record for record in records}
        errors = []
        for number, record_id in enumerate(ids, start=1):
            if record_id not in by_id:
                errors.append(
                    f'ids[{number}]: record "{record_id}" does not exist. Fix: use '
                    "an id from get_project_context or search_records."
                )
        if not ids:
            errors.append("ids: at least 1 needed. Fix: add ids.")
        if len(ids) > 20:
            errors.append(f"ids: {len(ids)} items, limit 20. Fix: keep 20 or fewer.")
        if fields is not None and (
            not isinstance(fields, list)
            or not fields
            or not all(isinstance(pointer, str) for pointer in fields)
        ):
            errors.append("fields: expected a non-empty list of JSON Pointer strings.")
        if fields is not None and (details or history):
            errors.append("fields: select fields or request details/history, not both.")
        if errors:
            raise CommandError(errors_text(errors))
        lifecycle = Lifecycle(records, date.today().isoformat())
        if isinstance(fields, list):
            selected = []
            for record_id in ids:
                values = {}
                for pointer in fields:
                    try:
                        values[pointer] = at_pointer(by_id[record_id], pointer)
                    except ValueError as error:
                        errors.append(f"{record_id}: {error}")
                selected.append(
                    {
                        "id": record_id,
                        "fields": values,
                        "warnings": record_marks(by_id[record_id], lifecycle),
                    }
                )
            if errors:
                raise CommandError(errors_text(errors))
            return {"records": selected, "problems": problems}
        texts = []
        for record_id in ids:
            record = by_id[record_id]
            texts.append(record_text(record, lifecycle, details, history))
        return "\n".join(texts) + _told(problems)

    def search(self, query: str, kinds: list[str], states: list[str]) -> str:
        errors = _unknown("kinds", kinds, KINDS) + _unknown("states", states, STATES)
        if errors:
            raise CommandError(errors_text(errors))
        records, problems = self.records()
        lifecycle = Lifecycle(records, date.today().isoformat())
        found = search_text(lifecycle, query, kinds, states)
        return found + _told(problems)

    def form(self, kinds: list[str]) -> str:
        errors = _unknown("kinds", kinds, KINDS)
        if not kinds:
            errors.append("kinds: at least 1 needed. Fix: add kinds.")
        if errors:
            raise CommandError(errors_text(errors))
        return form_text(kinds, read_language(self.project)[0])


def _told(problems: list[str]) -> str:
    """Problems in the data, in the answer where they were met."""
    return "".join(f"Tell the user: {problem}\n" for problem in problems)


def _unknown(name: str, values: list[str], allowed: tuple[str, ...]) -> list[str]:
    errors = []
    for number, value in enumerate(values, start=1):
        if value not in allowed:
            errors.append(
                f'{name}[{number}]: "{value}" is not allowed. '
                f"Fix: use {', '.join(allowed)}."
            )
    return errors
