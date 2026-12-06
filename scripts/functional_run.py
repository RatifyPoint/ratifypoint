"""Complete lifecycles over real MCP stdio, Git, CLI and record files.

The official MCP client supplies generated form inputs. No RatifyPoint internals
are imported or replaced. Optional 1.x CLI creates legacy data through its own
runtime before the current CLI reads and upgrades it.
"""

import argparse
import json
import re
import subprocess
import sys
from collections import deque
from collections.abc import Mapping
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import anyio
import mcp_types as types
from mcp.client.session import ClientRequestContext, ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

RULE: dict[str, object] = {
    "kind": "rule",
    "type": "required",
    "title": "Preserve geographic context",
    "statement": "Resolve geographic names using confirmed parent relationships.",
    "scopes": ["./"],
    "areas": ["geography"],
}
PROFILES: list[dict[str, object]] = [
    {
        "kind": "profile",
        "entity_type": "server",
        "entity_name": "generated-server",
        "title": "Generated development server",
        "statement": "Development capacity.",
        "scopes": ["./"],
        "properties": {
            "cpu": {"model": "Generated CPU", "cores": 48, "threads": 96},
            "memory": {"bytes": 134721630208, "swap_bytes": 0},
            "enabled": False,
            "unknown": None,
            "load": 0.25,
            "disks": [{"bytes": 3840755982336, "mounted": True}],
            "observed_at": "2026-10-07",
            "a/b~c": ["literal key"],
        },
    },
    {
        "kind": "profile",
        "entity_type": "service",
        "entity_name": "generated-search",
        "title": "Generated search cluster",
        "statement": "Search cluster topology.",
        "scopes": ["./"],
        "properties": {
            "version": "3.7.0",
            "nodes": 13,
            "hosts": [{"name": "data-1", "nodes": ["node-1", "node-2"]}],
            "settings": {"allocation.enabled": True, "rebalance": False},
            "notes": "Generated capacity observations; verify before a real workload.",
        },
    },
]


class FormInputs:
    """Generated decisions on forms received by the actual SDK client."""

    def __init__(self) -> None:
        self.replies: deque[types.ElicitResult | types.ErrorData] = deque()
        self.requests: list[types.ElicitRequestFormParams] = []

    def accept(self, choice: str, text: str = "") -> None:
        self.replies.append(
            types.ElicitResult(
                action="accept", content={"answer": choice, "text": text}
            )
        )

    async def __call__(
        self, context: ClientRequestContext, params: types.ElicitRequestParams
    ) -> types.ElicitResult | types.ErrorData:
        assert isinstance(params, types.ElicitRequestFormParams), params
        self.requests.append(params)
        assert self.replies, f"Unexpected form: {params.message}"
        return self.replies.popleft()


async def call(
    client: ClientSession,
    tool: str,
    arguments: Mapping[str, object],
    expected: str,
    *,
    error: bool = False,
) -> types.CallToolResult:
    reply = await client.call_tool(tool, dict(arguments))
    text = result_text(reply)
    assert bool(reply.is_error) == error, f"{tool}: unexpected error status: {text}"
    assert expected in text, f"{tool}: expected {expected!r}, got {text!r}"
    print(f"{tool}: {text.splitlines()[0]}", flush=True)
    return reply


def result_text(reply: types.CallToolResult) -> str:
    return "\n".join(
        part.text for part in reply.content if isinstance(part, types.TextContent)
    )


def saved_id(reply: types.CallToolResult) -> str:
    match = re.search(r"[Ss]aved as ([a-z0-9-]+)", result_text(reply))
    assert match, result_text(reply)
    return match.group(1)


def record_files(project: Path) -> dict[Path, bytes]:
    return {
        path.relative_to(project): path.read_bytes()
        for path in (project / ".ratifypoint" / "records").rglob("*.json")
    }


def make_project(project: Path) -> None:
    project.mkdir()
    for arguments in (
        ("init", "--quiet"),
        ("config", "user.name", "Functional Run"),
        ("config", "user.email", "functional@example.invalid"),
    ):
        subprocess.run(
            ["git", "-C", str(project), *arguments], check=True, capture_output=True
        )


async def lifecycle(executable: Path, project: Path, mode: str) -> None:
    forms = FormInputs()
    server = StdioServerParameters(
        command=str(executable), args=["mcp", "serve"], cwd=project
    )
    profile_ids: list[str] = []
    async with stdio_client(server) as (reader, writer):
        async with ClientSession(
            reader, writer, elicitation_callback=forms, read_timeout_seconds=30
        ) as client:
            await client.initialize()
            tool_names = {tool.name for tool in (await client.list_tools()).tools}
            assert len(tool_names) == 8 and "save_record" in tool_names
            assert "save_records" not in tool_names and "edit_records" not in tool_names
            await call(client, "get_project_context", {}, "not set up")
            forms.replies.append(types.ElicitResult(action="decline"))
            await call(client, "init_project", {}, "client declined", error=True)
            assert not (project / ".ratifypoint").exists()
            forms.accept(mode)
            forms.replies.append(
                types.ErrorData(code=-32601, message="Generated unavailable form")
            )
            await call(
                client, "init_project", {}, "confirmation request failed", error=True
            )
            assert not (project / ".ratifypoint").exists()
            forms.accept(mode)
            forms.replies.append(
                types.ElicitResult(action="accept", content={"answer": "english"})
            )
            await call(client, "init_project", {}, f"set up here in {mode} mode")
            assert set(forms.requests[-1].requested_schema["properties"]) == {"answer"}
            settings = project / ".ratifypoint" / "settings.json"
            assert json.loads(settings.read_text())["language"] == "English"

            forms.accept(mode)
            forms.accept("other")
            forms.replies.append(types.ElicitResult(action="cancel"))
            await call(client, "init_project", {}, "client cancelled", error=True)
            assert json.loads(settings.read_text())["language"] == "English"

            forms.accept(mode)
            forms.accept("other")
            forms.replies.append(
                types.ElicitResult(action="accept", content={"text": "Русский"})
            )
            await call(client, "init_project", {}, "Write records in Русский")
            assert set(forms.requests[-1].requested_schema["properties"]) == {"text"}
            assert json.loads(settings.read_text())["language"] == "Русский"
            await call(
                client,
                "init_project",
                {"mode": mode, "language": "English"},
                "unknown argument",
                error=True,
            )
            form = await call(
                client, "get_record_form", {"kinds": ["profile", "rule"]}, "JSON object"
            )
            assert '"cores": 48' in result_text(form)
            for tool, arguments in (
                ("save_records", {"records": [RULE]}),
                ("save_record", {"record": [RULE, RULE]}),
                ("save_record", {"record": RULE, "confirm": "approve"}),
                ("save_record", {"confirm": [{"n": 1, "answer": "approve"}]}),
                ("edit_record", {"edit": [{"action": "delete"}]}),
            ):
                await call(client, tool, arguments, "", error=True)
            assert not record_files(project)
            forms.accept("approve")
            original = saved_id(
                await call(client, "save_record", {"record": RULE}, "Saved as")
            )
            details = forms.requests[-1].requested_schema["properties"]["answer"][
                "description"
            ]
            assert str(RULE["statement"]) in details and "geography" in details
            before = record_files(project)
            await call(client, "save_record", {"record": RULE}, "Already recorded")
            assert record_files(project) == before

            for profile in PROFILES:
                for response, expected in (
                    (types.ElicitResult(action="decline"), "client declined"),
                    (types.ElicitResult(action="cancel"), "client cancelled"),
                    (types.ElicitResult(action="accept"), "without content"),
                    (
                        types.ElicitResult(action="accept", content={}),
                        "invalid confirmation",
                    ),
                    (
                        types.ElicitResult(action="accept", content={"answer": "Yes"}),
                        "invalid confirmation",
                    ),
                    (
                        types.ElicitResult(
                            action="accept", content={"answer": "approve", "text": 42}
                        ),
                        "required text string",
                    ),
                ):
                    forms.replies.append(response)
                    await call(
                        client, "save_record", {"record": profile}, expected, error=True
                    )
                    assert record_files(project) == before
                forms.accept("cancel")
                await call(client, "save_record", {"record": profile}, "Skip selected")
                assert record_files(project) == before
                forms.accept("change")
                forms.replies.append(
                    types.ElicitResult(
                        action="accept", content={"text": "Review capacity first"}
                    )
                )
                await call(
                    client, "save_record", {"record": profile}, "Review capacity first"
                )
                assert record_files(project) == before
                forms.accept("approve")
                identity = saved_id(
                    await call(client, "save_record", {"record": profile}, "Saved as")
                )
                profile_ids.append(identity)
                path = (
                    project
                    / ".ratifypoint"
                    / "records"
                    / "profile"
                    / f"{identity}.json"
                )
                stored = json.loads(path.read_text())
                assert stored["properties"] == profile["properties"]
                assert stored["confirmation"] == "elicitation"
                details = forms.requests[-1].requested_schema["properties"]["answer"][
                    "description"
                ]
                assert (
                    json.dumps(profile["properties"], ensure_ascii=False, indent=2)
                    in details
                )
                before = record_files(project)
            selected = await call(
                client,
                "get_record",
                {
                    "ids": [profile_ids[0]],
                    "fields": [
                        "/properties/cpu",
                        "/properties/memory/swap_bytes",
                        "/properties/enabled",
                        "/properties/unknown",
                        "/properties/disks/0/bytes",
                        "/properties/a~1b~0c/0",
                    ],
                },
                '"cores": 48',
            )
            assert selected.structured_content is not None
            values = selected.structured_content["records"][0]["fields"]
            assert values["/properties/enabled"] is False
            assert values["/properties/unknown"] is None
            assert values["/properties/memory/swap_bytes"] == 0
            assert values["/properties/a~1b~0c/0"] == "literal key"
            for fields in (
                ["/properties/missing"],
                ["/properties/disks/01"],
                ["/~2"],
                [],
            ):
                await call(
                    client,
                    "get_record",
                    {"ids": [profile_ids[0]], "fields": fields},
                    "",
                    error=True,
                )
            assert record_files(project) == before

            revised = (
                "Resolve geographic names only with verified parent relationships."
            )
            edit: dict[str, object] = {
                "id": original,
                "action": "replace",
                "statement": revised,
            }
            forms.replies.append(types.ElicitResult(action="decline"))
            await call(
                client, "edit_record", {"edit": edit}, "client declined", error=True
            )
            assert record_files(project) == before
            forms.accept("approve")
            replaced = result_text(
                await call(client, "edit_record", {"edit": edit}, "Replaced:")
            )
            current = replaced.split(" → ", 1)[1].split(".", 1)[0]
            await call(
                client,
                "get_record",
                {"ids": [original, current], "details": True, "history": True},
                "state: replaced",
            )
            before = record_files(project)
            await call(
                client, "edit_record", {"edit": {**edit, "id": current}}, "Unchanged"
            )
            assert record_files(project) == before
            for action, expected in (
                ("delete", "Deleted:"),
                ("restore", "Restored:"),
                ("confirm", "Confirmed:"),
            ):
                forms.accept("approve")
                await call(
                    client,
                    "edit_record",
                    {"edit": {"id": current, "action": action}},
                    expected,
                )
            forms.accept("approve")
            await call(
                client,
                "edit_record",
                {"edit": {"id": current, "action": "link", "other_id": profile_ids[0]}},
                "Linked:",
            )
            forms.accept("approve")
            await call(
                client,
                "edit_record",
                {
                    "edit": {
                        "action": "rename_area",
                        "area": "geography",
                        "new_area": "locations",
                    }
                },
                "Renamed area",
            )
            await call(client, "search_records", {"query": "locations"}, current)
            await call(client, "get_project_context", {}, revised)
            question = {
                "kind": "question",
                "title": "Which region source is trusted?",
                "statement": "Which geographic reference should workers use?",
                "until_answered": "Keep existing geographic references.",
                "scopes": ["./"],
            }
            forms.accept("approve")
            question_id = saved_id(
                await call(client, "save_record", {"record": question}, "Saved as")
            )
            forms.accept("approve")
            await call(
                client,
                "edit_record",
                {
                    "edit": {
                        "id": question_id,
                        "action": "close",
                        "answer_id": current,
                    }
                },
                "Closed:",
            )
            await call(
                client,
                "get_record",
                {"ids": [question_id], "details": True},
                "state: closed",
            )
            forms.accept("approve")
            await call(
                client,
                "edit_record",
                {
                    "edit": {
                        "id": profile_ids[0],
                        "action": "not_conflict",
                        "other_id": profile_ids[1],
                    }
                },
                "Not conflicting:",
            )
            decision_ids = []
            for title, statement in (
                ("Stable source", "Keep stable source identities."),
                ("Stable ordering", "Preserve geographic input ordering."),
            ):
                forms.accept("approve")
                decision_ids.append(
                    saved_id(
                        await call(
                            client,
                            "save_record",
                            {
                                "record": {
                                    "kind": "decision",
                                    "title": title,
                                    "statement": statement,
                                    "scopes": ["./"],
                                }
                            },
                            "Saved as",
                        )
                    )
                )
            forms.accept("approve")
            merged = result_text(
                await call(
                    client,
                    "edit_record",
                    {
                        "edit": {
                            "ids": decision_ids,
                            "action": "replace",
                            "title": "Stable input identity and order",
                            "statement": (
                                "Keep stable source identities "
                                "and geographic input ordering."
                            ),
                        }
                    },
                    "Replaced:",
                )
            )
            merged_id = merged.split(" → ", 1)[1].split(".", 1)[0]
            history = result_text(
                await call(
                    client,
                    "get_record",
                    {
                        "ids": [merged_id],
                        "history": True,
                    },
                    "history:",
                )
            )
            assert all(identity in history for identity in decision_ids)
            cleanup = result_text(
                await call(client, "clean_memory", {}, "Memory cleanup")
            )
            while "Cleanup complete" not in cleanup:
                cleanup = result_text(await call(client, "clean_memory", {}, ""))
            assert not forms.replies

    before = record_files(project)
    async with stdio_client(server) as (reader, writer):
        async with ClientSession(reader, writer, read_timeout_seconds=30) as client:
            await client.initialize()
            for identity, profile in zip(profile_ids, PROFILES, strict=True):
                reply = await call(
                    client,
                    "get_record",
                    {"ids": [identity], "fields": ["/properties"]},
                    "properties",
                )
                assert reply.structured_content is not None
                assert (
                    reply.structured_content["records"][0]["fields"]["/properties"]
                    == profile["properties"]
                )
            await call(
                client,
                "save_record",
                {"record": {**RULE, "statement": "A separate unapproved rule."}},
                "cannot show",
                error=True,
            )
            await call(
                client,
                "edit_record",
                {"edit": {"id": current, "action": "delete"}},
                "cannot show",
                error=True,
            )
            await call(client, "init_project", {}, "cannot show", error=True)
            assert record_files(project) == before
    for cli_arguments in (
        ("show",),
        ("status",),
        ("hook", "session-start", "codex"),
        ("hook", "session-start", "claude-code"),
    ):
        process = subprocess.run(
            [str(executable), *cli_arguments],
            cwd=project,
            input=json.dumps({"cwd": str(project), "hook_event_name": "SessionStart"}),
            text=True,
            capture_output=True,
            check=True,
        )
        assert "DO NOT TRUST" not in process.stdout, process.stdout
        if cli_arguments[0] != "status":
            assert revised in process.stdout, process.stdout
    print(f"Complete {mode} lifecycle, typed profiles and restart: passed", flush=True)


async def legacy_lifecycle(executable: Path, legacy: Path, project: Path) -> None:
    forms = FormInputs()
    server = StdioServerParameters(
        command=str(legacy), args=["mcp", "serve"], cwd=project
    )
    profile = {
        **PROFILES[0],
        "properties": [
            {"name": "CPU", "value": "48 cores"},
            {"name": "RAM", "value": "125.47 GiB"},
        ],
    }
    async with stdio_client(server) as (reader, writer):
        async with ClientSession(reader, writer, elicitation_callback=forms) as client:
            await client.initialize()
            forms.accept("local")
            forms.accept("english")
            await call(client, "init_project", {}, "set up here")
            forms.accept("approve")
            identity = saved_id(
                await call(
                    client, "save_records", {"records": [profile]}, "Saved 1 of 1"
                )
            )
    path = project / ".ratifypoint" / "records" / "profile" / f"{identity}.json"
    original = json.loads(path.read_text())
    snapshot = record_files(project)
    server = StdioServerParameters(
        command=str(executable), args=["mcp", "serve"], cwd=project
    )
    async with stdio_client(server) as (reader, writer):
        async with ClientSession(reader, writer, elicitation_callback=forms) as client:
            await client.initialize()
            await call(
                client, "get_record", {"ids": [identity], "details": True}, "48 cores"
            )
            context = result_text(
                await call(client, "get_project_context", {}, identity)
            )
            assert "DO NOT TRUST" not in context
            assert record_files(project) == snapshot
            forms.accept("approve")
            replaced = result_text(
                await call(
                    client,
                    "edit_record",
                    {
                        "edit": {
                            "id": identity,
                            "action": "replace",
                            "properties": PROFILES[0]["properties"],
                        }
                    },
                    "Replaced:",
                )
            )
            current = replaced.split(" → ", 1)[1].split(".", 1)[0]
            reply = await call(
                client,
                "get_record",
                {"ids": [current], "fields": ["/properties"]},
                '"cores": 48',
            )
            assert reply.structured_content is not None
            assert (
                reply.structured_content["records"][0]["fields"]["/properties"]
                == PROFILES[0]["properties"]
            )
            await call(
                client, "get_record", {"ids": [current], "history": True}, identity
            )
            retired = json.loads(path.read_text())
            assert retired["properties"] == original["properties"]
            assert retired["knowledge_hash"] == original["knowledge_hash"]
    print(
        "Complete 1.x creation, 2.x migration and retained history: passed", flush=True
    )


async def scoped_lifecycle(executable: Path, project: Path) -> None:
    """Create, find, deliver, revise and reread scoped knowledge over real MCP."""
    for folder in ("app/generated", "billing", "bulk"):
        (project / folder).mkdir(parents=True)
    forms = FormInputs()
    server = StdioServerParameters(
        command=str(executable), args=["mcp", "serve"], cwd=project
    )
    saved: dict[str, str] = {}
    async with stdio_client(server) as (reader, writer):
        async with ClientSession(reader, writer, elicitation_callback=forms) as client:
            await client.initialize()
            forms.accept("local")
            forms.accept("english")
            await call(client, "init_project", {}, "set up here")
            proposals: dict[str, dict[str, object]] = {
                "currency": {
                    **RULE,
                    "title": "Refund currency",
                    "statement": 'The refund module must define CURRENCY = "EUR".',
                    "scopes": ["app/"],
                    "exclusions": ["app/generated/"],
                },
                "fact": {
                    "kind": "fact",
                    "known_how": "assumption",
                    "title": "Caroline at support group",
                    "statement": (
                        "Caroline visited the LGBTQ support group on 7 May 2023."
                    ),
                    "scopes": ["./"],
                },
                "russian": {
                    **RULE,
                    "title": "Возврат оплаты",
                    "statement": "Возврат оплаты требует подтверждение клиента.",
                    "scopes": ["billing/"],
                },
                "expired": {
                    **RULE,
                    "title": "Expired temporary currency",
                    "statement": 'The refund module must define CURRENCY = "USD".',
                    "scopes": ["app/"],
                    "effective_until": (date.today() - timedelta(days=1)).isoformat(),
                },
                "question": {
                    "kind": "question",
                    "title": "Which currency applies?",
                    "statement": "Which currency should refunds use?",
                    "until_answered": "Keep the existing currency.",
                    "scopes": ["app/"],
                },
                "project": {
                    **RULE,
                    "title": "Account identifiers in logs",
                    "statement": "Do not log account identifiers.",
                    "exclusions": ["app/generated/"],
                },
                "future": {
                    "kind": "fact",
                    "known_how": "assumption",
                    "title": "Future retention policy",
                    "statement": "Future retention is 30 days.",
                    "scopes": ["./"],
                    "exclusions": ["app/generated/"],
                    "effective_from": (date.today() + timedelta(days=1)).isoformat(),
                },
            }
            for name, proposal in proposals.items():
                forms.accept("approve")
                saved[name] = saved_id(
                    await call(client, "save_record", {"record": proposal}, "Saved as")
                )
            forms.accept("approve")
            await call(
                client,
                "edit_record",
                {
                    "edit": {
                        "id": saved["question"],
                        "action": "close",
                        "answer_id": saved["currency"],
                    }
                },
                "Closed:",
            )
            for query, expected in (
                ("When did Caroline go to the LGBTQ support group?", saved["fact"]),
                ("Какие требования: ВОЗВРАТ, ОПЛАТЫ?!", saved["russian"]),
                ("ＣＡＲＯＬＩＮＥ？", saved["fact"]),
            ):
                reply = await call(client, "search_records", {"query": query}, expected)
                assert result_text(reply).splitlines()[0].startswith(f"[{expected}]")
            await call(client, "search_records", {"query": "?!"}, "No records match")
            await call(
                client,
                "search_records",
                {"query": "qxzvnonexistent"},
                "No records match",
            )
            await call(
                client,
                "search_records",
                {"query": "Expired", "kinds": ["rule"]},
                "Expired on",
            )
            await call(
                client, "search_records", {"states": ["closed"]}, saved["question"]
            )
            reply = await call(
                client,
                "get_project_context",
                {"paths": ["app/refund.py"]},
                saved["currency"],
            )
            receipt = json.loads(
                result_text(reply).split("RatifyPoint delivery v1: ")[1]
            )
            assert receipt["complete"] and set(receipt["records"]) == {
                saved["currency"]
            }
            first_revision = receipt["records"][saved["currency"]]
            excluded = await call(
                client,
                "get_project_context",
                {"paths": ["app/generated/refund.py"]},
                "No records apply",
            )
            assert (
                json.loads(result_text(excluded).split("RatifyPoint delivery v1: ")[1])[
                    "records"
                ]
                == {}
            )
            forms.accept("approve")
            await call(
                client,
                "edit_record",
                {
                    "edit": {
                        "id": saved["currency"],
                        "action": "link",
                        "other_id": saved["fact"],
                    }
                },
                "Linked:",
            )
            reply = await call(
                client,
                "get_project_context",
                {"paths": ["app/refund.py"]},
                saved["currency"],
            )
            receipt = json.loads(
                result_text(reply).split("RatifyPoint delivery v1: ")[1]
            )
            assert receipt["records"][saved["currency"]] != first_revision
            bulk_ids = []
            for number in range(51):
                forms.accept("approve")
                bulk_ids.append(
                    saved_id(
                        await call(
                            client,
                            "save_record",
                            {
                                "record": {
                                    **RULE,
                                    "title": f"Generated check {number}",
                                    "statement": (
                                        "Bulk module preserves generated field "
                                        f"number {number}."
                                    ),
                                    "scopes": ["bulk/"],
                                }
                            },
                            "Saved as",
                        )
                    )
                )
            reply = await call(
                client,
                "get_project_context",
                {"paths": ["bulk/output.py"]},
                bulk_ids[-1],
            )
            receipt = json.loads(
                result_text(reply).split("RatifyPoint delivery v1: ")[1]
            )
            assert set(receipt["records"]) == set(bulk_ids)
            reply = await call(
                client, "search_records", {"query": "Bulk"}, "more match"
            )
            assert len(re.findall(r"^\[", result_text(reply), re.MULTILINE)) == 50
            core = result_text(await call(client, "get_project_context", {}, "INDEX"))
            for name in ("project", "future"):
                line = next(line for line in core.splitlines() if saved[name] in line)
                assert "not in app/generated/" in line, line
            assert "Effective from" in core
            for name, warning in (
                ("expired", "Expired on"),
                ("question", "Closed."),
                ("future", "Effective from"),
            ):
                for options in ({}, {"fields": ["/statement"]}, {"history": True}):
                    await call(
                        client, "get_record", {"ids": [saved[name]], **options}, warning
                    )
            for name in ("project", "fact", "currency", "future"):
                kind = str(proposals[name]["kind"])
                path = (
                    project / ".ratifypoint" / "records" / kind / f"{saved[name]}.json"
                )
                record = json.loads(path.read_text())
                original_title = record["title"]
                record["title"] += " changed outside RatifyPoint"
                path.write_text(json.dumps(record))
                paths = ["app/refund.py"] if name == "currency" else []
                await call(
                    client, "get_project_context", {"paths": paths}, "DO NOT TRUST"
                )
                await call(
                    client, "search_records", {"query": original_title}, "DO NOT TRUST"
                )
                for options in ({}, {"fields": ["/statement"]}, {"history": True}):
                    await call(
                        client,
                        "get_record",
                        {"ids": [saved[name]], **options},
                        "DO NOT TRUST",
                    )
                forms.accept("approve")
                await call(
                    client,
                    "edit_record",
                    {"edit": {"id": saved[name], "action": "confirm"}},
                    "Confirmed:",
                )
                for tool, arguments in (
                    ("get_project_context", {"paths": paths}),
                    ("search_records", {"query": original_title}),
                    ("get_record", {"ids": [saved[name]]}),
                    ("get_record", {"ids": [saved[name]], "fields": ["/statement"]}),
                ):
                    reply = await call(client, tool, arguments, saved[name])
                    assert "DO NOT TRUST" not in result_text(reply)
            assert not forms.replies
    async with stdio_client(server) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            await client.initialize()
            reply = await call(
                client,
                "get_project_context",
                {"paths": ["bulk/output.py"]},
                bulk_ids[-1],
            )
            assert (
                json.loads(result_text(reply).split("RatifyPoint delivery v1: ")[1])
                == receipt
            )
    print(
        "Complete scoped retrieval, revision receipts, expiry, "
        "exclusions and restart: passed",
        flush=True,
    )


async def complete_cleanup(client: ClientSession) -> str:
    """Finish the actual cleanup protocol, retaining all portions for review."""
    portions = []
    while True:
        text = result_text(await call(client, "clean_memory", {}, ""))
        portions.append(text)
        if "Cleanup complete" in text:
            return "\n".join(portions)


async def related_lifecycle(executable: Path, project: Path) -> None:
    """Approve linked rules, schedule replacements, review changes and recover."""
    forms = FormInputs()
    server = StdioServerParameters(
        command=str(executable), args=["mcp", "serve"], cwd=project
    )
    async with stdio_client(server) as (reader, writer):
        async with ClientSession(reader, writer, elicitation_callback=forms) as client:
            await client.initialize()
            forms.accept("shared")
            forms.accept("english")
            await call(client, "init_project", {}, "set up here")
            await call(client, "get_record_form", {"kinds": ["rule"]}, "related")
            forms.accept("approve")
            basis = saved_id(
                await call(
                    client,
                    "save_record",
                    {
                        "record": {
                            **RULE,
                            "title": "Retention policy",
                            "statement": "Retain business records for 30 days.",
                        }
                    },
                    "Saved as",
                )
            )
            forms.accept("approve")
            dependent = saved_id(
                await call(
                    client,
                    "save_record",
                    {
                        "record": {
                            **RULE,
                            "title": "Export retention",
                            "statement": (
                                "Export archives follow the approved retention policy."
                            ),
                            "related": [basis],
                        }
                    },
                    "Saved as",
                )
            )
            warning = f"Related record {basis} changed or needs review."
            assert warning not in await complete_cleanup(client)
            await call(
                client,
                "save_record",
                {"record": {**RULE, "related": ["rule-missing"]}},
                'record "rule-missing" does not exist',
                error=True,
            )
            tomorrow = (date.today() + timedelta(days=1)).isoformat()
            forms.accept("approve")
            reply = await call(
                client,
                "edit_record",
                {
                    "edit": {
                        "id": basis,
                        "action": "replace",
                        "statement": "Retain business records for 14 days.",
                        "effective_from": tomorrow,
                    }
                },
                "Replaced:",
            )
            future = result_text(reply).split(" → ", 1)[1].split(".", 1)[0]
            context = result_text(await call(client, "get_project_context", {}, basis))
            assert f"[{future}]" in context and "Current until replacement" in context
            await call(client, "search_records", {"query": "30 days"}, basis)
            await call(
                client, "get_record", {"ids": [basis], "details": True}, "state: active"
            )
            assert warning in await complete_cleanup(client)
            forms.accept("approve")
            await call(
                client,
                "edit_record",
                {"edit": {"id": dependent, "action": "confirm"}},
                "Confirmed:",
            )
            assert warning not in await complete_cleanup(client)
            forms.accept("approve")
            await call(
                client,
                "edit_record",
                {"edit": {"id": basis, "action": "confirm"}},
                "Confirmed:",
            )
            assert warning not in await complete_cleanup(client)

            # Bringing the scheduled decision forward crosses the real current
            # date through a confirmed edit; the runtime clock is never replaced.
            forms.accept("approve")
            reply = await call(
                client,
                "edit_record",
                {
                    "edit": {
                        "id": future,
                        "action": "replace",
                        "effective_from": date.today().isoformat(),
                    }
                },
                "Replaced:",
            )
            current = result_text(reply).split(" → ", 1)[1].split(".", 1)[0]
            context = result_text(
                await call(client, "get_project_context", {}, current)
            )
            assert f"[{basis}]" not in context and f"[{future}]" not in context
            await call(client, "search_records", {"states": ["replaced"]}, basis)
            await call(
                client,
                "get_record",
                {"ids": [basis], "details": True},
                "state: replaced",
            )
            await call(client, "get_record", {"ids": [current], "history": True}, basis)
            assert warning in await complete_cleanup(client)
            forms.accept("approve")
            await call(
                client,
                "edit_record",
                {"edit": {"id": dependent, "action": "confirm"}},
                "Confirmed:",
            )

            path = project / ".ratifypoint/records/rule" / f"{current}.json"
            record = json.loads(path.read_text())
            record["statement"] = "Retain business records for 10 days."
            path.write_text(json.dumps(record))
            await call(client, "get_record", {"ids": [current]}, "DO NOT TRUST")
            assert warning in await complete_cleanup(client)
            for identity in (dependent, current):
                forms.accept("approve")
                await call(
                    client,
                    "edit_record",
                    {"edit": {"id": identity, "action": "confirm"}},
                    "Confirmed:",
                )
            assert warning not in await complete_cleanup(client)
            forms.accept("approve")
            await call(
                client,
                "edit_record",
                {"edit": {"id": current, "action": "delete"}},
                "Deleted:",
            )
            context = result_text(
                await call(client, "get_project_context", {}, dependent)
            )
            assert all(
                f"[{identity}]" not in context for identity in (basis, future, current)
            )
            assert warning in await complete_cleanup(client)
            forms.accept("approve")
            await call(
                client,
                "edit_record",
                {"edit": {"id": dependent, "action": "confirm"}},
                "Confirmed:",
            )
            forms.accept("approve")
            await call(
                client,
                "edit_record",
                {"edit": {"id": current, "action": "restore"}},
                "Restored:",
            )
            assert warning in await complete_cleanup(client)

            forms.accept("approve")
            extra = saved_id(
                await call(
                    client,
                    "save_record",
                    {
                        "record": {
                            **RULE,
                            "title": "Archive format",
                            "statement": "Store export archives as JSON.",
                        }
                    },
                    "Saved as",
                )
            )
            forms.accept("approve")
            await call(
                client,
                "edit_record",
                {"edit": {"id": dependent, "action": "link", "other_id": extra}},
                "Linked:",
            )
            assert warning in await complete_cleanup(client)
            forms.accept("approve")
            await call(
                client,
                "edit_record",
                {"edit": {"id": dependent, "action": "confirm"}},
                "Confirmed:",
            )
            assert warning not in await complete_cleanup(client)
            reply = await call(
                client,
                "get_record",
                {"ids": [dependent], "fields": ["/related"]},
                "related",
            )
            assert reply.structured_content is not None
            assert reply.structured_content["records"][0]["fields"]["/related"] == [
                basis,
                extra,
            ]

            forms.accept("approve")
            question = saved_id(
                await call(
                    client,
                    "save_record",
                    {
                        "record": {
                            "kind": "question",
                            "title": "When do archives expire?",
                            "statement": "What is the archive expiry period?",
                            "until_answered": "Keep the currently approved policy.",
                            "scopes": ["./"],
                        }
                    },
                    "Saved as",
                )
            )
            forms.accept("approve")
            answer = saved_id(
                await call(
                    client,
                    "save_record",
                    {
                        "record": {
                            **RULE,
                            "title": "Archive expiry answer",
                            "statement": "The archive expiry period is 90 days.",
                            "question_id": question,
                            "effective_from": tomorrow,
                        }
                    },
                    "Saved as",
                )
            )
            await call(
                client,
                "get_record",
                {"ids": [question], "details": True},
                "state: active",
            )
            forms.accept("approve")
            await call(
                client,
                "edit_record",
                {
                    "edit": {
                        "id": answer,
                        "action": "replace",
                        "effective_from": date.today().isoformat(),
                    }
                },
                "Replaced:",
            )
            await call(
                client,
                "get_record",
                {"ids": [question], "details": True},
                "state: closed",
            )
            assert not forms.replies
    async with stdio_client(server) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            await client.initialize()
            await call(client, "get_project_context", {}, current)
            assert warning not in await complete_cleanup(client)
    print(
        "Complete related review, scheduled replacement and restart: passed", flush=True
    )


async def run(executable: Path, workspace: Path, legacy: Path | None) -> None:
    for mode in ("local", "shared"):
        project = workspace / mode
        make_project(project)
        await lifecycle(executable, project, mode)
    scoped = workspace / "scoped"
    make_project(scoped)
    await scoped_lifecycle(executable, scoped)
    related = workspace / "related"
    make_project(related)
    await related_lifecycle(executable, related)
    if legacy is not None:
        project = workspace / "legacy"
        make_project(project)
        await legacy_lifecycle(executable, legacy, project)
    print(f"Full functional run passed: {executable}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--executable", type=Path, default=Path(sys.executable).parent / "ratifypoint"
    )
    parser.add_argument("--legacy-executable", type=Path)
    parser.add_argument(
        "--workspace", type=Path, help="Keep generated projects for inspection"
    )
    arguments = parser.parse_args()
    if arguments.workspace is not None:
        arguments.workspace.mkdir(parents=True, exist_ok=True)
        anyio.run(
            run,
            arguments.executable.absolute(),
            arguments.workspace,
            arguments.legacy_executable,
        )
    else:
        with TemporaryDirectory(prefix="ratifypoint-functional-") as directory:
            anyio.run(
                run,
                arguments.executable.absolute(),
                Path(directory),
                arguments.legacy_executable,
            )


if __name__ == "__main__":
    main()
