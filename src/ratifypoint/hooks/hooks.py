"""The start hook of Claude Code and Codex: the start context for a session or a
subagent. Its errors stay silent for the agent: it keeps working without it."""

import json
from pathlib import Path
from typing import Any

from ..commands import Session
from ..storage import NotInRepositoryError

# Claude Code moves a longer hook text to a file, shows its first 2,000
# characters and does not ask the agent to read the rest; there is no setting.
CLAUDE_CODE_LIMIT = 10_000
LONG_NOTE = (
    "RatifyPoint context of {size:,} characters. If you see only its beginning "
    "and a file path, read the whole file now: all of it applies.\n\n"
)


def session_start(stdin: str, client: str, home: Path) -> str:
    """The start context; at a session start its user also sees one line: what
    the agent got, or why it got nothing. `stdin` is the hook's JSON."""
    try:
        payload = json.loads(stdin)
        event = payload["hook_event_name"]
        session = Session(Path(payload["cwd"]), home, client, lambda window: None)
        text = session.project_context([])
        if event != "SessionStart":
            return _output(event, text)
        return _output(event, text, _delivered(session))
    # Outside Git there is no project: RatifyPoint has nothing to say.
    except NotInRepositoryError:
        return ""
    except Exception as error:
        notice = {"systemMessage": f"RatifyPoint: no start context: {error}"}
        return json.dumps(notice, ensure_ascii=False)


def _delivered(session: Session) -> str:
    """The line the user sees at a session start."""
    if not session.project.set_up:
        return "RatifyPoint is not set up here; the agent knows it can set it up."
    records, _ = session.records()
    active = sum(record["state"] == "active" for record in records)
    return f"RatifyPoint: {active} project records; the agent got the start context."


def _output(event: str, text: str, notice: str = "") -> str:
    """Context for the agent; `notice` is shown to the user."""
    if len(text) > CLAUDE_CODE_LIMIT:
        text = LONG_NOTE.format(size=len(text)) + text
    output: dict[str, Any] = {
        "hookSpecificOutput": {"hookEventName": event, "additionalContext": text}
    }
    if notice:
        output["systemMessage"] = notice
    return json.dumps(output, ensure_ascii=False)
