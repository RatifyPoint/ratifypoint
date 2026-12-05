"""`ratifypoint status`: the project, the integrations and problems in the data,
for a person. Nothing is stored."""

from collections.abc import Sequence
from pathlib import Path

from . import __version__
from .commands import Session
from .delivery import start_context
from .hooks.hooks import CLAUDE_CODE_LIMIT
from .integrations import CLIENTS, files_version, up_to_date
from .model.form import Record
from .model.scope import PROJECT
from .storage import NotInRepositoryError, Project


def status(start: Path, home: Path) -> tuple[str, int]:
    """The report and the exit code: 1 when the data has problems."""
    try:
        session = Session(start, home, None, lambda window: None)
    except NotInRepositoryError:
        lines = ["Project: not in a Git repository.", *_integrations(home)]
        return "\n".join(lines) + "\n", 0
    context = session.context()
    lines = [_project(session.project, context.records), *_integrations(home)]
    size = len(start_context(context))
    line = f"Start context: {size:,} characters."
    if size > CLAUDE_CODE_LIMIT:
        line += " Claude Code gives a text this long to the agent as a file."
    lines.append(line)
    code = 0
    if context.problems:
        lines += ["Problems:", *(f"- {problem}" for problem in context.problems)]
        code = 1
    return "\n".join(lines) + "\n", code


def _project(project: Project, records: Sequence[Record]) -> str:
    active = [record for record in records if record["state"] == "active"]
    everywhere = [record for record in active if PROJECT in record["scopes"]]
    counts = (
        f"{len(active)} records: {len(everywhere)} for the whole project, "
        f"{len(active) - len(everywhere)} for folders and files."
    )
    if not project.set_up:
        return f"Project: not set up. {counts}"
    return f"Project: set up, {project.mode} mode. {counts}"


def _integrations(home: Path) -> list[str]:
    lines = []
    for client, known in CLIENTS.items():
        current = up_to_date(client, home)
        if current is None:
            lines.append(
                f"{known.title}: not installed. Run: ratifypoint install {client}"
            )
            continue
        if not current:
            # Both versions: a different ratifypoint earlier in PATH (a development
            # venv) reads "out of date" while the installed one is current.
            lines.append(
                f"{known.title}: installed, plugin files out of date: they are from "
                f"RatifyPoint {files_version(client, home)}, this ratifypoint is "
                f"{__version__}. Run: ratifypoint install {client}"
            )
            continue
        lines.append(f"{known.title}: installed, plugin files up to date.")
    return lines
