"""Complete reliability workflows over real MCP processes, Git and record files.

Generated confirmation responses may wait while another actual client writes or
Git switches branches. No product components, clocks or filesystem calls are
replaced. Each workflow creates, changes, reads and recovers its own project.
"""

import argparse
import json
import os
import signal
import subprocess
import time
import traceback
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Event

import anyio
import mcp_types as types
from functional_run import (
    RULE,
    FormInputs,
    call,
    environment,
    make_project,
    record_files,
    result_text,
    run_cli,
    saved_id,
)
from functional_run import (
    run as core_run,
)
from mcp.client.session import ClientRequestContext, ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from store_workflow import run as store_run


class HeldApproval(FormInputs):
    """A real client's generated user response, released by the scenario driver."""

    def __init__(self) -> None:
        super().__init__()
        self.hold = False
        self.received = anyio.Event()
        self.release = anyio.Event()

    async def __call__(
        self, context: ClientRequestContext, params: types.ElicitRequestParams
    ) -> types.ElicitResult | types.ErrorData:
        answer = await super().__call__(context, params)
        if self.hold:
            self.received.set()
            await self.release.wait()
            self.hold = False
        return answer


@asynccontextmanager
async def project_client(
    executable: Path, project: Path, forms: FormInputs
) -> AsyncIterator[ClientSession]:
    server = StdioServerParameters(
        command=str(executable),
        args=["mcp", "serve"],
        cwd=project,
        env=environment(project.parent / "user"),
    )
    async with stdio_client(server) as (reader, writer):
        async with ClientSession(reader, writer, elicitation_callback=forms) as client:
            await client.initialize()
            yield client


def git(project: Path, *arguments: str, check: bool = True) -> str:
    completed = subprocess.run(
        ["git", "-C", str(project), *arguments],
        capture_output=True,
        text=True,
        check=check,
    )
    return completed.stdout + completed.stderr


async def save_rule(client: ClientSession, forms: FormInputs, statement: str) -> str:
    forms.accept("approve")
    return saved_id(
        await call(
            client,
            "save_record",
            {"store": "generated", "record": {**RULE, "statement": statement}},
            "Saved as",
        )
    )


async def replace_rule(
    client: ClientSession, forms: FormInputs, identity: str, statement: str
) -> str:
    forms.accept("approve")
    reply = await call(
        client,
        "edit_record",
        {"edit": {"id": identity, "action": "replace", "statement": statement}},
        "Replaced:",
    )
    return result_text(reply).split(" → ", 1)[1].split(".", 1)[0]


async def save_retention_policies(
    client: ClientSession, forms: FormInputs
) -> list[str]:
    predecessors = [await save_rule(client, forms, "Retain exports for 30 days.")]
    for number in range(15):
        forms.accept("approve")
        predecessors.append(
            saved_id(
                await call(
                    client,
                    "save_record",
                    {
                        "store": "generated",
                        "record": {
                            **RULE,
                            "title": f"Subsystem {number} retention",
                            "statement": "Retain exports for 30 days.",
                            "scopes": [f"src/subsystem-{number}/*.py"],
                        },
                    },
                    "Saved as",
                )
            )
        )
    return predecessors


async def branch_lifecycle(executable: Path, project: Path) -> None:
    make_project(project)
    git(project, "checkout", "-b", "main")
    forms = FormInputs()
    async with project_client(executable, project, forms) as client:
        run_cli(
            executable, project, project.parent / "user", "store", "create", "generated"
        )
        original = await save_rule(client, forms, "Retain exports for 30 days.")
        git(project, "add", ".ratifypoint")
        git(project, "commit", "-qm", "Initial approved policy")
        git(project, "checkout", "-b", "dev")
        development = await replace_rule(
            client, forms, original, "Retain exports for 14 days."
        )
        git(project, "add", ".ratifypoint")
        git(project, "commit", "-qm", "Development policy")
        await call(client, "get_context", {}, "14 days")
        git(project, "checkout", "main")
        context = result_text(await call(client, "get_context", {}, "30 days"))
        assert "14 days" not in context
        worktree = project.parent / "release-worktree"
        git(project, "worktree", "add", "-b", "release", str(worktree))
        release_forms = FormInputs()
        async with project_client(
            executable, worktree, release_forms
        ) as release_client:
            await replace_rule(
                release_client, release_forms, original, "Retain exports for 60 days."
            )
            await call(release_client, "get_context", {}, "60 days")
            await call(client, "get_context", {}, "30 days")
        main_version = await replace_rule(
            client, forms, original, "Retain exports for 90 days."
        )
        git(project, "add", ".ratifypoint")
        git(project, "commit", "-qm", "Main policy")
        merged = git(project, "merge", "dev", "--no-edit", check=False)
        assert "CONFLICT" in merged, merged
        await call(client, "get_context", {}, "Git merge conflict markers")
        source = f".ratifypoint/records/rule/{original}.json"
        git(project, "checkout", "--ours", "--", source)
        git(project, "add", ".ratifypoint")
        git(project, "commit", "-qm", "Keep both alternatives for explicit review")
        context = result_text(await call(client, "get_context", {}, "Conflicts with"))
        assert development in context and main_version in context
        forms.accept("approve")
        reply = await call(
            client,
            "edit_record",
            {
                "edit": {
                    "ids": [development, main_version],
                    "action": "replace",
                    "statement": "Retain exports for 45 days.",
                }
            },
            "Replaced:",
        )
        final = result_text(reply).split(" → ", 1)[1].split(".", 1)[0]
        context = result_text(await call(client, "get_context", {}, "45 days"))
        assert "Conflicts with" not in context
        git(project, "add", ".ratifypoint")
        git(project, "commit", "-qm", "Approve reconciled policy")
    async with project_client(executable, project, forms) as client:
        await call(client, "get_record", {"ids": [final], "history": True}, original)
        await call(client, "get_context", {}, "45 days")


async def concurrent_lifecycle(executable: Path, project: Path) -> None:
    make_project(project)
    first, second = HeldApproval(), HeldApproval()
    async with project_client(executable, project, first) as first_client:
        run_cli(
            executable, project, project.parent / "user", "store", "create", "generated"
        )
        original = await save_rule(
            first_client, first, "Use one approved retention policy."
        )
        async with project_client(executable, project, second) as second_client:
            first.hold = second.hold = True
            first.accept("approve")
            second.accept("approve")
            replies: list[types.CallToolResult] = []

            async def propose(client: ClientSession, days: int) -> None:
                replies.append(
                    await client.call_tool(
                        "edit_record",
                        {
                            "edit": {
                                "id": original,
                                "action": "replace",
                                "statement": f"Retain records for {days} days.",
                            }
                        },
                    )
                )

            async with anyio.create_task_group() as tasks:
                tasks.start_soon(propose, first_client, 14)
                tasks.start_soon(propose, second_client, 30)
                with anyio.fail_after(30):
                    await first.received.wait()
                    await second.received.wait()
                git(project, "config", "user.name", "Next Contributor")
                first.release.set()
                second.release.set()
            (project.parent / "concurrent-responses.json").write_text(
                json.dumps(
                    [reply.model_dump(mode="json") for reply in replies], indent=2
                ),
                encoding="utf-8",
            )
            successful = [reply for reply in replies if not reply.is_error]
            assert len(successful) == 1, [result_text(reply) for reply in replies]
            assert len(record_files(project)) == 2, (
                "A rejected edit created an orphan version"
            )
            current = result_text(successful[0]).split(" → ", 1)[1].split(".", 1)[0]
            current_file = project / ".ratifypoint/records/rule" / f"{current}.json"
            author = json.loads(current_file.read_text())["author"]
            assert author["git_name"] == "Functional Run"
            await call(first_client, "get_context", {}, current)
            first.accept("approve")
            await call(
                first_client,
                "edit_record",
                {
                    "edit": {
                        "id": current,
                        "action": "confirm",
                    }
                },
                "Confirmed:",
            )
            confirmed = json.loads(current_file.read_text())
            assert confirmed["author"] == author
            assert confirmed["state_changed"]["by"] == {
                **author,
                "git_name": "Next Contributor",
            }
    async with project_client(executable, project, first) as client:
        await call(
            client,
            "get_record",
            {"ids": [original, current], "history": True},
            "Replaced by",
        )


async def switched_approval_lifecycle(executable: Path, project: Path) -> None:
    make_project(project)
    git(project, "checkout", "-b", "main")
    forms = HeldApproval()
    async with project_client(executable, project, forms) as client:
        run_cli(
            executable, project, project.parent / "user", "store", "create", "generated"
        )
        original = await save_rule(
            client, forms, "Use the policy of the checked-out branch."
        )
        git(project, "add", ".ratifypoint")
        git(project, "commit", "-qm", "Approved main knowledge")
        git(project, "branch", "dev")
        before = record_files(project)
        forms.hold = True
        forms.accept("approve")
        replies: list[types.CallToolResult] = []

        async def propose() -> None:
            replies.append(
                await client.call_tool(
                    "save_record",
                    {
                        "store": "generated",
                        "record": {
                            **RULE,
                            "statement": "A proposal approved only for main.",
                        },
                    },
                )
            )

        async with anyio.create_task_group() as tasks:
            tasks.start_soon(propose)
            with anyio.fail_after(30):
                await forms.received.wait()
            git(project, "checkout", "dev")
            forms.release.set()
        assert replies[0].is_error, (
            "Confirmation crossed from main into dev and wrote there"
        )
        assert record_files(project) == before
        await call(client, "get_context", {}, original)
        approved_dev = await save_rule(
            client, forms, "A new proposal approved for dev."
        )
        git(project, "add", ".ratifypoint")
        git(project, "commit", "-qm", "Approved dev knowledge")
        git(project, "checkout", "main")
        context = result_text(await call(client, "get_context", {}, original))
        assert approved_dev not in context
        git(project, "merge", "dev", "--no-edit")
    async with project_client(executable, project, forms) as client:
        await call(client, "get_context", {}, approved_dev)


async def damaged_record_lifecycle(executable: Path, project: Path) -> None:
    make_project(project)
    forms = FormInputs()
    async with project_client(executable, project, forms) as client:
        run_cli(
            executable, project, project.parent / "user", "store", "create", "generated"
        )
        healthy = await save_rule(
            client, forms, "Keep healthy knowledge readable during recovery."
        )
        damaged = await save_rule(client, forms, "Recover a damaged record explicitly.")
        path = project / ".ratifypoint/records/rule" / f"{damaged}.json"
        original = path.read_bytes()
        failures = []
        for contents in (b"{", b"null", b"[]", b'{"id": "wrong"}', b"\xff"):
            path.write_bytes(contents)
            reply = await client.call_tool("get_context", {})
            text = result_text(reply)
            if reply.is_error or healthy not in text or "Tell the user:" not in text:
                failures.append({"contents": repr(contents), "response": text})
            path.write_bytes(original)
        settings = project / ".ratifypoint/settings.json"
        original_settings = settings.read_bytes()
        settings.write_bytes(b"\xff")
        reply = await client.call_tool("get_context", {})
        text = result_text(reply)
        if not reply.is_error or str(settings) not in text:
            failures.append({"contents": "settings: invalid UTF-8", "response": text})
        settings.write_bytes(original_settings)
        (project.parent / "damaged-responses.json").write_text(
            json.dumps(failures, indent=2), encoding="utf-8"
        )
        legacy = json.loads(original)
        legacy["author"] = {"name": "Earlier Contributor", "email": ""}
        legacy["state_changed"] = {
            "by": {"name": "Earlier Reviewer"},
            "at": legacy["created_at"],
            "confirmation": "elicitation",
        }
        path.write_text(json.dumps(legacy), encoding="utf-8")
        await call(client, "get_context", {}, damaged)
        forms.accept("approve")
        await call(
            client,
            "edit_record",
            {"edit": {"id": damaged, "action": "confirm"}},
            "Confirmed:",
        )
        final = await replace_rule(
            client, forms, damaged, "The recovered record is approved again."
        )
        previous = json.loads(path.read_text())
        assert previous["author"] == legacy["author"]
        assert previous["state_changed"]["by"] == json.loads(original)["author"]
    async with project_client(executable, project, forms) as client:
        history = await call(
            client,
            "get_record",
            {"ids": [healthy, final], "history": True},
            "recovered",
        )
        assert f"Earlier Contributor [{damaged}]" in result_text(history)
        assert f"Functional Run [{final}]" in result_text(history)
    assert not failures, failures


def stop_after_new_version(
    process_project: Path, record_project: Path, before: set[Path], killed: Event
) -> None:
    """Interrupt our actual MCP process after a version first reaches disk."""
    processes = []
    for process in Path("/proc").iterdir():
        if not process.name.isdecimal():
            continue
        try:
            working_directory = (process / "cwd").resolve(strict=True)
            command = (process / "cmdline").read_bytes().split(b"\0")
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue
        if (
            working_directory == process_project
            and b"mcp" in command
            and b"serve" in command
        ):
            processes.append(int(process.name))
    assert len(processes) == 1, processes
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if set(record_project.glob(".ratifypoint/records/*/*.json")) - before:
            os.kill(processes[0], signal.SIGSTOP)
            try:
                snapshot = {
                    path.name: json.loads(path.read_text())
                    for path in record_project.glob(".ratifypoint/records/*/*.json")
                }
                (record_project.parent / "crash-snapshot.json").write_text(
                    json.dumps(snapshot, indent=2), encoding="utf-8"
                )
            finally:
                os.kill(processes[0], signal.SIGKILL)
                killed.set()
            return
        time.sleep(0.0001)
    raise TimeoutError("The approved replacement did not publish a new version")


async def interrupted_write_lifecycle(executable: Path, project: Path) -> None:
    make_project(project)
    forms = HeldApproval()
    killed = Event()
    original = ""
    try:
        async with project_client(executable, project, forms) as client:
            run_cli(
                executable,
                project,
                project.parent / "user",
                "store",
                "create",
                "generated",
            )
            predecessors = await save_retention_policies(client, forms)
            original = predecessors[0]
            git(project, "add", ".ratifypoint")
            git(project, "commit", "-qm", "Approved policy before interruption")
            before = set(project.glob(".ratifypoint/records/*/*.json"))

            async def interrupt() -> None:
                await anyio.to_thread.run_sync(
                    stop_after_new_version, project, project, before, killed
                )

            async with anyio.create_task_group() as tasks:
                tasks.start_soon(interrupt)
                forms.accept("approve")
                await call(
                    client,
                    "edit_record",
                    {
                        "edit": {
                            "ids": predecessors,
                            "action": "replace",
                            "statement": "Retain exports for 14 days.",
                            "scopes": ["./"],
                        }
                    },
                    "Replaced:",
                )
    except Exception:
        if not killed.is_set():
            raise
        (project.parent / "interrupted-client.txt").write_text(
            traceback.format_exc(), encoding="utf-8"
        )
    assert killed.is_set(), "The scenario did not interrupt the actual server"
    journal = project / ".ratifypoint/.pending-write.json"
    assert journal.exists(), "The interruption missed the multi-file publication"
    branch = git(project, "branch", "--show-current").strip()
    git(project, "checkout", "-b", "after-interruption")
    async with project_client(executable, project, forms) as client:
        await call(client, "get_context", {}, "original checkout")
        git(project, "checkout", branch)
        successor_path = next(
            path
            for path in project.glob(".ratifypoint/records/*/*.json")
            if path not in before
        )
        approved_bytes = successor_path.read_bytes()
        external_edit = json.loads(approved_bytes)
        external_edit["statement"] = "An external edit after the interruption."
        successor_path.write_text(json.dumps(external_edit), encoding="utf-8")
        await call(client, "get_context", {}, "changed outside")
        assert successor_path.read_text() == json.dumps(external_edit)
        successor_path.write_bytes(approved_bytes)
        context = result_text(await call(client, "get_context", {}, "14 days"))
        assert "30 days" not in context, (
            "After interruption both the predecessor and its approved replacement "
            "are delivered as current knowledge"
        )
        await call(
            client,
            "get_record",
            {"ids": [successor_path.stem], "history": True},
            original,
        )
    assert not journal.exists(), "Recovery left a pending approved write"


async def local_worktree_recovery(executable: Path, project: Path) -> None:
    make_project(project)
    forms = FormInputs()
    async with project_client(executable, project, forms) as client:
        run_cli(
            executable,
            project,
            project.parent / "user",
            "store",
            "create",
            "generated",
            "--applies-to",
            "*",
        )
        predecessors = await save_retention_policies(client, forms)
        original = predecessors[0]
    git(project, "commit", "--allow-empty", "-qm", "Start local worktree lifecycle")
    worktree = project.parent / "worker"
    git(project, "worktree", "add", "-b", "worker", str(worktree))
    before = set(project.glob(".ratifypoint/records/*/*.json"))
    killed = Event()
    try:
        async with project_client(executable, worktree, forms) as client:
            await call(client, "get_context", {}, original)

            async def interrupt() -> None:
                await anyio.to_thread.run_sync(
                    stop_after_new_version, worktree, project, before, killed
                )

            async with anyio.create_task_group() as tasks:
                tasks.start_soon(interrupt)
                forms.accept("approve")
                await call(
                    client,
                    "edit_record",
                    {
                        "edit": {
                            "ids": predecessors,
                            "action": "replace",
                            "statement": "Retain exports for 14 days.",
                            "scopes": ["./"],
                        }
                    },
                    "Replaced:",
                )
    except Exception:
        if not killed.is_set():
            raise
        (project.parent / "interrupted-client.txt").write_text(
            traceback.format_exc(), encoding="utf-8"
        )
    assert killed.is_set()
    journal = project / ".ratifypoint/.pending-write.json"
    assert journal.exists(), "The interruption missed the multi-file publication"
    async with project_client(executable, project, forms) as client:
        context = result_text(await call(client, "get_context", {}, "14 days"))
        assert "30 days" not in context
        await call(
            client, "get_record", {"ids": [original], "history": True}, "Replaced by"
        )
    assert not journal.exists()
    async with project_client(executable, worktree, forms) as client:
        await call(client, "get_context", {}, "14 days")


async def run(executable: Path, workspace: Path) -> None:
    workspace.mkdir(parents=True, exist_ok=False)
    core = workspace / "core"
    core.mkdir()
    cases: list[tuple[str, Callable[[Path, Path], Awaitable[None]]]] = [
        ("branches", branch_lifecycle),
        ("concurrent", concurrent_lifecycle),
        ("switched-approval", switched_approval_lifecycle),
        ("damaged-record", damaged_record_lifecycle),
        ("interrupted-write", interrupted_write_lifecycle),
        ("local-worktree-recovery", local_worktree_recovery),
    ]
    await core_run(executable, core)
    await store_run(executable, workspace / "stores")
    outcomes: list[dict[str, object]] = []
    for name, scenario in cases:
        folder = workspace / name
        folder.mkdir()
        try:
            await scenario(executable, folder / "project")
        except Exception:
            failure = traceback.format_exc()
            (folder / "failure.txt").write_text(failure, encoding="utf-8")
            outcomes.append({"scenario": name, "passed": False, "failure": failure})
            print(
                f"Complete workflow {name}: FAILED; {folder / 'failure.txt'}",
                flush=True,
            )
        else:
            outcomes.append({"scenario": name, "passed": True})
            print(f"Complete workflow {name}: passed", flush=True)
        (workspace / "results.json").write_text(
            json.dumps(outcomes, indent=2), encoding="utf-8"
        )
    if any(not outcome["passed"] for outcome in outcomes):
        raise SystemExit(
            "Reliability run failed; inspect results.json and full workflow artifacts"
        )
    print("All complete reliability workflows passed", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--executable", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    args = parser.parse_args()
    anyio.run(run, args.executable.absolute(), args.workspace.resolve())


if __name__ == "__main__":
    main()
