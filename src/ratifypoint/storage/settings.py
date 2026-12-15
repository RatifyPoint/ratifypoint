"""Per-user XDG configuration and store registration."""

import getpass
import os
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from filelock import FileLock

from ..model.json import JSONValue
from .project import (
    DEFAULT,
    NAME,
    SETTINGS,
    SettingsError,
    Store,
    read_settings,
    write_json,
)


@dataclass(frozen=True)
class StoreConnection:
    directory: Path
    connected: bool = True


@dataclass(frozen=True)
class PersonalScope:
    """Local directory trees in which the personal store does not participate."""

    excluded_paths: tuple[Path, ...]

    def includes(self, path: Path) -> bool:
        return not any(
            path.is_relative_to(directory) for directory in self.excluded_paths
        )


@dataclass(frozen=True)
class UserSettings:
    """XDG configuration and the user's built-in store."""

    settings: Path
    data: Path

    @classmethod
    def for_home(cls, home: Path) -> "UserSettings":
        def xdg(variable: str, fallback: Path) -> Path:
            configured = Path(os.environ.get(variable, ""))
            return configured if configured.is_absolute() else fallback

        return cls(
            xdg("XDG_CONFIG_HOME", home / ".config") / "ratifypoint" / SETTINGS,
            xdg("XDG_DATA_HOME", home / ".local/share") / "ratifypoint",
        )

    @property
    def personal(self) -> Path:
        return self.data / DEFAULT

    @contextmanager
    def locked(self) -> Iterator[None]:
        self.settings.parent.mkdir(parents=True, exist_ok=True)
        with FileLock(self.settings.with_suffix(".lock"), is_singleton=True):
            yield

    def install(self) -> None:
        with self.locked():
            if not self.settings.exists():
                write_json(
                    self.settings,
                    {
                        "stores": {},
                        "exclude_paths": [],
                        "author": getpass.getuser(),
                    },
                )
            if not (self.personal / SETTINGS).exists():
                write_json(self.personal / SETTINGS, {"store": DEFAULT})
            self.personal.joinpath("records").mkdir(exist_ok=True)

    def load(self) -> dict[str, JSONValue]:
        """Prepare the personal store on a client’s first request."""
        if not self.settings.exists() or not (self.personal / SETTINGS).exists():
            self.install()
        return read_settings(self.settings)

    def connections(self, settings: dict[str, JSONValue]) -> dict[str, StoreConnection]:
        """Known local copies, including stores the user explicitly disconnected."""
        entries = settings.get("stores", {})
        if not isinstance(entries, dict):
            raise SettingsError(f"{self.settings}: stores must map names to paths")
        detached = settings.get("disconnected_stores", [])
        if not isinstance(detached, list) or not all(
            isinstance(n, str) and n in entries for n in detached
        ):
            raise SettingsError(
                f"{self.settings}: disconnected_stores must list known stores"
            )
        connections = {DEFAULT: StoreConnection(self.personal)}
        for name, location in entries.items():
            if (
                name == DEFAULT
                or not re.fullmatch(NAME, name)
                or not isinstance(location, str)
                or not Path(location).expanduser().is_absolute()
            ):
                raise SettingsError(
                    f"{self.settings}: invalid store {name!r}: {location!r}"
                )
            connections[name] = StoreConnection(
                Path(location).expanduser().resolve(), name not in detached
            )
        return connections

    def _save_connection(
        self, settings: dict[str, JSONValue], name: str, connection: StoreConnection
    ) -> None:
        connections = self.connections(settings)
        connections[name] = connection
        settings["stores"] = {
            n: str(c.directory) for n, c in connections.items() if n != DEFAULT
        }
        settings["disconnected_stores"] = list[JSONValue](
            sorted(n for n, c in connections.items() if not c.connected)
        )
        write_json(self.settings, settings)

    def discover(self, store: Store) -> StoreConnection:
        """Register a first checkout without overriding an explicit local choice."""
        with self.locked():
            settings = read_settings(self.settings)
            known = self.connections(settings).get(store.name)
            if known is not None:
                return known
            if Store.read(store.directory) != store:
                raise SettingsError(f"Store descriptor changed at {store.directory}")
            connection = StoreConnection(store.directory)
            self._save_connection(settings, store.name, connection)
            return connection

    @contextmanager
    def changing_connection(
        self, name: str, previous: StoreConnection | None, desired: StoreConnection
    ) -> Iterator[None]:
        """Publish only the approved transition, after its descriptor is ready."""
        with self.locked():
            settings = read_settings(self.settings)
            if self.connections(settings).get(name) != previous:
                raise SettingsError(f"Connection to {name!r} changed before the update")
            yield
            if previous != desired:
                self._save_connection(settings, name, desired)

    def personal_scope(self, settings: dict[str, JSONValue]) -> PersonalScope:
        entries = settings.get("exclude_paths", [])
        if not isinstance(entries, list):
            raise SettingsError(
                f"{self.settings}: exclude_paths must be a list of directories"
            )
        paths: list[Path] = []
        for entry in entries:
            if not isinstance(entry, str) or not Path(entry).expanduser().is_absolute():
                raise SettingsError(
                    f"{self.settings}: exclude_paths needs an absolute directory, "
                    f"got {entry!r}"
                )
            paths.append(Path(entry).expanduser().resolve())
        return PersonalScope(tuple(paths))
