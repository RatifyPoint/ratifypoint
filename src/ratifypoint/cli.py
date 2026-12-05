"""The `ratifypoint` command. Each command imports only what it needs: a hook
must start fast and never loads the MCP SDK."""

import argparse
import sys
from datetime import date, timedelta
from pathlib import Path

from .integrations import CLIENTS, InstallError, install, uninstall

# How far back `report` reads session logs by default.
REPORT_DAYS = 7


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ratifypoint")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("install", "uninstall"):
        commands.add_parser(name).add_argument("client", choices=CLIENTS)
    commands.add_parser("status")
    commands.add_parser("show").add_argument("paths", nargs="*")
    week_ago = date.today() - timedelta(days=REPORT_DAYS)
    commands.add_parser("report").add_argument(
        "--since", type=date.fromisoformat, default=week_ago, metavar="YYYY-MM-DD"
    )
    mcp = commands.add_parser("mcp").add_subparsers(dest="action", required=True)
    mcp.add_parser("serve")
    hook = commands.add_parser("hook")
    hook.add_argument("event", choices=("session-start",))
    hook.add_argument("client", choices=CLIENTS)
    arguments = parser.parse_args(argv)
    home = Path.home()
    start = Path.cwd()
    if arguments.command == "hook":
        from .hooks import session_start

        # The client's JSON in, the hook's JSON out; silent on any problem.
        output = session_start(sys.stdin.read(), arguments.client, home)
        if output:
            print(output)
        return 0
    if arguments.command == "mcp":
        import anyio

        from .adapter import serve

        anyio.run(serve, start, home)
        return 0
    if arguments.command == "status":
        from .status import status

        text, code = status(start, home)
        print(text, end="")
        return code
    if arguments.command == "show":
        from .show import show

        text, code = show(start, home, arguments.paths)
        print(text, end="")
        return code
    if arguments.command == "report":
        from .report import report

        text, code = report(start, home, arguments.since.isoformat())
        print(text, end="")
        return code
    run = install
    if arguments.command == "uninstall":
        run = uninstall
    try:
        print(run(arguments.client, home))
    except InstallError as error:
        print(error, file=sys.stderr)
        return 1
    return 0
