"""The MCP server: tools, windows of elicitation and errors."""

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import anyio
import mcp_types as types
from mcp.server.context import ServerRequestContext
from mcp.server.lowlevel import Server
from mcp.server.runner import serve_loop
from mcp.server.stdio import stdio_server
from mcp.shared.exceptions import MCPError

from ... import __version__, application
from ...model.form import KINDS, STATES
from ...model.json import JSONValue, json_value
from ...presentation import errors_text
from ...request import CommandError, ConfirmationError
from ...request.context import Answer, Window
from ...request.parameters import (
    MAX_PATHS,
    MAX_RECORDS,
    SEARCH_KINDS,
    EditRecordParams,
    ExtractionParams,
    GetContextParams,
    GetRecordFormParams,
    GetRecordParams,
    SaveRecordParams,
    SearchRecordsParams,
)
from ...request.pipeline import EXPECTED_ERRORS, RequestPipeline
from .texts import DESCRIPTIONS, INSTRUCTIONS

TEXTS = {"type": "array", "items": {"type": "string"}}
SCHEMAS: dict[str, dict[str, Any]] = {
    "extract_archive": {
        "properties": {
            "request": {
                "type": "object",
                "description": (
                    "One action. Start with action=start and paths relative to "
                    "source. Continue with run, batch and rows. No approval argument."
                ),
            }
        },
        "required": ["request"],
    },
    "get_context": {
        "properties": {
            "paths": {
                **TEXTS,
                "description": (
                    f"Up to {MAX_PATHS} project paths; prefer paths relative to "
                    "the project "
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
                    f"Required list of 1–{MAX_RECORDS} record or archive ids "
                    "from context or search results."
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
            "as_of": {
                "type": "string",
                "description": "Effective version at YYYY-MM-DDTHH:MM:SSZ or offset.",
            },
            "known_at": {
                "type": "string",
                "description": "Registration cutoff with as_of. Defaults to now.",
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
                    "Topic, question, entity or alias. Omit or leave empty "
                    "to list the newest entries within the selected filters."
                ),
            },
            "kinds": {
                "type": "array",
                "items": {"enum": list(SEARCH_KINDS)},
                "description": (
                    "Use archive for sources only. Omit or pass [] for both."
                ),
            },
            "archive_offset": {
                "type": "integer",
                "minimum": 0,
                "description": "Number of ranked archive excerpts to skip.",
            },
            "states": {
                "type": "array",
                "items": {"enum": list(STATES)},
                "description": (
                    "Record states only. Omit or pass [] for active. "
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
                    "One primary record with kind and form fields. Put extra "
                    "records in record.review.add. Never supply service metadata, "
                    "approval or secrets."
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
                    "For exact edits use patches: "
                    '[{"field":"statement","old":"unique fragment","new":"new text"}] '
                    'or [{"step":2,"op":"before","text":"new step"}] '
                    "(original 1-based steps, before/after/replace/remove). "
                    "If asked to review candidates, include review inside edit. "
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
}
for tool in (
    "extract_archive",
    "save_record",
    "edit_record",
    "get_record_form",
    "search_records",
    "get_record",
):
    SCHEMAS[tool]["properties"]["store"] = {
        "type": "string",
        "description": "Store name",
    }
for schema in SCHEMAS.values():
    schema["properties"]["cwd"] = {
        "type": "string",
        "description": "Absolute client working directory for this request.",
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
    "extract_archive": types.ToolAnnotations(
        read_only_hint=False,
        destructive_hint=True,
        open_world_hint=False,
        idempotent_hint=False,
    ),
    "get_context": READ_ONLY,
    "get_record": READ_ONLY,
    "search_records": READ_ONLY,
    "get_record_form": READ_ONLY,
    "save_record": CHANGES,
    "edit_record": CHANGES,
}
Context = ServerRequestContext[Any]


class Arguments:
    """Narrow the untyped tool arguments supplied by the low-level MCP server."""

    def __init__(self, tool: str, raw: Mapping[str, object]) -> None:
        allowed = SCHEMAS[tool]["properties"]
        errors = [
            f"{key}: unknown argument. Fix: use {', '.join(allowed)}."
            for key in raw
            if key not in allowed
        ]
        if errors:
            raise CommandError(errors_text(errors))
        self.raw = raw

    def text(self, key: str, default: str = "") -> str:
        value = self.raw.get(key, default)
        if not isinstance(value, str):
            raise CommandError(f"{key}: expected a string.")
        return value

    def strings(self, key: str) -> tuple[str, ...]:
        entries = self.raw.get(key, [])
        if not isinstance(entries, list) or not all(
            isinstance(entry, str) for entry in entries
        ):
            raise CommandError(f"{key}: expected an array of strings.")
        return tuple(entries)

    def flag(self, key: str) -> bool:
        value = self.raw.get(key, False)
        if not isinstance(value, bool):
            raise CommandError(f"{key}: expected a boolean.")
        return value

    def proposal(self, key: str) -> dict[str, JSONValue]:
        try:
            proposal = json_value(self.raw.get(key), key)
        except ValueError as error:
            raise CommandError(str(error)) from error
        if not isinstance(proposal, dict):
            raise CommandError(f"{key}: expected one JSON object.")
        return proposal


class Adapter:
    """Serialize tool calls while binding each confirmation to its own MCP request."""

    def __init__(
        self, start: Path, home: Path, archives: application.ArchiveSession
    ) -> None:
        self.archives = archives
        self.start = start
        self.home = home
        self.lock = anyio.Lock()

    async def list_tools(
        self, ctx: Context, params: types.PaginatedRequestParams | None
    ) -> types.ListToolsResult:
        tools = []
        for name, description in DESCRIPTIONS.items():
            meta = None
            # Loaded at once in Claude Code, without a tool search.
            if name == "get_context":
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
        client_params = ctx.session.client_params
        client = client_params.client_info.name if client_params else None
        try:
            with RequestPipeline("mcp", client, self.archives.observe) as call:
                async with self.lock:
                    body = await anyio.to_thread.run_sync(self._call, call, ctx, params)
                return _result(body, False)
        except EXPECTED_ERRORS as error:
            return _result(str(error), True)
        except Exception as error:
            internal = (
                f"Internal error: {type(error).__name__}: {error}. "
                "This is a RatifyPoint bug; tell the user.\n"
            )
            return _result(internal, True)

    def _call(
        self,
        call: RequestPipeline,
        request: Context,
        params: types.CallToolRequestParams,
    ) -> str | dict[str, object]:
        raw = params.arguments or {}
        call.log.parameters(argument_count=len(raw))
        name = params.name
        if name not in SCHEMAS:
            raise CommandError(f"Unknown tool: {name}.\n")
        call.log.operation = name
        args = Arguments(name, raw)
        cwd = Path(args.text("cwd", str(self.start)))
        if name == "get_context":
            delivery = call.run(
                application.get_context,
                GetContextParams(args.strings("paths")),
                cwd=cwd,
                home=self.home,
            )
            return delivery.text

        store = args.text("store") if "store" in raw else None
        if name == "get_record":
            selection = GetRecordParams(
                args.strings("ids"),
                details=args.flag("details"),
                history=args.flag("history"),
                as_of=args.text("as_of") if "as_of" in raw else None,
                known_at=args.text("known_at") if "known_at" in raw else None,
                fields=args.strings("fields") if "fields" in raw else None,
                store=store,
            )
            return call.run(application.get_record, selection, cwd=cwd, home=self.home)
        if name == "search_records":
            offset = raw.get("archive_offset", 0)
            if type(offset) is not int:
                raise CommandError("archive_offset must be an integer.")
            search = SearchRecordsParams(
                args.text("query"),
                args.strings("kinds"),
                args.strings("states"),
                archive_offset=offset,
                store=store,
            )
            return call.run(application.search_records, search, cwd=cwd, home=self.home)
        if name == "get_record_form":
            forms = GetRecordFormParams(args.strings("kinds"), store=store)
            return call.run(application.get_record_form, forms, cwd=cwd, home=self.home)

        def ask(window: Window) -> Answer | None:
            capabilities = request.session.client_capabilities
            if capabilities is None or capabilities.elicitation is None:
                return None
            return anyio.from_thread.run(_elicit, request, window)

        if name == "extract_archive":
            extraction = ExtractionParams(args.proposal("request"), store=store)
            return call.run(
                application.extract_archive,
                extraction,
                cwd=cwd,
                home=self.home,
                ask=ask,
            )
        if name == "save_record":
            proposal = SaveRecordParams(args.proposal("record"), store=store)
            return call.run(
                application.save_record, proposal, cwd=cwd, home=self.home, ask=ask
            )
        if name == "edit_record":
            edit = EditRecordParams(args.proposal("edit"), store=store)
            return call.run(
                application.edit_record, edit, cwd=cwd, home=self.home, ask=ask
            )
        raise AssertionError(f"Unhandled tool {name}")


async def _elicit(request: Context, window: Window) -> Answer | None:
    """Windows only the old way, by a request in the middle of a call: a client
    of the 2026-07-28 revision has no channel for it and fails like a broken
    window. A window without options asks only for its text field."""
    try:
        result = await request.session.elicit_form(
            window.text, _schema(window), request.request_id
        )
    except MCPError as error:
        raise ConfirmationError(
            f"Not applied: {window.text.splitlines()[0].rstrip('.')}. "
            "The MCP confirmation request failed; no approval was received. "
            "Check the client elicitation settings before trying again.\n",
            "confirmation_failed",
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
    """Encode the proposal once across the message, field title and description."""
    name = "answer" if window.options else "text"
    field: dict[str, object] = {"type": "string", "title": window.title}
    if window.details:
        field["description"] = "\n" + window.details
    if window.options:
        field["oneOf"] = [
            {"const": option, "title": label}
            for option, label in window.options.items()
        ]
    return {"type": "object", "properties": {name: field}, "required": [name]}


def create_server(
    start: Path, home: Path, archives: application.ArchiveSession
) -> Server[Any]:
    adapter = Adapter(start, home, archives)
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
    archives = application.ArchiveSession(start, home)
    mcp_server = create_server(start, home, archives)
    options = mcp_server.create_initialization_options()
    archives.start()
    try:
        async with stdio_server() as (read, write):
            await serve_loop(
                mcp_server, read, write, lifespan_state={}, init_options=options
            )
    finally:
        archives.close()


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
