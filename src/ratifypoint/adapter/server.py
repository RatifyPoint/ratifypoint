"""The MCP server: tools, windows of elicitation and errors."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import anyio
import mcp_types as types
from mcp.server.context import ServerRequestContext
from mcp.server.lowlevel import Server
from mcp.server.runner import serve_loop
from mcp.server.stdio import stdio_server
from mcp.shared.exceptions import MCPError

from .. import __version__
from ..commands import (
    Answer,
    Cleaner,
    CommandError,
    Editor,
    Initializer,
    Saver,
    Session,
    Window,
)
from ..model.form import KINDS, STATES
from ..presentation import errors_text
from ..storage import NotInRepositoryError
from .texts import DESCRIPTIONS, INSTRUCTIONS

TEXTS = {"type": "array", "items": {"type": "string"}}
SCHEMAS: dict[str, dict[str, Any]] = {
    "get_project_context": {
        "properties": {
            "paths": {
                **TEXTS,
                "description": (
                    "Up to 10 project paths; prefer paths relative to the repository "
                    "root. End folder paths with /. Omit or pass [] for start "
                    "context. A folder request does not list its subtree."
                ),
            }
        }
    },
    "get_record": {
        "properties": {
            "ids": {
                **TEXTS,
                "description": (
                    "Required list of 1–20 record ids from context or search results."
                ),
            },
            "details": {
                "type": "boolean",
                "description": (
                    "Include author, timestamps, confirmation, client and lifecycle "
                    "metadata. Defaults to false; cannot be true with fields."
                ),
            },
            "history": {
                "type": "boolean",
                "description": (
                    "Include summaries of earlier and later versions. Defaults to "
                    "false; cannot be true with fields. Read a version by its id "
                    "for its full contents."
                ),
            },
            "fields": {
                **TEXTS,
                "description": (
                    "Non-empty list of RFC 6901 JSON Pointers, e.g. "
                    "/properties/memory/bytes. Array indexes start at 0; escape ~ "
                    "as ~0 and / as ~1 in keys. Missing paths are errors. Do not "
                    "combine with details/history. Omit for full records."
                ),
            },
        },
        "required": ["ids"],
    },
    "search_records": {
        "properties": {
            "query": {
                "type": "string",
                "description": (
                    "Topic words, a question, entity name or alias. Matches any "
                    "whole normalized query word, ignoring case; punctuation "
                    "separates words. Omit or leave empty to list newest records "
                    "within the selected filters."
                ),
            },
            "kinds": {
                "type": "array",
                "items": {"enum": list(KINDS)},
                "description": (
                    "Record kinds to include. Omit or pass [] to search all kinds."
                ),
            },
            "states": {
                "type": "array",
                "items": {"enum": list(STATES)},
                "description": (
                    "Lifecycle states to include. Omit or pass [] for active. "
                    "Active results may include future or expired knowledge with "
                    "warnings. Use replaced, outdated or closed when needed."
                ),
            },
        }
    },
    "get_record_form": {
        "properties": {
            "kinds": {
                "type": "array",
                "items": {"enum": list(KINDS)},
                "description": (
                    "Required non-empty list of record kinds whose forms are needed."
                ),
            }
        },
        "required": ["kinds"],
    },
    "save_record": {
        "properties": {
            "record": {
                "type": "object",
                "description": (
                    "One new record object containing kind and the fields returned "
                    "by get_record_form. Do not pass a list, record id, author, "
                    "timestamps or confirmation. Scope the knowledge to where it "
                    "applies. Never include secrets."
                ),
            }
        },
        "required": ["record"],
    },
    "edit_record": {
        "properties": {
            "edit": {
                "type": "object",
                "description": (
                    "One operation object containing action, its target and "
                    "action-specific fields. Put replacement fields directly "
                    "inside this object, without a changes wrapper.\n"
                    "Actions (action is required):\n"
                    "- replace: id and changed form fields; creates a new version. "
                    "To merge, use ids with at least two distinct record ids "
                    "instead of id.\n"
                    "- delete: id; marks the record outdated, retaining its file.\n"
                    "- restore: id; reactivates an outdated or replaced record.\n"
                    "- confirm: id; requests confirmation that the current record "
                    "is correct, not agent-supplied approval.\n"
                    "- close: id of a question and answer_id of an existing answer "
                    "record.\n"
                    "- link: id and other_id; adds a related-record link.\n"
                    "- not_conflict: id and other_id; removes a conflict mark "
                    "between the records.\n"
                    "- rename_area: area and new_area, without id; renames a topic "
                    "tag in every record.\n"
                    "For replace, clear lists form fields to remove; the resulting "
                    "record must remain valid. properties is the complete new "
                    "profile JSON object. Other replacement fields follow the "
                    "selected kind's get_record_form. "
                    'Example: {"id": "<record-id>", "action": "replace", '
                    '"statement": "Updated knowledge."}.'
                ),
            }
        },
        "required": ["edit"],
    },
    "init_project": {"properties": {}},
    "clean_memory": {"properties": {}},
}
READ_ONLY = types.ToolAnnotations(read_only_hint=True, open_world_hint=False)
# Promises of RatifyPoint: a repeated call changes nothing more.
CHANGES = types.ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)
ANNOTATIONS = {
    "get_project_context": READ_ONLY,
    "get_record": READ_ONLY,
    "search_records": READ_ONLY,
    "get_record_form": READ_ONLY,
    "save_record": CHANGES,
    "edit_record": CHANGES,
    "init_project": CHANGES,
    "clean_memory": READ_ONLY,
}
LABELS = {
    "approve": "Yes",
    "cancel": "Skip",
    "change": "Change",
    "other": "Other (type it in the text field)",
    "replace": "Replace",
    "keep_existing": "Keep existing",
    "keep": "Keep",
    "delete": "Delete",
    "local": "Local: only on this computer",
    "shared": "Shared: in Git with the project",
    "english": "English",
}
NOT_IN_GIT = (
    "RatifyPoint needs a Git repository: the server started in {start}, which is "
    "not inside one. Fix: configure the RatifyPoint MCP server at the project level "
    "so it starts in the project folder, or run git init there."
)

Context = ServerRequestContext[Any]


class Adapter:
    """The commands of one server process and the request whose windows they
    show. Calls run one at a time to keep each confirmation with its operation."""

    def __init__(self, start: Path, home: Path) -> None:
        self.start = start
        self.home = home
        self.lock = anyio.Lock()
        self.request: Context | None = None
        self.commands: dict[
            str, Callable[[dict[str, Any]], str | dict[str, object]]
        ] = {}

    async def list_tools(
        self, ctx: Context, params: types.PaginatedRequestParams | None
    ) -> types.ListToolsResult:
        tools = []
        for name, description in DESCRIPTIONS.items():
            meta = None
            # Loaded at once in Claude Code, without a tool search.
            if name == "get_project_context":
                meta = {"anthropic/alwaysLoad": True}
            schema = {"type": "object", **SCHEMAS[name]}
            tools.append(
                types.Tool(
                    name=name,
                    description=description,
                    input_schema=schema,
                    annotations=ANNOTATIONS[name],
                    _meta=meta,
                )
            )
        return types.ListToolsResult(tools=tools)

    async def call_tool(
        self, ctx: Context, params: types.CallToolRequestParams
    ) -> types.CallToolResult:
        async with self.lock:
            self.request = ctx
            try:
                text = await anyio.to_thread.run_sync(self._call, params)
            except CommandError as error:
                return _result(str(error), True)
            except Exception as error:
                internal = (
                    f"Internal error: {type(error).__name__}: {error}. "
                    "This is a RatifyPoint bug; tell the user.\n"
                )
                return _result(internal, True)
            return _result(text, False)

    def _call(self, params: types.CallToolRequestParams) -> str | dict[str, object]:
        # The low-level server of the SDK does not check tool names.
        if params.name not in DESCRIPTIONS:
            raise CommandError(f"Unknown tool: {params.name}.\n")
        arguments = params.arguments or {}
        # Nor arguments: one the tool does not have would be ignored silently.
        allowed = list(SCHEMAS[params.name]["properties"])
        known = ", ".join(allowed) or "no arguments"
        errors = []
        for name in arguments:
            if name not in allowed:
                errors.append(f"{name}: unknown argument. Fix: use {known}.")
        if errors:
            raise CommandError(errors_text(errors))
        if not self.commands:
            self._start()
        return self.commands[params.name](arguments)

    def _start(self) -> None:
        """The session and the commands, on the first call made inside Git."""
        client = None
        assert self.request is not None
        client_params = self.request.session.client_params
        if client_params is not None:
            client = client_params.client_info.name
        try:
            session = Session(self.start, self.home, client, self.ask)
        except NotInRepositoryError as error:
            raise CommandError(NOT_IN_GIT.format(start=self.start) + "\n") from error
        saver = Saver(session)
        editor = Editor(session)
        initializer = Initializer(session)
        cleaner = Cleaner(session)
        self.commands = {
            "get_project_context": lambda a: session.project_context(
                a.get("paths") or []
            ),
            "get_record": lambda a: session.record(
                a.get("ids") or [],
                bool(a.get("details")),
                bool(a.get("history")),
                a.get("fields"),
            ),
            "search_records": lambda a: session.search(
                a.get("query") or "", a.get("kinds") or [], a.get("states") or []
            ),
            "get_record_form": lambda a: session.form(a.get("kinds") or []),
            "save_record": lambda a: saver.save(a.get("record")),
            "edit_record": lambda a: editor.edit(a.get("edit")),
            "init_project": lambda a: initializer.init(),
            "clean_memory": lambda a: cleaner.clean(),
        }

    def ask(self, window: Window) -> Answer | None:
        """A window of elicitation, from the command's thread."""
        assert self.request is not None
        capabilities = self.request.session.client_capabilities
        if capabilities is None or capabilities.elicitation is None:
            return None
        return anyio.from_thread.run(_elicit, self.request, window)


async def _elicit(request: Context, window: Window) -> Answer | None:
    """Windows only the old way, by a request in the middle of a call: a client
    of the 2026-07-28 revision has no channel for it and fails like a broken
    window. A window without options asks only for its text field."""
    try:
        result = await request.session.elicit_form(
            window.text, _schema(window), request.request_id
        )
    except MCPError as error:
        raise CommandError(
            f"Not applied: {window.text.splitlines()[0].rstrip('.')}. "
            "The MCP confirmation request failed; no approval was received. "
            "Check the client elicitation settings before trying again.\n"
        ) from error
    # Clients can decline automatically without showing the question to anyone.
    if result.action == "decline":
        return Answer("decline")
    if result.action == "cancel":
        return Answer("close")
    content = result.content
    if content is None:
        return Answer("invalid", "the client accepted the form without content")
    option = content.get("answer") if window.options else "other"
    allowed = window.options or ("other",)
    if not isinstance(option, str) or option not in allowed:
        return Answer(
            "invalid",
            f"the client returned answer {option!r}; expected {', '.join(allowed)}",
        )
    text = content.get("text", "")
    if not isinstance(text, str) or (not window.options and "text" not in content):
        return Answer("invalid", "the client did not return the required text string")
    return Answer(option, text)


def _schema(window: Window) -> dict[str, Any]:
    """The choice of options with the details under it, and the text field."""
    if not window.options:
        text = {"type": "string", "title": window.field, "description": window.question}
        return {"type": "object", "properties": {"text": text}, "required": ["text"]}
    answer: dict[str, Any] = {
        "type": "string",
        "title": window.question,
        "oneOf": [
            {"const": option, "title": LABELS[option]} for option in window.options
        ],
    }
    if window.details:
        answer["description"] = window.details
    properties: dict[str, Any] = {"answer": answer}
    if window.field is not None:
        properties["text"] = {"type": "string", "title": window.field}
    return {"type": "object", "properties": properties, "required": ["answer"]}


def create_server(start: Path, home: Path) -> Server[Any]:
    adapter = Adapter(start, home)
    return Server(
        "ratifypoint",
        version=__version__,
        instructions=INSTRUCTIONS,
        on_list_tools=adapter.list_tools,
        on_call_tool=adapter.call_tool,
    )


async def serve(start: Path, home: Path) -> None:
    """The server on stdio until the client closes it. Only the handshake era
    of MCP: its windows are requests in the middle of a call; a
    client that probes the 2026-07-28 era falls back to `initialize`."""
    mcp_server = create_server(start, home)
    options = mcp_server.create_initialization_options()
    async with stdio_server() as (read, write):
        await serve_loop(
            mcp_server, read, write, lifespan_state={}, init_options=options
        )


def _result(body: str | dict[str, object], error: bool) -> types.CallToolResult:
    if isinstance(body, str):
        return types.CallToolResult(
            content=[types.TextContent(text=body)], is_error=error
        )
    return types.CallToolResult(
        content=[types.TextContent(text=json.dumps(body, ensure_ascii=False))],
        structured_content=body,
        is_error=error,
    )
