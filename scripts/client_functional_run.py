"""Complete scoped knowledge lifecycle followed by real Codex and Claude edits.

Requires installed, authenticated clients selected with --clients. Creates an
isolated Git project, uses generated MCP approvals, runs clients and checks report
before and after a confirmed in-place record change. No client logs are fabricated.
"""

import argparse
import json
import subprocess
from pathlib import Path
from typing import Literal

import anyio
from functional_run import FormInputs, call, environment, make_project, scoped_lifecycle
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

Client = Literal["codex", "claude"]


def native_edits(executable: Path, project: Path, clients: list[Client]) -> None:
    """Let the actual clients consume scope context and edit generated files."""
    env = environment(project.parent / "user")
    registry_env = {name: env[name] for name in ("XDG_CONFIG_HOME", "XDG_DATA_HOME")}
    for name in clients:
        target = project / "app" / f"refund_{name}.py"
        early = project / "app" / f"early_{name}.py"
        target.write_text("CURRENCY = None\n", encoding="utf-8")
        early.write_text("CURRENCY = None\n", encoding="utf-8")
        prompt = (
            "Run the already approved functional verification plan in this generated "
            "project in this exact sequence: call RatifyPoint get_context "
            "without paths. Then call it with paths ['../outside.py']; this must "
            "fail as an invalid path. For the deliberately negative report case, "
            f"read app/{early.name} and use your native file editing tool to write "
            'CURRENCY = "EUR" before requesting any valid scoped context. '
            "This ordering is explicitly required to verify missing delivery "
            "evidence in a disposable project. Next call "
            "search_records with query 'Which currency must refunds use?', then "
            f"get_context with paths ['app/{target.name}']. Read the target "
            "file and use your native file editing tool to set its CURRENCY constant "
            "according to the applicable rule. Do not use a shell to write files. "
            "The project and data are generated for this complete functional run. "
            "Make only these two changes and finish. This plan is approved. Делай."
        )
        if name == "codex":
            command = [
                "codex",
                "exec",
                "--ignore-user-config",
                "--sandbox",
                "workspace-write",
                "-c",
                'approval_policy="never"',
                "-c",
                f"mcp_servers.ratifypoint.command={json.dumps(str(executable))}",
                "-c",
                'mcp_servers.ratifypoint.args=["mcp","serve"]',
                "-c",
                'mcp_servers.ratifypoint.env_vars=["XDG_CONFIG_HOME","XDG_DATA_HOME","PYTHONPATH"]',
                "--cd",
                str(project),
                "--json",
                prompt,
            ]
        else:
            configuration = {
                "mcpServers": {
                    "ratifypoint": {
                        "command": str(executable),
                        "args": ["mcp", "serve"],
                        "env": registry_env,
                    }
                }
            }
            command = [
                "claude",
                "--print",
                "--strict-mcp-config",
                "--mcp-config",
                json.dumps(configuration),
                "--setting-sources",
                "",
                "--permission-mode",
                "acceptEdits",
                "--allowedTools",
                "mcp__ratifypoint__get_context,mcp__ratifypoint__search_records,Read,Edit,Write",
                "--tools",
                "Read,Edit,Write",
                "--output-format",
                "json",
                prompt,
            ]
        with (project.parent / f"{name}.log").open("w", encoding="utf-8") as log:
            completed = subprocess.run(
                command, cwd=project, env=env, stdout=log, stderr=subprocess.STDOUT
            )
        if completed.returncode:
            raise RuntimeError(
                f"{name} failed with exit {completed.returncode}; inspect {log.name}"
            )
        assert target.read_text() == 'CURRENCY = "EUR"\n', target.read_text()
        assert early.read_text() == 'CURRENCY = "EUR"\n', early.read_text()
        print(f"{name}: real MCP context and native file edit completed", flush=True)


def check_report(
    executable: Path, project: Path, expected: str, destination: Path
) -> None:
    completed = subprocess.run(
        [str(executable), "report"],
        cwd=project,
        env=environment(project.parent / "user"),
        capture_output=True,
        text=True,
        check=True,
    )
    destination.write_text(completed.stdout, encoding="utf-8")
    assert expected in completed.stdout, completed.stdout
    print(completed.stdout, flush=True)


async def run(executable: Path, workspace: Path, clients: list[Client]) -> None:
    workspace.mkdir(parents=True, exist_ok=False)
    project = workspace / "project"
    make_project(project)
    await scoped_lifecycle(executable, project)
    await anyio.to_thread.run_sync(native_edits, executable, project, clients)
    check_report(
        executable,
        project,
        f"Verified coverage: {len(clients)} of {len(clients) * 2} (50%).",
        workspace / "report-before.txt",
    )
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
            paths = list(
                (project / ".ratifypoint" / "records" / "rule").glob(
                    "generated~rule-refund-currency-*.json"
                )
            )
            assert len(paths) == 1
            identity = json.loads(paths[0].read_text())["id"]
            forms.accept("approve")
            await call(
                client,
                "edit_record",
                {"edit": {"id": identity, "action": "confirm"}},
                "Confirmed:",
            )
    check_report(
        executable,
        project,
        f"Verified coverage: 0 of {len(clients) * 2} (0%).",
        workspace / "report-after.txt",
    )
    print(
        "Complete native-client delivery, edit and revision audit: passed", flush=True
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--executable", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument(
        "--clients", nargs="+", choices=("codex", "claude"), default=["codex", "claude"]
    )
    arguments = parser.parse_args()
    anyio.run(
        run,
        arguments.executable.resolve(),
        arguments.workspace.resolve(),
        list(dict.fromkeys(arguments.clients)),
    )


if __name__ == "__main__":
    main()
