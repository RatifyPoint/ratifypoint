"""Compare current scoped records with versions in successful logged responses.
Client logs are the only delivery history; requests alone are not evidence.
"""

import json
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Literal

from ..delivery.context import START, applies_to_paths
from ..delivery.receipt import DeliveryReceipt, revision
from ..knowledge import Lifecycle
from ..logging import LogCollector
from ..model.form import Record
from ..request import CommandError
from ..request.context import RequestContext
from ..request.parameters import ReportParams
from ..storage import Project
from ..storage.project import DEFAULT
from ..storage.workspace import Workspace
from .records import read_workspace

CLAUDE_EDITS = {
    "Edit": "file_path",
    "Write": "file_path",
    "MultiEdit": "file_path",
    "NotebookEdit": "notebook_path",
}
CONTEXT_TOOLS = ("get_context", "get_project_context")
CLIENTS = ("Claude Code", "Codex")
CLAUDE_LINES = ('"tool_use"', '"tool_result"')
CODEX_LINES = ('"session_meta"', '"item_completed"')
NOTE = (
    "Counted: sessions that got the start context of RatifyPoint 1.1 or later; "
    "successful edits through the clients' file tools; successful "
    "get_context responses with delivery receipts. Compared with current "
    "active, unanswered, unexpired scoped records created before each edit. "
    "This is not a reconstruction of historical rules or proof of compliance. "
    "Shell writes and project-wide context are not assessed. Times are UTC."
)


@dataclass(frozen=True)
class Event:
    """A successful file edit or completed context response in a client log."""

    time: datetime
    paths: list[str]
    kind: Literal["edit", "context"]
    receipt: DeliveryReceipt | None = None


@dataclass(frozen=True)
class FirstEdit:
    """Coverage of current record versions before the first edit of a file."""

    client: str
    time: datetime
    path: str
    missing: list[str]
    unverified: list[str]


class ReportUnavailable(CommandError):
    """Evidence is incomplete. The terminal displays this as a report failure."""


def report(ctx: RequestContext[ReportParams], log: LogCollector) -> str:
    """Compare client delivery receipts with current scoped versions."""
    since = ctx.params.since
    records, problems = read_workspace(ctx.workspace, log)
    if problems:
        raise ReportUnavailable(
            "Report unavailable: project records are incomplete.\n"
            + "\n".join(problems)
            + "\n"
        )
    records = Lifecycle(records, date.today().isoformat()).delivered
    sessions: dict[str, int] = {client: 0 for client in CLIENTS}
    edits: list[FirstEdit] = []
    try:
        for client, events in _sessions(ctx.project.root, ctx.home, since.isoformat()):
            sessions[client] += 1
            edits += _first_edits(client, events, records, since, ctx.workspace)
    except ValueError as error:
        raise ReportUnavailable(f"Report unavailable: {error}.\n") from error
    log.bind(sessions=sum(sessions.values()), first_edits=len(edits))
    return _text(since.isoformat(), sessions, edits)


def _sessions(root: Path, home: Path, since: str) -> Iterator[tuple[str, list[Event]]]:
    """Sessions in this project that received start context, including subagents."""
    folder = home / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(root))
    claude = sorted(folder.glob("*.jsonl")) + sorted(folder.glob("*/subagents/*.jsonl"))
    for log in claude:
        if _written_before(log, since):
            continue
        messages, started = _read(log, CLAUDE_LINES)
        if started:
            try:
                yield "Claude Code", _claude_events(messages, root)
            except ValueError as error:
                raise ValueError(f"{log}: {error}") from error
    for log in sorted((home / ".codex" / "sessions").glob("*/*/*/rollout-*.jsonl")):
        if _written_before(log, since):
            continue
        messages, started = _read(log, CODEX_LINES)
        if started and _in_project(messages, root):
            try:
                yield "Codex", _codex_events(messages, root)
            except ValueError as error:
                raise ValueError(f"{log}: {error}") from error


def _claude_events(messages: list[dict[str, Any]], root: Path) -> list[Event]:
    """Interpret Claude's untyped log boundary and pair calls with their results."""
    events: list[Event] = []
    pending: dict[str, Event] = {}
    for message in messages:
        if message.get("type") not in ("assistant", "user"):
            continue
        time = _time(message["timestamp"])
        content = message.get("message", {}).get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use":
                name = block["name"]
                arguments = block["input"]
                if name in CLAUDE_EDITS:
                    paths = _project_paths(root, [arguments.get(CLAUDE_EDITS[name])])
                    pending[block["id"]] = Event(time, paths, "edit")
                elif name.endswith(CONTEXT_TOOLS) and arguments.get("paths"):
                    paths = _project_paths(
                        root, arguments["paths"], arguments.get("cwd")
                    )
                    pending[block["id"]] = Event(time, paths, "context")
                continue
            if block.get("type") != "tool_result":
                continue
            request = pending.pop(block.get("tool_use_id", ""), None)
            if request is None or block.get("is_error"):
                continue
            receipt = None
            if request.kind == "context":
                receipt = DeliveryReceipt.read(_content_text(block.get("content")))
            events.append(Event(time, request.paths, request.kind, receipt))
    return events


def _in_project(messages: list[dict[str, Any]], root: Path) -> bool:
    for message in messages:
        if message.get("type") == "session_meta":
            return Path(message["payload"]["cwd"]).is_relative_to(root)
    return False


def _codex_events(messages: list[dict[str, Any]], root: Path) -> list[Event]:
    """Interpret Codex's untyped log boundary; failed calls give no evidence."""
    events: list[Event] = []
    for message in messages:
        payload = message.get("payload")
        if not isinstance(payload, dict) or payload.get("type") != "item_completed":
            continue
        item = payload["item"]
        time = _time(message["timestamp"])
        if item["type"] == "FileChange":
            if item.get("status") == "failed":
                continue
            changed = _project_paths(root, list(item["changes"]))
            events.append(Event(time, changed, "edit"))
            continue
        if item["type"] != "McpToolCall" or item.get("tool") not in CONTEXT_TOOLS:
            continue
        if item.get("status") != "completed":
            continue
        response = item.get("result")
        if (
            not isinstance(response, dict)
            or response.get("isError")
            or response.get("is_error")
        ):
            continue
        requested = (item.get("arguments") or {}).get("paths")
        if requested:
            paths = _project_paths(root, requested, item["arguments"].get("cwd"))
            receipt = DeliveryReceipt.read(_content_text(response.get("content")))
            events.append(Event(time, paths, "context", receipt))
    return events


def _content_text(content: object) -> str:
    """Client logs retain MCP text either directly or as content blocks."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            block["text"]
            for block in content
            if isinstance(block, dict)
            and block.get("type") == "text"
            and isinstance(block.get("text"), str)
        )
    return ""


def _first_edits(
    client: str,
    events: list[Event],
    records: list[Record],
    since: date,
    workspace: Workspace,
) -> list[FirstEdit]:
    """Legacy responses and in-place version differences leave coverage unknown."""
    scope_keys = workspace.project.scope_keys
    versions = {record["id"]: revision(record) for record in records}
    given: dict[str, set[str]] = {}
    unverified_paths: set[str] = set()
    seen: set[str] = set()
    found = []
    for event in sorted(events, key=lambda event: event.time):
        if event.kind == "context":
            if event.receipt is None or not event.receipt.complete:
                unverified_paths.update(event.paths)
            if event.receipt is not None:
                for identity, digest in event.receipt.records.items():
                    given.setdefault(identity, set()).add(digest)
            continue
        for path in event.paths:
            if path in seen:
                continue
            seen.add(path)
            if event.time.date() < since:
                continue
            personal = workspace.personal_scope.includes(
                (workspace.project.root / path).resolve()
            )
            needed = [
                record
                for record in records
                if _time(record["created_at"]) <= event.time
                and (personal or record["id"].partition("~")[0] != DEFAULT)
                and applies_to_paths(record, [path], scope_keys)
            ]
            if not needed:
                continue
            missing: list[str] = []
            unverified: list[str] = []
            for record in needed:
                identity = record["id"]
                if versions[identity] in given.get(identity, set()):
                    continue
                if identity in given or any(
                    applies_to_paths(record, [requested], scope_keys)
                    for requested in unverified_paths
                ):
                    unverified.append(identity)
                else:
                    missing.append(identity)
            found.append(FirstEdit(client, event.time, path, missing, unverified))
    return found


def _text(since: str, sessions: dict[str, int], edits: list[FirstEdit]) -> str:
    lines = [f"RatifyPoint report since {since}, from this project's session logs."]
    for client in CLIENTS:
        mine = [edit for edit in edits if edit.client == client]
        had = sum(not edit.missing and not edit.unverified for edit in mine)
        unknown = sum(bool(edit.unverified) for edit in mine)
        lines.append(
            f"{client}: {sessions[client]} sessions; files with records for folders "
            f"and files changed: {len(mine)}; current versions received before "
            f"the change: {had}; unverified: {unknown}."
        )
    lines.append(NOTE)
    if not edits:
        lines.append(
            "No files with current records for folders and files were changed."
        )
        return "\n".join(lines) + "\n"
    had = sum(not edit.missing and not edit.unverified for edit in edits)
    share = round(100 * had / len(edits))
    lines.append(f"Verified coverage: {had} of {len(edits)} ({share}%).")
    missed = [edit for edit in edits if edit.missing or edit.unverified]
    if missed:
        lines.append("Edits without verified current context:")
    for edit in sorted(missed, key=lambda edit: edit.time):
        when = edit.time.strftime("%Y-%m-%d %H:%M")
        lines.append(
            f"- {when} {edit.client} {edit.path}: "
            f"not received: {', '.join(edit.missing) or 'none'}; "
            f"unverified: {', '.join(edit.unverified) or 'none'}"
        )
    return "\n".join(lines) + "\n"


def _project_paths(
    root: Path, paths: Sequence[object], cwd: object = None
) -> list[str]:
    """Normalize project paths; outside paths are irrelevant to this report."""
    found = []
    for path in paths:
        if not isinstance(path, str) or not path:
            continue
        if isinstance(cwd, str) and Path(cwd).is_absolute():
            path = str(Project.discover(Path(cwd)).root / path)
        normal = _normal_path(root, path)
        if normal:
            found.append(normal)
    return found


def _written_before(log: Path, since: str) -> bool:
    written = datetime.fromtimestamp(log.stat().st_mtime, UTC).date().isoformat()
    return written < since


def _time(timestamp: str) -> datetime:
    """Normalize client offsets to UTC without losing subsecond event order."""
    return datetime.fromisoformat(timestamp.replace("Z", "+00:00")).astimezone(UTC)


def _read(log: Path, kinds: tuple[str, ...]) -> tuple[list[dict[str, Any]], bool]:
    """Read relevant external log objects only for sessions with start context."""
    lines = []
    started = False
    with log.open(encoding="utf-8") as file:
        for line in file:
            if START in line:
                started = True
            if any(kind in line for kind in kinds):
                lines.append(line)
    if not started:
        return [], False
    messages = []
    for line in lines:
        try:
            message = json.loads(line)
        except json.JSONDecodeError as error:
            # Only an unfinished final append may be incomplete during a session.
            if not line.endswith("\n"):
                continue
            raise ValueError(f"{log}: invalid client log JSON: {error.msg}") from error
        if isinstance(message, dict):
            messages.append(message)
    return messages, True


def _normal_path(root: Path, path: str) -> str | None:
    """A path from the project root, a folder ending with "/", "" for the root;
    None when it is outside the project."""
    if PurePosixPath(path).is_absolute() or PureWindowsPath(path).is_absolute():
        absolute = Path(path)
        if not absolute.is_relative_to(root):
            return None
        path = absolute.relative_to(root).as_posix()
    parts = PurePosixPath(path).parts
    if ".." in parts:
        return None
    if not parts:
        return ""
    normal = "/".join(parts)
    if (root / normal).is_dir() or path.endswith("/"):
        normal += "/"
    return normal
