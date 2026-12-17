"""Manage store descriptors and their per-user connections from the local CLI."""

import re
from pathlib import Path

from ..logging import LogCollector
from ..model.json import JSONValue
from ..request import CommandError
from ..request.context import RequestContext
from ..request.parameters import (
    ConnectStoreParams,
    CreateStoreParams,
    DisconnectStoreParams,
    UpdateStoreParams,
)
from ..storage.project import (
    DEFAULT,
    FOLDER,
    NAME,
    PROJECT_NAME,
    SETTINGS,
    Store,
    directory_lock,
    read_settings,
    write_json,
)
from ..storage.settings import StoreConnection, UserSettings
from .archive import bindings


def list_stores(ctx: RequestContext[None], log: LogCollector) -> dict[str, object]:
    """Return the local inventory and activation in this directory."""
    log.bind(known_stores=len(ctx.workspace.connections))
    settings = ctx.user.load()
    stores = []
    for name, connection in ctx.workspace.connections.items():
        active = ctx.workspace.stores.get(name)
        stores.append(
            {
                "store": name,
                "path": str(connection.directory),
                "connected": connection.connected,
                "active": active is not None,
                "archive_sources": bindings(settings, name),
                **(
                    {"active_path": str(active.directory)}
                    if active and active.directory != connection.directory
                    else {}
                ),
            }
        )
    return {
        "project": ctx.workspace.project.name or str(ctx.workspace.project.root),
        "stores": stores,
        "problems": ctx.workspace.problems,
    }


def connect_store(ctx: RequestContext[ConnectStoreParams], log: LogCollector) -> str:
    """Register a descriptor or reconnect a moved store."""
    directory = ctx.params.path
    store = Store.read(directory)
    if store.name == DEFAULT or directory == ctx.user.personal:
        raise CommandError("The personal default store is built in.")
    known = ctx.workspace.connections.get(store.name)
    desired = StoreConnection(directory)
    if known == desired:
        log.result("unchanged")
        return f"Already connected: {store.name} at {directory}."
    with (
        ctx.user.changing_connection(store.name, known, desired),
        directory_lock(directory),
    ):
        if Store.read(directory) != store:
            raise CommandError(
                f"Store descriptor changed before the update: {directory}"
            )
    log.result("connected")
    return f"Connected {store.name} at {directory}."


def disconnect_store(
    ctx: RequestContext[DisconnectStoreParams], log: LogCollector
) -> str:
    """Disable a local connection while keeping its records."""
    name = ctx.params.name
    if name == DEFAULT:
        raise CommandError("The personal default store is always connected.")
    known = ctx.workspace.connections.get(name)
    if known is None:
        raise CommandError(f"Unknown store {name!r}.")
    if not known.connected:
        log.result("unchanged")
        return f"Already disconnected: {name}. Files: {known.directory}."
    with ctx.user.changing_connection(
        name, known, StoreConnection(known.directory, connected=False)
    ):
        log.result("disconnected")
        return f"Disconnected {name}. Files: {known.directory}."


def create_store(ctx: RequestContext[CreateStoreParams], log: LogCollector) -> str:
    """Create an embedded or standalone store and connect it locally."""
    name, path, project_name = ctx.params.name, ctx.params.path, ctx.params.project
    fields = ctx.params.options.fields()
    log.parameters(
        explicit_path=path is not None, explicit_project=project_name is not None
    )
    directory = path if path is not None else ctx.workspace.project.root / FOLDER
    embedded = directory.name == FOLDER
    folder_name = (
        re.sub(r"[^\w.-]+", "-", directory.parent.name).strip(".-") or "project"
    )
    if name is None:
        if not embedded:
            raise CommandError("store create: provide a name for a standalone store.")
        name = folder_name
    if name == DEFAULT or not re.fullmatch(NAME, name):
        raise CommandError(f"store create: invalid or reserved store name {name!r}")
    if project_name is not None and not embedded:
        raise CommandError("--project requires an embedded store.")
    known = ctx.workspace.connections.get(name)
    desired = StoreConnection(directory)
    if known is not None and known != desired:
        raise CommandError(
            f"Store {name!r} is already known at {known.directory}. "
            "Use connect or update."
        )
    if directory == ctx.user.personal:
        raise CommandError(f"{directory} is the personal store.")
    manifest = directory / SETTINGS
    original = read_settings(manifest) if manifest.exists() else None
    if original is not None and (
        not embedded or "store" in original or "project" not in original
    ):
        raise CommandError(
            f"{manifest} already exists. Use connect for an existing store."
        )
    settings = dict(original or {})
    if embedded:
        declared = settings.get("project")
        if (
            project_name is not None
            and declared is not None
            and project_name != declared
        ):
            raise CommandError(f"{manifest} already declares project {declared!r}.")
        marker = declared if declared is not None else project_name or folder_name
        if not isinstance(marker, str) or not re.fullmatch(PROJECT_NAME, marker):
            raise CommandError(f"{manifest}: invalid portable project name {marker!r}")
        settings["project"] = marker
    settings.update(store=name, **fields)
    return _configure(ctx.user, log, directory, original, settings, known, desired)


def update_store(ctx: RequestContext[UpdateStoreParams], log: LogCollector) -> str:
    """Change only the supplied settings of a connected store."""
    name = ctx.params.name
    fields = ctx.params.options.fields()
    log.parameters(language="language" in fields, selectors="applies_to" in fields)
    if not fields:
        raise CommandError("store update: supply --language or --applies-to")
    if name == DEFAULT and "applies_to" in fields:
        raise CommandError("The personal store uses exclude_paths in user settings.")
    known = ctx.workspace.connections.get(name)
    if known is None or not known.connected:
        raise CommandError(
            f"Store {name!r} is not connected. Connect its directory first."
        )
    active = ctx.workspace.stores.get(name)
    directory = active.directory if active else known.directory
    original = read_settings(directory / SETTINGS)
    if original.get("store") != name:
        raise CommandError(f"Expected store {name!r} at {directory}")
    return _configure(
        ctx.user, log, directory, original, {**original, **fields}, known, known
    )


def _configure(
    user: UserSettings,
    log: LogCollector,
    directory: Path,
    original: dict[str, JSONValue] | None,
    settings: dict[str, JSONValue],
    previous: StoreConnection | None,
    desired: StoreConnection,
) -> str:
    store = Store.from_descriptor(directory, settings)
    manifest = directory / SETTINGS
    if original == settings:
        log.result("unchanged")
        return f"Already configured: {manifest}."
    with user.changing_connection(store.name, previous, desired):
        creating = original is None or "store" not in original
        if creating:
            directory.mkdir(parents=True, exist_ok=True)
        with directory_lock(directory):
            if (read_settings(manifest) if manifest.exists() else None) != original:
                raise CommandError(f"Settings changed before the update: {manifest}")
            if creating:
                store.records.mkdir(exist_ok=True)
                store.archive.mkdir(exist_ok=True)
            write_json(manifest, settings)
    log.result("configured")
    return f"Configured {manifest}."
