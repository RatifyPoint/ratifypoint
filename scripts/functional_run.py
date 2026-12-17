"""Complete lifecycles over real MCP stdio, Git, CLI and record files.

The official MCP client supplies generated form inputs. No RatifyPoint internals
are imported or replaced. Each run installs its own user configuration.
"""

import argparse
import getpass
import json
import os
import re
import subprocess
import sys
from collections import deque
from collections.abc import Mapping
from contextlib import AsyncExitStack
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
    match = re.search(r"[Ss]aved as ([\w.~-]+)\.\n", result_text(reply))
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


def environment(user: Path) -> dict[str, str]:
    """Run installed clients with separate knowledge, configuration and session logs."""
    return {
        **os.environ,
        "HOME": str(user),
        "XDG_CONFIG_HOME": str(user / "config"),
        "XDG_DATA_HOME": str(user / "data"),
    }


def run_cli(
    executable: Path, project: Path, user: Path, *arguments: str, error: bool = False
) -> str:
    process = subprocess.run(
        [executable, *arguments],
        cwd=project,
        env=environment(user),
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
    )
    assert (process.returncode != 0) == error, (
        arguments,
        process.stdout,
        process.stderr,
    )
    return process.stderr if error else process.stdout


async def lifecycle(executable: Path, project: Path) -> None:
    forms = FormInputs()
    tracing = {
        **environment(project.parent / "user"),
        "RATIFYPOINT_LOG_OUTPUT": "stderr",
        "RATIFYPOINT_LOG_LEVEL": "DEBUG",
    }
    server = StdioServerParameters(
        command=str(executable),
        args=["mcp", "serve"],
        cwd=project,
        env=tracing,
    )
    profile_ids: list[str] = []
    diagnostics = project.parent / "requests.jsonl"
    async with AsyncExitStack() as stack:
        stream = stack.enter_context(diagnostics.open("w"))
        reader, writer = await stack.enter_async_context(
            stdio_client(server, errlog=stream)
        )
        async with ClientSession(
            reader, writer, elicitation_callback=forms, read_timeout_seconds=30
        ) as client:
            await client.initialize()
            tool_names = {tool.name for tool in (await client.list_tools()).tools}
            assert tool_names == {
                "get_context",
                "get_record",
                "get_record_form",
                "search_records",
                "save_record",
                "edit_record",
            }
            await call(client, "get_context", {}, "No records yet")
            user = project.parent / "user"
            run_cli(
                executable,
                project,
                user,
                "store",
                "create",
                "generated",
                "--language",
                "English",
            )
            settings = project / ".ratifypoint/settings.json"
            assert json.loads(settings.read_text())["language"] == "English"
            run_cli(
                executable,
                project,
                user,
                "store",
                "update",
                "generated",
                "--language",
                "Русский",
            )
            assert json.loads(settings.read_text())["language"] == "Русский"
            form = await call(
                client, "get_record_form", {"kinds": ["profile", "rule"]}, "JSON object"
            )
            assert '"cores": 48' in result_text(form)
            for tool, arguments in (
                ("save_records", {"records": [RULE]}),
                ("save_record", {"store": "generated", "record": [RULE, RULE]}),
                (
                    "save_record",
                    {"store": "generated", "record": RULE, "confirm": "approve"},
                ),
                (
                    "save_record",
                    {"store": "generated", "confirm": [{"n": 1, "answer": "approve"}]},
                ),
                ("edit_record", {"edit": [{"action": "delete"}]}),
            ):
                await call(client, tool, arguments, "", error=True)
            assert not record_files(project)
            forms.accept("approve")
            original = saved_id(
                await call(
                    client,
                    "save_record",
                    {"store": "generated", "record": RULE},
                    "Saved as",
                )
            )
            rules = project / ".ratifypoint/records/rule"
            author = {
                "username": getpass.getuser(),
                "git_name": "Functional Run",
                "git_email": "functional@example.invalid",
            }
            assert (
                json.loads((rules / f"{original}.json").read_text())["author"] == author
            )
            details = forms.requests[-1].requested_schema["properties"]["answer"][
                "description"
            ]
            assert str(RULE["statement"]) in details and "geography" in details
            before = record_files(project)
            await call(
                client,
                "save_record",
                {"store": "generated", "record": RULE},
                "Already recorded",
            )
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
                        client,
                        "save_record",
                        {"store": "generated", "record": profile},
                        expected,
                        error=True,
                    )
                    assert record_files(project) == before
                forms.accept("cancel")
                await call(
                    client,
                    "save_record",
                    {"store": "generated", "record": profile},
                    "Skip selected",
                )
                assert record_files(project) == before
                forms.accept("change")
                forms.replies.append(
                    types.ElicitResult(
                        action="accept", content={"text": "Review capacity first"}
                    )
                )
                await call(
                    client,
                    "save_record",
                    {"store": "generated", "record": profile},
                    "Review capacity first",
                )
                assert record_files(project) == before
                forms.accept("approve")
                identity = saved_id(
                    await call(
                        client,
                        "save_record",
                        {"store": "generated", "record": profile},
                        "Saved as",
                    )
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
                changed = json.loads((rules / f"{current}.json").read_text())
                assert changed["author"] == changed["state_changed"]["by"] == author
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
                    "store": "generated",
                    "edit": {
                        "action": "rename_area",
                        "area": "geography",
                        "new_area": "locations",
                    },
                },
                "Renamed area",
            )
            await call(client, "search_records", {"query": "locations"}, current)
            await call(client, "get_context", {}, revised)
            question = {
                "kind": "question",
                "title": "Which region source is trusted?",
                "statement": "Which geographic reference should workers use?",
                "until_answered": "Keep existing geographic references.",
                "scopes": ["./"],
            }
            forms.accept("approve")
            question_id = saved_id(
                await call(
                    client,
                    "save_record",
                    {"store": "generated", "record": question},
                    "Saved as",
                )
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
                                "store": "generated",
                                "record": {
                                    "kind": "decision",
                                    "title": title,
                                    "statement": statement,
                                    "scopes": ["./"],
                                },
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
            assert not forms.replies

    log_text = diagnostics.read_text()
    for private in (
        str(project),
        revised,
        current,
        "Review capacity first",
        "generated-server",
    ):
        assert private not in log_text
    requests = [json.loads(line) for line in log_text.splitlines()]
    request_ids = {entry["request_id"] for entry in requests}
    assert len(request_ids) == len(requests)
    assert all(entry["source"] == "mcp" for entry in requests)
    assert {entry["operation"] for entry in requests} == tool_names | {"unknown"}
    assert {entry["result"] for entry in requests} >= {
        "rejected",
        "declined",
        "cancelled",
        "invalid_confirmation",
        "skipped",
        "changes_requested",
        "saved",
        "edited",
        "duplicate",
    }
    for entry in requests:
        assert 0 <= entry["confirmation_ms"] <= entry["duration_ms"]
        if entry["result"] == "saved":
            assert entry["confirmation_ms"] > 0
            assert entry["context"]["records_created"] == 1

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
                {
                    "store": "generated",
                    "record": {**RULE, "statement": "A separate unapproved rule."},
                },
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
            assert record_files(project) == before
            start = result_text(await call(client, "get_context", {}, revised))
    for cli_arguments, event in (
        (("get_context",), None),
        (("hook", "session-start", "codex"), "SessionStart"),
        (("hook", "session-start", "claude-code"), "SessionStart"),
        (("hook", "session-start", "codex"), "SubagentStart"),
        (("hook", "session-start", "claude-code"), "SubagentStart"),
    ):
        process = subprocess.run(
            [str(executable), *cli_arguments],
            cwd=project,
            env=tracing,
            input=json.dumps({"cwd": str(project), "hook_event_name": event}),
            text=True,
            capture_output=True,
            check=True,
        )
        assert "DO NOT TRUST" not in process.stdout, process.stdout
        if event:
            response = json.loads(process.stdout)
            assert ("systemMessage" in response) == (event == "SessionStart")
            assert response["hookSpecificOutput"] == {
                "hookEventName": event,
                "additionalContext": start,
            }
        else:
            assert process.stdout == start.rstrip("\n") + "\n"
        entry = json.loads(process.stderr)
        assert entry["request_id"] not in request_ids
        request_ids.add(entry["request_id"])
        assert entry["source"] == ("hook" if event else "cli")
        assert entry["operation"] == "get_context"
        assert entry["result"] == "success"
        assert revised not in process.stderr
        assert str(project) not in process.stderr
    print("Complete embedded lifecycle, typed profiles and restart: passed", flush=True)


async def scoped_lifecycle(executable: Path, project: Path) -> None:
    """Create, find, deliver, revise and reread scoped knowledge over real MCP."""
    for folder in ("app/generated", "billing", "bulk"):
        (project / folder).mkdir(parents=True)
    forms = FormInputs()
    server = StdioServerParameters(
        command=str(executable),
        args=["mcp", "serve"],
        cwd=project,
        env=environment(project.parent / "user"),
    )
    saved: dict[str, str] = {}
    async with stdio_client(server) as (reader, writer):
        async with ClientSession(reader, writer, elicitation_callback=forms) as client:
            await client.initialize()
            run_cli(
                executable,
                project,
                project.parent / "user",
                "store",
                "create",
                "generated",
            )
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
                    await call(
                        client,
                        "save_record",
                        {"store": "generated", "record": proposal},
                        "Saved as",
                    )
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
                "get_context",
                {"paths": ["app/refund.py"]},
                saved["currency"],
            )
            receipt = json.loads(
                result_text(reply).split("RatifyPoint delivery v1: ")[1]
            )
            assert receipt["complete"] and set(receipt["records"]) == {
                saved["currency"],
                saved["project"],
                saved["future"],
            }
            first_revision = receipt["records"][saved["currency"]]
            excluded = await call(
                client,
                "get_context",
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
                "get_context",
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
                                "store": "generated",
                                "record": {
                                    **RULE,
                                    "title": f"Generated check {number}",
                                    "statement": (
                                        "Bulk module preserves generated field "
                                        f"number {number}."
                                    ),
                                    "scopes": ["bulk/"],
                                },
                            },
                            "Saved as",
                        )
                    )
                )
            reply = await call(
                client,
                "get_context",
                {"paths": ["bulk/output.py"]},
                bulk_ids[-1],
            )
            receipt = json.loads(
                result_text(reply).split("RatifyPoint delivery v1: ")[1]
            )
            assert set(receipt["records"]) == {
                *bulk_ids,
                saved["project"],
                saved["future"],
            }
            reply = await call(
                client, "search_records", {"query": "Bulk"}, "more match"
            )
            assert len(re.findall(r"^\[", result_text(reply), re.MULTILINE)) == 50
            core = result_text(await call(client, "get_context", {}, "INDEX"))
            assert saved["project"] not in core and saved["future"] not in core
            file_context = result_text(
                await call(
                    client,
                    "get_context",
                    {"paths": ["app/refund.py"]},
                    saved["project"],
                )
            )
            assert saved["future"] in file_context and "Effective from" in file_context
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
                paths = ["app/refund.py"] if name != "fact" else []
                await call(client, "get_context", {"paths": paths}, "DO NOT TRUST")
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
                    ("get_context", {"paths": paths}),
                    ("search_records", {"query": original_title}),
                    ("get_record", {"ids": [saved[name]]}),
                    ("get_record", {"ids": [saved[name]], "fields": ["/statement"]}),
                ):
                    reply = await call(client, tool, arguments, saved[name])
                    assert "DO NOT TRUST" not in result_text(reply)
            before_restart = await call(
                client,
                "get_context",
                {"paths": ["bulk/output.py"]},
                bulk_ids[-1],
            )
            receipt = json.loads(
                result_text(before_restart).split("RatifyPoint delivery v1: ")[1]
            )
            assert not forms.replies
    async with stdio_client(server) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            await client.initialize()
            reply = await call(
                client,
                "get_context",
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


async def related_lifecycle(executable: Path, project: Path) -> None:
    """Approve linked rules, schedule replacements, review changes and recover."""
    forms = FormInputs()
    server = StdioServerParameters(
        command=str(executable),
        args=["mcp", "serve"],
        cwd=project,
        env=environment(project.parent / "user"),
    )
    async with stdio_client(server) as (reader, writer):
        async with ClientSession(reader, writer, elicitation_callback=forms) as client:
            await client.initialize()
            run_cli(
                executable,
                project,
                project.parent / "user",
                "store",
                "create",
                "generated",
            )
            await call(client, "get_record_form", {"kinds": ["rule"]}, "related")
            forms.accept("approve")
            basis = saved_id(
                await call(
                    client,
                    "save_record",
                    {
                        "store": "generated",
                        "record": {
                            **RULE,
                            "title": "Retention policy",
                            "statement": "Retain business records for 30 days.",
                        },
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
                        "store": "generated",
                        "record": {
                            **RULE,
                            "title": "Export retention",
                            "statement": (
                                "Export archives follow the approved retention policy."
                            ),
                            "related": [basis],
                        },
                    },
                    "Saved as",
                )
            )
            await call(
                client,
                "save_record",
                {"store": "generated", "record": {**RULE, "related": ["rule-missing"]}},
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
            context = result_text(await call(client, "get_context", {}, basis))
            assert f"[{future}]" in context and "Current until replacement" in context
            await call(client, "search_records", {"query": "30 days"}, basis)
            await call(
                client, "get_record", {"ids": [basis], "details": True}, "state: active"
            )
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
                {"edit": {"id": basis, "action": "confirm"}},
                "Confirmed:",
            )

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
            context = result_text(await call(client, "get_context", {}, current))
            assert f"[{basis}]" not in context and f"[{future}]" not in context
            await call(client, "search_records", {"states": ["replaced"]}, basis)
            await call(
                client,
                "get_record",
                {"ids": [basis], "details": True},
                "state: replaced",
            )
            await call(client, "get_record", {"ids": [current], "history": True}, basis)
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
            for identity in (dependent, current):
                forms.accept("approve")
                await call(
                    client,
                    "edit_record",
                    {"edit": {"id": identity, "action": "confirm"}},
                    "Confirmed:",
                )
            forms.accept("approve")
            await call(
                client,
                "edit_record",
                {"edit": {"id": current, "action": "delete"}},
                "Deleted:",
            )
            context = result_text(await call(client, "get_context", {}, dependent))
            assert all(
                f"[{identity}]" not in context for identity in (basis, future, current)
            )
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

            forms.accept("approve")
            extra = saved_id(
                await call(
                    client,
                    "save_record",
                    {
                        "store": "generated",
                        "record": {
                            **RULE,
                            "title": "Archive format",
                            "statement": "Store export archives as JSON.",
                        },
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
            forms.accept("approve")
            await call(
                client,
                "edit_record",
                {"edit": {"id": dependent, "action": "confirm"}},
                "Confirmed:",
            )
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
                        "store": "generated",
                        "record": {
                            "kind": "question",
                            "title": "When do archives expire?",
                            "statement": "What is the archive expiry period?",
                            "until_answered": "Keep the currently approved policy.",
                            "scopes": ["./"],
                        },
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
                        "store": "generated",
                        "record": {
                            **RULE,
                            "title": "Archive expiry answer",
                            "statement": "The archive expiry period is 90 days.",
                            "question_id": question,
                            "effective_from": tomorrow,
                        },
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
            await call(client, "get_context", {}, current)
    print(
        "Complete related review, scheduled replacement and restart: passed", flush=True
    )


async def export_lifecycle(executable: Path, project: Path) -> None:
    """Approve an export policy and verify the complete context after restart."""
    user = project.parent / "user"
    run_cli(executable, project, user, "store", "create", "generated")
    forms = FormInputs()
    server = StdioServerParameters(
        command=str(executable),
        args=["mcp", "serve"],
        cwd=project,
        env=environment(user),
    )
    procedure: dict[str, object] = {
        "kind": "procedure",
        "title": "Prepare the export",
        "statement": "Check the source revision before exporting.",
        "trigger": "A customer requests an export.",
        "steps": ["Check the revision.", "Export the approved revision."],
        "expected_result": "One verified archive.",
        "scopes": ["./"],
    }
    decision: dict[str, object] = {
        "kind": "adr",
        "title": "Use a portable archive",
        "statement": "Ship the approved files as ZIP.",
        "context": "Recipients use several operating systems.",
        "decision_drivers": ["Native extraction"],
        "options": [
            {"name": "ZIP", "pros": ["Portable"], "cons": ["Larger"]},
            {"name": "TAR", "pros": ["Permissions"], "cons": ["Extra tooling"]},
        ],
        "chosen_option": "ZIP",
        "rationale": "Recipients can open it directly.",
        "consequences": {"positive": ["Simple delivery"], "negative": ["Size"]},
        "scopes": ["./"],
    }
    fact = {
        "kind": "fact",
        "known_how": "verified",
        "observed_at": date.today().isoformat(),
        "title": "Archive size",
        "key": "archive-size",
        "scopes": ["./"],
    }
    async with stdio_client(server) as (reader, writer):
        async with ClientSession(reader, writer, elicitation_callback=forms) as client:
            await client.initialize()
            await call(
                client,
                "get_record_form",
                {"kinds": ["adr", "procedure", "fact"]},
                "decision_drivers",
            )
            invalid: list[tuple[dict[str, object], str]] = [
                ({**procedure, "steps": ["x" * 501]}, "steps"),
                ({**procedure, "steps": ["step"] * 51}, "steps"),
                ({**decision, "options": []}, "options"),
                ({**decision, "consequences": {"negative": ["Size"]}}, "positive"),
                ({**decision, "no_alternatives_because": "Mandated"}, "options"),
                (
                    {**fact, "statement": "Size unknown", "observed_at": None},
                    "observed_at",
                ),
                ({**PROFILES[0], "entity_type": "Server"}, "entity_type"),
                (
                    {**PROFILES[0], "properties": {"access": ["password=generated"]}},
                    "looks like a secret",
                ),
                ({**RULE, "type": "optional"}, "type"),
                ({**RULE, "kind": "invalid"}, "kind"),
                ({**RULE, "source": "legacy"}, "source"),
                ({**RULE, "author": "someone"}, "set by RatifyPoint"),
                ({**RULE, "title": "Two\nlines"}, "title"),
                ({**RULE, "title": "x" * 121}, "title"),
                ({**RULE, "statement": "x" * 1001}, "statement"),
                ({**RULE, "areas": ["topic"] * 6}, "areas"),
                ({**RULE, "additions": "x" * 20001}, "additions"),
                ({**RULE, "scopes": ["../outside"]}, "scopes"),
                ({**RULE, "scopes": ["!secret/"]}, "scopes"),
                ({**RULE, "scopes": ["missing.py"]}, "does not exist"),
                ({**RULE, "effective_from": "2026-02-30"}, "effective_from"),
                (
                    {
                        **RULE,
                        "effective_from": "2026-02-01",
                        "effective_until": "2026-01-01",
                    },
                    "effective_from",
                ),
            ]
            for proposal, problem in invalid:
                rejected = await call(
                    client,
                    "save_record",
                    {"store": "generated", "record": proposal},
                    problem,
                    error=True,
                )
                assert "password=generated" not in result_text(rejected)
            assert not forms.requests and not record_files(project)

            policies: list[dict[str, object]] = [
                decision,
                procedure,
                {**fact, "statement": "Archive size is 42 bytes.", "value": "42"},
                {**fact, "statement": "Archive size is 64 bytes.", "value": "64"},
                {
                    "kind": "recommendation",
                    "title": "Preview exports",
                    "statement": "Preview every archive.",
                    "scopes": ["./"],
                },
                {
                    "kind": "risk",
                    "title": "Old revision",
                    "statement": "The source can change.",
                    "likelihood": "low",
                    "impact": "high",
                    "scopes": ["./"],
                },
            ]
            policies.extend(
                {
                    **RULE,
                    "title": f"Export column {column}",
                    "statement": f"Retain column {column}. "
                    + "Keep its original order. " * 37,
                }
                for column in range(12)
            )
            identities = []
            for policy in policies:
                forms.accept("approve")
                reply = await call(
                    client,
                    "save_record",
                    {"store": "generated", "record": policy},
                    "Saved as",
                )
                identities.append(saved_id(reply))
            assert len(set(identities)) == len(policies)
            await call(client, "get_context", {}, "Conflicts with")
            forms.accept("approve")
            await call(
                client,
                "edit_record",
                {
                    "edit": {
                        "id": identities[2],
                        "action": "not_conflict",
                        "other_id": identities[3],
                    }
                },
                "Not conflicting",
            )
            await call(
                client,
                "save_record",
                {
                    "store": "generated",
                    "record": {**policies[-1], "title": "Duplicate column"},
                },
                "Already recorded",
            )
            before = record_files(project)
            assert not forms.replies
    async with stdio_client(server) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            await client.initialize()
            records = result_text(
                await call(
                    client,
                    "get_record",
                    {"ids": identities[:6], "details": True},
                    "Export the approved revision.",
                )
            )
            assert "ZIP" in records
            start = result_text(await call(client, "get_context", {}, identities[-1]))
            assert "Conflicts with" not in start and len(start) > 10000
    for name in ("codex", "claude-code"):
        hook = subprocess.run(
            [executable, "hook", "session-start", name],
            cwd=project,
            input=json.dumps({"hook_event_name": "SessionStart", "cwd": str(project)}),
            text=True,
            capture_output=True,
            check=True,
            env=environment(user),
        )
        output = json.loads(hook.stdout)["hookSpecificOutput"]["additionalContext"]
        assert "read the whole file" in output and output.endswith(start)
    assert before == record_files(project)
    print(
        "Complete export policy, validation, conflicts, long hooks and restart: passed",
        flush=True,
    )


async def shipping_passage(client: ClientSession, day: str) -> str:
    """Wait for semantic indexing, then verify the cited English source."""
    with anyio.fail_after(60):
        while True:
            reply = await client.call_tool(
                "search_records",
                {"kinds": ["archive"], "query": "envío de pedidos"},
            )
            text = result_text(reply)
            assert not reply.is_error, text
            if day in text and "Incomplete archive coverage" not in text:
                break
            await anyio.sleep(0.2)
    assert "semantic suggestion" in text, text
    match = re.search(r"\[(default~archive-[\w.]+)\] team/shipping\.md", text)
    assert match, text
    reference = match[1]
    await call(client, "get_record", {"ids": [reference]}, f"ship on {day}.")
    return reference


async def archive_lifecycle(executable: Path, project: Path) -> None:
    """Connect a folder, read live revisions across languages and revoke access."""
    user = project.parent / "user"
    notes = project.parent / "notes"
    notes.mkdir()
    meeting = notes / "shipping.md"
    meeting.write_text("Orders ship on Monday.")
    run_cli(
        executable,
        project,
        user,
        "archive",
        "connect",
        str(notes),
        "--name",
        "team",
        "--store",
        "default",
    )
    server = StdioServerParameters(
        command=str(executable),
        args=["mcp", "serve"],
        cwd=project,
        env=environment(user),
    )
    async with stdio_client(server) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            await client.initialize()
            original = await shipping_passage(client, "Monday")
            meeting.write_text("Orders ship on Friday.")
            await call(
                client,
                "get_record",
                {"ids": [original]},
                "Cannot read archive reference",
                error=True,
            )
            revised = await shipping_passage(client, "Friday")
            assert revised != original
            run_cli(
                executable,
                project,
                user,
                "archive",
                "disconnect",
                "team",
                "--store",
                "default",
            )
            await call(
                client,
                "get_record",
                {"ids": [revised]},
                "Cannot read archive reference",
                error=True,
            )
            await call(
                client,
                "search_records",
                {"kinds": ["archive"]},
                "No indexed archive matches.",
            )
    assert meeting.read_text() == "Orders ship on Friday."


async def run(executable: Path, workspace: Path) -> None:
    for name, workflow in (
        ("embedded", lifecycle),
        ("scoped", scoped_lifecycle),
        ("related", related_lifecycle),
        ("export", export_lifecycle),
        ("archive", archive_lifecycle),
    ):
        folder = workspace / name
        folder.mkdir()
        project = folder / "project"
        make_project(project)
        await workflow(executable, project)
    print(f"Full functional run passed: {executable}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--executable", type=Path, default=Path(sys.executable).parent / "ratifypoint"
    )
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
        )
    else:
        with TemporaryDirectory(prefix="ratifypoint-functional-") as directory:
            anyio.run(
                run,
                arguments.executable.absolute(),
                Path(directory),
            )


if __name__ == "__main__":
    main()
