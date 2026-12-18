"""Parse terminal commands and render application responses."""

import argparse
import json
import sys
from pathlib import Path

from .. import application
from ..model.json import json_value
from ..request import CommandError
from ..request.parameters import (
    ArchiveParams,
    ConnectStoreParams,
    CreateStoreParams,
    DisconnectStoreParams,
    ExtractionParams,
    GetContextParams,
    IntegrationParams,
    StoreOptions,
    UpdateStoreParams,
)
from ..request.pipeline import EXPECTED_ERRORS, RequestPipeline
from . import hooks


def _store_parser(parser: argparse.ArgumentParser) -> None:
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser(
        "list", help="List known stores and their status in this directory"
    )
    create = actions.add_parser("create", help="Create and connect a store")
    create.add_argument(
        "name",
        nargs="?",
        help="Defaults to the project folder name for an embedded store",
    )
    create.add_argument(
        "--path",
        type=Path,
        help="Standalone store directory (default: the project's .ratifypoint/)",
    )
    create.add_argument(
        "--project", help="Portable name for an embedded store's project, e.g. acme/API"
    )
    connect = actions.add_parser("connect", help="Connect an existing or moved store")
    connect.add_argument(
        "path", type=Path, help="Directory containing the store's settings.json"
    )
    update = actions.add_parser("update", help="Change settings of a connected store")
    update.add_argument("name")
    for command in (create, update):
        command.add_argument("--language", help="Language for new records")
        command.add_argument(
            "--applies-to",
            nargs="*",
            metavar="SELECTOR",
            help="Replace project selectors. Quote wildcards. Omit values to clear.",
        )
    disconnect = actions.add_parser(
        "disconnect", help="Disconnect a store locally and keep its files"
    )
    disconnect.add_argument("name")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ratifypoint")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("install", "uninstall"):
        commands.add_parser(name).add_argument("client", choices=application.CLIENTS)
    sources = commands.add_parser(
        "archive", help="Manage local archive sources"
    ).add_subparsers(dest="action", required=True)
    extract = sources.add_parser(
        "extract", help="Read one extraction request as JSON on stdin"
    )
    extract.add_argument("--store", required=True)
    attach = sources.add_parser("connect")
    attach.add_argument("path", type=Path)
    attach.add_argument("--name", help="Stable local name, defaults to the folder name")
    detach = sources.add_parser("disconnect")
    detach.add_argument("name")
    for action in (attach, detach):
        action.add_argument("--store", required=True)
    _store_parser(commands.add_parser("store", help="Manage local store connections"))
    commands.add_parser(
        "get_context", help="Get start context or scoped knowledge for project paths"
    ).add_argument("paths", nargs="*")
    mcp = commands.add_parser("mcp").add_subparsers(dest="action", required=True)
    mcp.add_parser("serve")
    hook = commands.add_parser("hook")
    hook.add_argument("event", choices=("session-start",))
    hook.add_argument("client", choices=application.CLIENTS)
    return parser


def run(argv: list[str]) -> int:
    """Handle one terminal invocation, including a hook dispatched by the launcher."""
    hook = argv[:1] == ["hook"]
    try:
        with RequestPipeline("hook" if hook else "cli") as call:
            call.log.parameters(argument_count=len(argv))
            args = _parser().parse_args(argv)
            if args.command == "hook":
                call.log.client = args.client
                print(hooks.session_start(call, sys.stdin))
            elif args.command == "get_context":
                call.log.operation = application.get_context.__name__
                delivery = call.run(
                    application.get_context, GetContextParams(tuple(args.paths))
                )
                print(delivery.text.rstrip("\n"))
            elif args.command == "archive" and args.action == "extract":
                try:
                    request = json_value(json.load(sys.stdin), "request")
                except ValueError as exc:
                    raise CommandError(f"Invalid extraction request: {exc}") from exc
                if not isinstance(request, dict):
                    raise CommandError("Expected an extraction request object.")
                reply = call.run(
                    application.extract_archive,
                    ExtractionParams(request, store=args.store),
                )
                print(json.dumps(reply, ensure_ascii=False))
            elif args.command == "archive":
                path = (
                    args.path.expanduser().absolute()
                    if args.action == "connect"
                    else None
                )
                alias = args.name or ""
                print(
                    call.run(
                        application.configure_archive,
                        ArchiveParams(alias, path, store=args.store),
                    )
                )
            elif args.command == "store":
                print(_store_command(call, args))
            elif args.command in ("install", "uninstall"):
                call.log.client = args.client
                operation = (
                    application.install
                    if args.command == "install"
                    else application.uninstall
                )
                print(call.run(operation, IntegrationParams(args.client)))
            else:
                raise AssertionError(f"Unhandled command {args.command}")
    except Exception as error:
        if hook:
            print(hooks.failure(error))
        elif isinstance(error, EXPECTED_ERRORS):
            print(error, file=sys.stderr)
            return 1
        else:
            raise
    return 0


def _store_command(call: RequestPipeline, args: argparse.Namespace) -> str:
    if args.action == "list":
        inventory = call.run(application.list_stores, None)
        return json.dumps(inventory, ensure_ascii=False, indent=2)
    if args.action == "connect":
        return call.run(
            application.connect_store,
            ConnectStoreParams(args.path.expanduser().resolve()),
        )
    if args.action == "disconnect":
        return call.run(application.disconnect_store, DisconnectStoreParams(args.name))
    options = StoreOptions(
        args.language, None if args.applies_to is None else tuple(args.applies_to)
    )
    if args.action == "create":
        directory = args.path.expanduser().resolve() if args.path is not None else None
        return call.run(
            application.create_store,
            CreateStoreParams(args.name, directory, args.project, options),
        )
    return call.run(application.update_store, UpdateStoreParams(args.name, options))
