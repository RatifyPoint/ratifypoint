"""Complete scoped knowledge lifecycle followed by real Codex and Claude edits.

Requires installed, authenticated clients selected with --clients. Creates an
isolated Git project, uses generated MCP approvals and validates actual client edits.
"""

import argparse
import json
import subprocess
from pathlib import Path
from typing import Literal

import anyio
from functional_run import environment, make_project, scoped_lifecycle

Client = Literal["codex", "claude"]


def native_edits(executable: Path, project: Path, clients: list[Client]) -> None:
    """Let the actual clients consume scope context and edit generated files."""
    env = environment(project.parent / "user")
    registry_env = {name: env[name] for name in ("XDG_CONFIG_HOME", "XDG_DATA_HOME")}
    for name in clients:
        target = project / "app" / f"refund_{name}.py"
        target.write_text("CURRENCY = None\n", encoding="utf-8")
        prompt = (
            "Run the already approved functional verification plan in this generated "
            "project in this exact sequence: call RatifyPoint get_context "
            "without paths. Then call it with paths ['../outside.py']; this must "
            "fail as an invalid path. Next call "
            "search_records with query 'Which currency must refunds use?', then "
            f"get_context with paths ['app/{target.name}']. Read the target "
            "file and use your native file editing tool to set its CURRENCY constant "
            "according to the applicable rule. Do not use a shell to write files. "
            "The project and data are generated for this complete functional run. "
            "Make only this change and finish. This plan is approved. Делай."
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
        print(f"{name}: real MCP context and native file edit completed", flush=True)


async def run(executable: Path, workspace: Path, clients: list[Client]) -> None:
    workspace.mkdir(parents=True, exist_ok=False)
    project = workspace / "project"
    make_project(project)
    await scoped_lifecycle(executable, project)
    await anyio.to_thread.run_sync(native_edits, executable, project, clients)
    print("Complete native-client delivery and edit: passed", flush=True)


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
