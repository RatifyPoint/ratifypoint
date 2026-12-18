"""Local source bindings and the MCP server's indexing lifetime."""

import re
from collections.abc import Iterator
from pathlib import Path
from threading import Lock

from ..logging import LogCollector
from ..model.form import Record
from ..model.json import JSONValue
from ..request import CommandError
from ..request.context import RequestContext
from ..request.parameters import ArchiveParams, SearchRecordsParams
from ..services.search import Monitor, RecordSource, Source
from ..storage.files import read_record
from ..storage.project import (
    DEFAULT,
    NAME,
    SETTINGS,
    Project,
    SettingsError,
    Store,
    read_settings,
    write_json,
)
from ..storage.settings import UserSettings
from ..storage.workspace import Workspace


def bindings(settings: dict[str, JSONValue], store: str) -> dict[str, JSONValue]:
    configured = settings.get("archive_sources", {})
    if not isinstance(configured, dict):
        raise SettingsError("archive_sources must map store names to local folders")
    paths = configured.get(store, {})
    if not isinstance(paths, dict):
        raise SettingsError(f"archive_sources.{store} must map source names to paths")
    for alias, location in paths.items():
        if (
            not re.fullmatch(NAME, alias)
            or alias == "archive"
            or not isinstance(location, str)
            or not Path(location).is_absolute()
        ):
            raise SettingsError(f"Invalid archive binding {store}/{alias}")
    return paths


def record_source(user: UserSettings, store: Store) -> RecordSource:
    """Only validated records are supplied to the local indexer."""

    def read(path: Path) -> Record | None:
        # Workspace reads report damaged files. The index must drop their postings.
        record, _ = read_record(store, path)
        return record

    return RecordSource.bind(store.name, store.records, user.indexes, read)


def sources(
    user: UserSettings, settings: dict[str, JSONValue], store: Store
) -> Iterator[Source]:
    cache_root = user.indexes
    root = store.archive
    if root.exists() or root.is_symlink():
        yield Source.bind(store.name, "archive", root, cache_root)
    for alias, path in bindings(settings, store.name).items():
        directory = Path(str(path))
        if cache_root.is_relative_to(directory) or directory.is_relative_to(cache_root):
            raise SettingsError(f"Source {alias} overlaps the local index directory")
        yield Source.bind(store.name, alias, directory, cache_root)


def visible_sources(user: UserSettings, workspace: Workspace) -> list[Source]:
    settings = user.load()
    return [
        source
        for store in workspace.stores.values()
        for source in sources(user, settings, store)
    ]


def configure_archive(ctx: RequestContext[ArchiveParams], log: LogCollector) -> str:
    """Change a single user-local binding. The source is never written to."""
    params = ctx.params
    store = ctx.store(params.store or DEFAULT)
    alias = params.alias
    if not alias and params.path:
        alias = re.sub(r"[^\w.-]+", "-", params.path.name).strip(".-")
    if not re.fullmatch(NAME, alias) or alias == "archive":
        raise CommandError(
            f"Invalid or reserved archive source name {alias!r}. "
            "Choose an alias other than 'archive' with --name."
        )
    user = ctx.user
    with user.locked():
        settings = read_settings(user.settings)
        entries = bindings(settings, store.name)
        if params.path is None:
            if alias not in entries:
                raise CommandError(f"Unknown archive source {store.name}/{alias}.")
            del entries[alias]
            action = "Disconnected"
        else:
            root = params.path
            if not root.is_dir() or root.is_symlink():
                raise CommandError(f"Select an existing, non-symlink folder: {root}")
            root = root.resolve(strict=True)
            if alias in entries and entries[alias] != str(root):
                raise CommandError(
                    f"Source {alias} already exists. Disconnect it first."
                )
            if (
                any(k != alias and p == str(root) for k, p in entries.items())
                or root == store.archive
            ):
                raise CommandError(f"Folder already connected to {store.name}: {root}")
            entries[alias] = str(root)
            action = "Connected"
        configured = settings.setdefault("archive_sources", {})
        assert isinstance(configured, dict)
        configured[store.name] = entries
        list(sources(user, settings, store))
        write_json(user.settings, settings)
    log.result(action.lower())
    return f"{action} archive source {store.name}/{alias}."


class ArchiveSession:
    """Observe connected stores and additional checkouts encountered by this server."""

    def __init__(self, start: Path, home: Path) -> None:
        self.user = UserSettings.for_home(home)
        self.roots = {start}
        self.lock = Lock()
        self.monitor = Monitor(self.resolve)

    def start(self) -> None:
        self.monitor.start()

    def close(self) -> None:
        self.monitor.close()

    def observe(self, ctx: RequestContext[object]) -> None:
        workspace = ctx.workspace
        if workspace.project.embedded:
            with self.lock:
                self.roots.add(workspace.project.root)
        # Background index health must not change record delivery.
        if not isinstance(ctx.params, SearchRecordsParams):
            return
        if self.monitor.problem:
            workspace.problems.append(self.monitor.problem)
        if self.monitor.has_errors():
            selected: list[Source | RecordSource] = []
            if ctx.params.includes_records:
                selected.extend(
                    record_source(self.user, store)
                    for store in workspace.stores.values()
                )
            if ctx.params.includes_archive:
                selected.extend(visible_sources(self.user, workspace))
            for source in selected:
                if error := self.monitor.error(source):
                    workspace.problems.append(f"{source.store}/{source.alias}: {error}")

    def resolve(self) -> Iterator[Source | RecordSource]:
        settings = (
            read_settings(self.user.settings) if self.user.settings.is_file() else {}
        )
        registered = self.user.connections(settings)
        with self.lock:
            roots = tuple(self.roots)
        stores = {
            conn.directory: name for name, conn in registered.items() if conn.connected
        }
        # A bad descriptor is reported by Workspace on the affected requests.
        # It must not stop reconciliation of other stores.
        for root in roots:
            try:
                embedded = Project.discover(root).embedded
            except SettingsError:
                continue
            if embedded and (
                embedded.name not in registered or registered[embedded.name].connected
            ):
                stores[embedded.directory] = embedded.name
        for path, name in stores.items():
            if not (path / SETTINGS).is_file():
                continue
            try:
                store = Store.read(path)
                if store.name == name:
                    yield record_source(self.user, store)
                    yield from sources(self.user, settings, store)
            except SettingsError:
                # Requests validate the same bindings before using this source.
                continue
