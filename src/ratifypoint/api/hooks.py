"""Translate native start events to a context request and the host response."""

import json
from pathlib import Path
from typing import TextIO

from .. import application
from ..request import CommandError
from ..request.parameters import GetContextParams
from ..request.pipeline import RequestPipeline

# Claude Code moves a longer hook text to a file, shows its first 2,000
# characters and does not ask the agent to read the rest; there is no setting.
CLAUDE_CODE_LIMIT = 10_000
LONG_NOTE = (
    "RatifyPoint context of {size:,} characters. If you see only its beginning "
    "and a file path, read the whole file now: all of it applies.\n\n"
)


def session_start(call: RequestPipeline, stdin: TextIO) -> str:
    """Deliver start context. Only the main session displays store counts."""
    call.log.operation = application.get_context.__name__
    try:
        payload: object = json.load(stdin)
    except (UnicodeError, json.JSONDecodeError) as error:
        raise CommandError(f"Invalid hook JSON: {error}") from error
    if not isinstance(payload, dict):
        raise CommandError("Expected a JSON object for a start hook.")
    event = payload.get("hook_event_name")
    if event not in ("SessionStart", "SubagentStart"):
        raise CommandError("Expected a SessionStart or SubagentStart event.")
    call.log.parameters(subagent=event == "SubagentStart")
    cwd = payload.get("cwd")
    if not isinstance(cwd, str):
        raise CommandError("Expected a working directory in hook field cwd.")
    delivery = call.run(application.get_context, GetContextParams(), cwd=Path(cwd))
    notice = _store_notice(delivery.counts) if event == "SessionStart" else ""
    return _output(event, delivery.text, notice)


def failure(error: Exception) -> str:
    """Notify the user while allowing the host to continue without context."""
    return json.dumps(
        {"systemMessage": f"RatifyPoint: no start context: {error}"}, ensure_ascii=False
    )


def _store_notice(counts: dict[str, int]) -> str:
    total = sum(counts.values())
    unit = "record" if total == 1 else "records"
    lines = [f"RatifyPoint start context · {total} {unit}"]
    width = len(str(max(counts.values(), default=0)))
    for index, (name, count) in enumerate(counts.items(), start=1):
        branch = "└─" if index == len(counts) else "├─"
        lines.append(f"{branch} {count:>{width}}  {name}")
    return "\n".join(lines)


def _output(event: str, text: str, notice: str = "") -> str:
    """Context for the agent; `notice` is shown to the user."""
    if len(text) > CLAUDE_CODE_LIMIT:
        text = LONG_NOTE.format(size=len(text)) + text
    output: dict[str, object] = {
        "hookSpecificOutput": {"hookEventName": event, "additionalContext": text}
    }
    if notice:
        output["systemMessage"] = notice
    return json.dumps(output, ensure_ascii=False)
