"""Run the complete portable-store workflow using installed CLI and MCP processes."""

import argparse
import getpass
import json
import shutil
import subprocess
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from pathlib import Path

import anyio
from functional_run import (
    FormInputs,
    call,
    delivered_ids,
    environment,
    handle,
    result_text,
    run_cli,
    saved_id,
)
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client


@asynccontextmanager
async def client_for(
    executable: Path, cwd: Path, user: Path, forms: FormInputs
) -> AsyncIterator[ClientSession]:
    server = StdioServerParameters(
        command=str(executable), args=["mcp", "serve"], cwd=cwd, env=environment(user)
    )
    async with stdio_client(server) as (reader, writer):
        async with ClientSession(
            reader, writer, elicitation_callback=forms, read_timeout_seconds=20
        ) as client:
            print(f"Starting MCP session in {cwd}", flush=True)
            await client.initialize()
            print("MCP session ready", flush=True)
            yield client


def git(project: Path, *args: str) -> None:
    subprocess.run(
        [
            "git",
            "-C",
            str(project),
            "-c",
            "user.name=Generated",
            "-c",
            "user.email=generated@example.invalid",
            *args,
        ],
        check=True,
        capture_output=True,
    )


async def approve(
    client: ClientSession,
    forms: FormInputs,
    tool: str,
    arguments: Mapping[str, object],
    expected: str,
) -> str:
    forms.accept("approve")
    reply = await call(client, tool, arguments, expected)
    assert not forms.replies, f"{tool} skipped its user confirmation"
    return result_text(reply)


async def save(
    client: ClientSession,
    forms: FormInputs,
    title: str,
    scope: str,
    destination: str = "default",
    cwd: Path | None = None,
) -> str:
    arguments: dict[str, object] = {
        "store": destination,
        "record": {
            "kind": "rule",
            "type": "required",
            "title": title,
            "statement": title,
            "scopes": [scope],
        },
    }
    if cwd:
        arguments["cwd"] = str(cwd)
    forms.accept("approve")
    reply = await call(client, "save_record", arguments, "Saved as")
    form = forms.requests[-1]
    assert form.message.endswith(f" → Store {destination}")
    choice = form.requested_schema["properties"]["answer"]
    assert choice["title"] == title and title not in choice["description"]
    if scope == ".":
        assert choice["description"].endswith("Applies to  Entire project")
    return saved_id(reply)


async def run(executable: Path, workspace: Path) -> None:
    workspace.mkdir(parents=True, exist_ok=False)
    first, second = workspace / "user-one", workspace / "user-two"
    shared = workspace / "Documents" / "arbitrary-folder"
    api, mobile = workspace / "server", workspace / "phone"
    billing = api / "payments"
    billing.mkdir(parents=True)
    mobile.mkdir()
    (billing / "refund.py").write_text("CURRENCY = None\n")
    first.mkdir()
    (first / ".gitconfig").write_text("[user]\n    name = Mobile Contributor\n")
    git(api, "init")
    git(api, "config", "user.name", "Server Contributor")
    git(api, "config", "user.email", "server@example.invalid")
    account = {"username": getpass.getuser()}

    forms = FormInputs()
    async with client_for(executable, api, first, forms) as client:
        personal = await save(
            client, forms, "Print the local payments summary", "payments/"
        )
        personal_file = (
            first / "data/ratifypoint/default/records/rule" / f"{personal}.json"
        )
        assert json.loads(personal_file.read_text())["author"] == account
        profile = first / "config/ratifypoint/settings.json"
        settings = json.loads(profile.read_text())
        assert "author" not in settings
        settings["author"] = "Earlier installation"
        profile.write_text(json.dumps(settings))
        await approve(
            client,
            forms,
            "edit_record",
            {"edit": {"id": personal, "action": "confirm"}},
            "Confirmed:",
        )
        assert json.loads(personal_file.read_text())["state_changed"]["by"] == account
        assert not (api / ".ratifypoint").exists()
        run_cli(
            executable,
            api,
            first,
            "store",
            "create",
            "backend",
            "--project",
            "acme/API",
            "--applies-to",
            "acme/*",
        )
        (mobile / ".ratifypoint").mkdir()
        (mobile / ".ratifypoint/settings.json").write_text(
            json.dumps({"project": "acme/Mobile"})
        )
        run_cli(
            executable,
            api,
            first,
            "store",
            "create",
            "acme",
            "--path",
            str(shared),
            "--applies-to",
            "acme/*",
        )
        missing = workspace / "missing"
        assert "Cannot read settings" in run_cli(
            executable, api, first, "store", "connect", str(missing), error=True
        )
        assert not missing.exists()
        inventory = json.loads(run_cli(executable, api, first, "store", "list"))
        assert {row["store"] for row in inventory["stores"] if row["active"]} == {
            "default",
            "backend",
            "acme",
        }
        run_cli(
            executable,
            api,
            first,
            "store",
            "update",
            "acme",
            "--applies-to",
            "acme/API",
            "--language",
            "Russian",
        )
        await call(
            client,
            "get_record_form",
            {"store": "acme", "kinds": ["rule"]},
            "Write records in Russian",
        )
        mobile_status = json.loads(run_cli(executable, mobile, first, "store", "list"))
        assert not next(
            row["active"] for row in mobile_status["stores"] if row["store"] == "acme"
        )
        run_cli(executable, api, first, "store", "update", "acme", "--applies-to")
        assert json.loads((shared / "settings.json").read_text())["applies_to"] == []
        run_cli(
            executable,
            api,
            first,
            "store",
            "update",
            "acme",
            "--applies-to",
            "acme/*",
            "tools/Billing",
        )
        assert json.loads((shared / "settings.json").read_text()) == {
            "store": "acme",
            "applies_to": ["acme/*", "tools/Billing"],
            "language": "Russian",
        }
        api_only = await save(client, forms, "Backend release checklist", ".", "acme")
        common = await save(
            client, forms, "Generated protocol uses cents", "./", "acme", cwd=mobile
        )
        assert forms.requests[-1].message == "NEW RULE → acme/Mobile → Store acme"
        scoped = await save(
            client, forms, "Use EUR for refund currency", "./acme/API/payments/", "acme"
        )
        common_record = json.loads(
            (shared / "records/rule" / f"{common}.json").read_text()
        )
        assert common_record["scopes"] == ["./"]
        assert common_record["author"] == account
        scoped_file = shared / "records/rule" / f"{scoped}.json"
        scoped_record = json.loads(scoped_file.read_text())
        assert scoped_record["scopes"] == ["./acme/API/payments/"]
        assert scoped_record["author"] == {
            **account,
            "git_name": "Server Contributor",
            "git_email": "server@example.invalid",
        }
        embedded = await save(client, forms, "Shared release contract", "./", "backend")
        git(mobile, "init")
        git(mobile, "config", "user.email", "mobile@example.invalid")
        forms.accept("approve")
        summary = saved_id(
            await call(
                client,
                "save_record",
                {
                    "cwd": str(mobile),
                    "store": "acme",
                    "record": {
                        "kind": "decision",
                        "title": "Shared release index",
                        "statement": "Ship quarterly.",
                        "scopes": ["./"],
                    },
                },
                "Saved as",
            )
        )
        summary_file = shared / "records/decision" / f"{summary}.json"
        assert json.loads(summary_file.read_text())["author"] == {
            **account,
            "git_name": "Mobile Contributor",
            "git_email": "mobile@example.invalid",
        }
        forms.accept("approve")
        local_index = saved_id(
            await call(
                client,
                "save_record",
                {
                    "store": "backend",
                    "record": {
                        "kind": "decision",
                        "title": "Backend release",
                        "statement": "Ship after the release check.",
                        "scopes": ["."],
                    },
                },
                "Saved as",
            )
        )
        for project_root, total, expected in (
            (api, 4, ["├─ 0  default", "├─ 2  backend", "└─ 2  acme"]),
            (mobile, 2, ["├─ 0  default", "├─ 1  backend", "└─ 1  acme"]),
        ):
            event = json.dumps(
                {"cwd": str(project_root), "hook_event_name": "SessionStart"}
            )
            hook = subprocess.run(
                [executable, "hook", "session-start", "codex"],
                input=event,
                env=environment(first),
                capture_output=True,
                text=True,
                check=True,
            )
            notice = json.loads(hook.stdout)
            assert notice["systemMessage"].splitlines() == [
                f"RatifyPoint start context · {total} records",
                *expected,
            ]
            start_context = notice["hookSpecificOutput"]["additionalContext"]
            assert handle(summary) not in start_context and (
                handle(local_index) in start_context
            ) == (project_root == api)
        api_context = result_text(
            await call(
                client, "get_context", {"paths": ["payments/refund.py"]}, handle(scoped)
            )
        )
        assert handle(personal) in api_context
        registry = first / "config/ratifypoint/settings.json"
        snapshot = registry.read_bytes(), registry.stat().st_mtime_ns
        phone = result_text(
            await call(client, "get_context", {"cwd": str(mobile)}, handle(common))
        )
        assert (
            handle(scoped) not in phone
            and handle(api_only) not in phone
            and handle(embedded) in phone
        )
        await call(client, "get_context", {}, handle(api_only))
        await call(
            client,
            "search_records",
            {"query": "refund", "cwd": str(mobile)},
            handle(scoped),
        )
        assert (registry.read_bytes(), registry.stat().st_mtime_ns) == snapshot
        mixed = result_text(
            await call(
                client,
                "get_context",
                {"cwd": str(mobile), "paths": ["app.py", str(billing / "refund.py")]},
                handle(scoped),
            )
        )
        assert {handle(personal), handle(scoped)} <= delivered_ids(mixed)
        forms.accept("cancel")
        await call(
            client,
            "edit_record",
            {"edit": {"id": scoped, "action": "delete"}},
            "Skip selected",
        )
        edited = await approve(
            client,
            forms,
            "edit_record",
            {
                "edit": {
                    "id": scoped,
                    "action": "replace",
                    "statement": "Use GBP for refunds",
                }
            },
            "Replaced:",
        )
        current = edited.split(" → ")[1].strip().removesuffix(".")
        revised = json.loads((shared / "records/rule" / f"{current}.json").read_text())
        assert revised["author"] == scoped_record["author"]
        assert (
            json.loads(scoped_file.read_text())["state_changed"]["by"]
            == revised["author"]
        )
        await call(client, "get_record", {"ids": [current], "history": True}, scoped)
        await call(
            client, "get_context", {"paths": ["payments/refund.py"]}, handle(personal)
        )
        settings = json.loads(profile.read_text())
        settings["exclude_paths"] = [str(billing)]
        profile.write_text(json.dumps(settings))
        excluded = result_text(
            await call(
                client,
                "get_context",
                {"paths": ["payments/refund.py"]},
                handle(current),
            )
        )
        assert handle(personal) not in excluded
        assert (
            run_cli(
                executable, api, first, "get_context", "payments/refund.py"
            ).rstrip()
            == excluded.rstrip()
        )
        child = billing / "nested"
        child.mkdir()
        startup = result_text(
            await call(client, "get_context", {"cwd": str(child)}, handle(common))
        )
        assert "Stores: backend, acme" in startup
        assert (
            startup.rstrip()
            == run_cli(executable, child, first, "get_context").rstrip()
        )
        await call(
            client,
            "get_record",
            {"cwd": str(child), "store": "default", "ids": [personal]},
            "excluded",
            error=True,
        )
        neighbor = api / "payments-old"
        neighbor.mkdir()
        assert "Stores: default" in run_cli(executable, neighbor, first, "get_context")
        settings["exclude_paths"] = [str(child)]
        profile.write_text(json.dumps(settings))
        requested = ["payments/refund.py", "payments/nested/refund.py"]
        mixed = result_text(
            await call(client, "get_context", {"paths": requested}, handle(personal))
        )
        included, restricted = mixed.split(
            "RatifyPoint records for payments/nested/refund.py"
        )
        assert handle(personal) in included and handle(personal) not in restricted
        assert (
            mixed.rstrip()
            == run_cli(executable, api, first, "get_context", *requested).rstrip()
        )
        settings["exclude_paths"] = []
        profile.write_text(json.dumps(settings))
        run_cli(executable, api, first, "store", "disconnect", "backend")
        run_cli(executable, api, first, "store", "disconnect", "acme")
        after = result_text(await call(client, "get_context", {}, "Stores: default"))
        assert handle(common) not in after and handle(embedded) not in after
        await call(
            client,
            "get_record",
            {"ids": [common], "store": "acme"},
            "Unknown registered store",
            error=True,
        )
    async with client_for(executable, api, first, forms) as client:
        disconnected = json.loads(run_cli(executable, api, first, "store", "list"))
        assert {
            row["store"] for row in disconnected["stores"] if not row["connected"]
        } == {"backend", "acme"}
        assert "Already disconnected" in run_cli(
            executable, api, first, "store", "disconnect", "backend"
        )
        assert "always connected" in run_cli(
            executable, api, first, "store", "disconnect", "default", error=True
        )
        for location in (api / ".ratifypoint", shared):
            run_cli(executable, api, first, "store", "connect", str(location))
            assert "Already connected" in run_cli(
                executable, api, first, "store", "connect", str(location)
            )
        await call(client, "get_record", {"ids": [common, embedded]}, common)
    # The second developer receives only the marker-only mobile project first.
    phone_copy = workspace / "another-name"
    shutil.copytree(mobile, phone_copy)
    shared_copy = workspace / "other-location"
    shutil.copytree(shared, shared_copy)
    async with client_for(executable, phone_copy, second, forms) as client:
        initial = result_text(await call(client, "get_context", {}, "default"))
        assert handle(common) not in initial and handle(embedded) not in initial
        run_cli(executable, phone_copy, second, "store", "connect", str(shared_copy))
        after = result_text(await call(client, "get_context", {}, handle(common)))
        assert handle(embedded) not in after and handle(personal) not in after
        moved = shared_copy.rename(workspace / "moved-library")
        run_cli(executable, phone_copy, second, "store", "connect", str(moved))
        await call(client, "get_context", {}, handle(common))
        external = workspace / "unmarked" / "phone"
        external.mkdir(parents=True)
        unrelated = result_text(
            await call(client, "get_context", {"cwd": str(external)}, "default")
        )
        assert handle(common) not in unrelated and handle(api_only) not in unrelated
        await call(
            client,
            "get_record",
            {"ids": [common], "store": "acme", "cwd": str(external)},
            common,
        )
        discovered = workspace / "next-service"
        discovered.mkdir()
        (discovered / "payments").mkdir()
        (discovered / ".ratifypoint").mkdir()
        (discovered / ".ratifypoint/settings.json").write_text(
            json.dumps({"project": "acme/Next"})
        )
        await call(client, "get_context", {"cwd": str(discovered)}, handle(common))
        await call(
            client,
            "search_records",
            {"cwd": str(discovered), "query": "refund"},
            handle(current),
        )
        (phone_copy / ".ratifypoint/settings.json").unlink()
        unmanaged = result_text(
            await call(client, "get_context", {}, "Stores: default")
        )
        assert handle(common) not in unmanaged
    # Two independent branches each create an embedded store before receiving the other.
    repository = workspace / "integration"
    repository.mkdir()
    git(repository, "init", "-b", "main")
    git(repository, "commit", "--allow-empty", "-m", "base")
    git(repository, "branch", "parallel")
    branch_rules = []
    for branch in ("main", "parallel"):
        git(repository, "switch", branch)
        async with client_for(executable, repository, first, forms) as client:
            run_cli(
                executable,
                workspace,
                first,
                "store",
                "create",
                "integration",
                "--path",
                str(repository / ".ratifypoint"),
                "--project",
                "acme/Integration",
            )
            branch_rules.append(
                await save(
                    client, forms, f"Knowledge from {branch}", "./", "integration"
                )
            )
            branch_file = (
                repository / ".ratifypoint/records/rule" / f"{branch_rules[-1]}.json"
            )
            assert json.loads(branch_file.read_text())["author"] == {
                **account,
                "git_name": "Mobile Contributor",
            }
        git(repository, "add", ".ratifypoint")
        git(repository, "commit", "-m", f"Records from {branch}")
    git(repository, "merge", "main", "-m", "Combined knowledge")
    checkout = workspace / "downloaded"
    git(workspace, "clone", str(repository), str(checkout))
    async with client_for(executable, checkout, second, forms) as client:
        merged = result_text(
            await call(client, "get_context", {}, handle(branch_rules[0]))
        )
        assert handle(branch_rules[1]) in merged
        await approve(
            client,
            forms,
            "edit_record",
            {"edit": {"action": "delete", "id": branch_rules[1]}},
            "Deleted:",
        )
        await call(
            client,
            "get_record",
            {"ids": [branch_rules[1]], "details": True},
            "outdated",
        )
    for name in ("codex", "claude-code"):
        event = json.dumps({"cwd": str(checkout), "hook_event_name": "SessionStart"})
        hook = subprocess.run(
            [executable, "hook", "session-start", name],
            input=event,
            env=environment(second),
            check=True,
            capture_output=True,
            text=True,
        )
        delivered = json.loads(hook.stdout)["hookSpecificOutput"]["additionalContext"]
        assert (
            handle(branch_rules[0]) in delivered
            and handle(branch_rules[1]) not in delivered
        )
    for command in (
        ["store", "list"],
        ["get_context", "payments/refund.py"],
    ):
        subprocess.run(
            [executable, *command],
            cwd=api,
            env=environment(first),
            check=True,
            capture_output=True,
        )
    assert not forms.replies
    print("Eight portable-store scenarios passed through installed CLI and MCP.")


def main() -> None:
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--executable", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    args = parser.parse_args()
    anyio.run(run, args.executable.resolve(), args.workspace.resolve())


if __name__ == "__main__":
    main()
