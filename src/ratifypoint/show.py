"""`ratifypoint show`: the project's knowledge as the agent gets it, for a person.
Nothing is stored."""

from pathlib import Path

from .commands import CommandError, Session
from .delivery import folder_records, start_context
from .storage import NotInRepositoryError


def show(start: Path, home: Path, paths: list[str]) -> tuple[str, int]:
    """Without paths: the start context and every record for folders and files.
    With paths, from the current folder: what get_project_context gives for
    them. The exit code is 1 on an error."""
    try:
        session = Session(start, home, None, lambda window: None)
    except NotInRepositoryError:
        return "Not in a Git repository: RatifyPoint has no project here.\n", 1
    if paths:
        absolute = [str((start / path).resolve()) for path in paths]
        try:
            return session.project_context(absolute), 0
        except CommandError as error:
            return str(error), 1
    context = session.context()
    listing = folder_records(context)
    if not listing:
        return start_context(context), 0
    return f"{start_context(context)}\n{listing}", 0
