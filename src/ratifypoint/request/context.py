"""Per-operation identity, input and resolved project state."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import cached_property
from pathlib import Path
from typing import Generic, TypeVar

from ..logging import Source
from ..storage import Project, Store, UserSettings
from ..storage.author import Author
from ..storage.project import DEFAULT
from ..storage.workspace import Workspace
from . import CommandError
from .parameters import ReportParams, StoreSelection

P = TypeVar("P", covariant=True)


@dataclass(frozen=True)
class Window:
    """Complete proposal and allowed choices for a direct user decision."""

    text: str
    options: tuple[str, ...]
    question: str
    details: str = ""
    field: str | None = None


@dataclass(frozen=True)
class Answer:
    """User decision. A missing or invalid reply cannot authorize a write."""

    option: str
    text: str = ""
    checkout: list[str] | None = None


Ask = Callable[[Window], Answer | None]


@dataclass(frozen=True)
class RequestContext(Generic[P]):
    """Stable request identity with a workspace resolved only for project operations."""

    request_id: str
    source: Source
    operation: str
    client: str | None
    cwd: Path
    home: Path
    author: Author
    params: P
    ask: Ask | None

    @cached_property
    def user(self) -> UserSettings:
        return UserSettings.for_home(self.home)

    @cached_property
    def workspace(self) -> Workspace:
        return self.open_workspace()

    @property
    def project(self) -> Project:
        return self.workspace.project

    def open_workspace(self) -> Workspace:
        """Resolve from disk, including when rechecking a confirmed destination."""
        if isinstance(self.params, ReportParams):
            project = Project.discover(self.cwd)
            return Workspace.open(project.root, self.user, project=project)
        workspace = Workspace.open(self.cwd, self.user)
        if not isinstance(self.params, StoreSelection) or self.params.store is None:
            return workspace
        name = self.params.store
        store = workspace.stores.get(name)
        if store is None:
            if name == DEFAULT:
                raise CommandError(
                    f"Personal store excluded at {self.cwd}. "
                    "Select an active store explicitly."
                )
            connection = workspace.connections.get(name)
            if connection is None or not connection.connected:
                raise CommandError(f"Unknown registered store {name!r}.")
            store = Store.read(connection.directory)
            if store.name != name:
                raise CommandError(
                    f"Expected store {name!r} at {store.directory}, got {store.name!r}."
                )
        return replace(workspace, stores={name: store})

    def store(self, name: str = DEFAULT) -> Store:
        """Require an active store with this exact owner."""
        if name not in self.workspace.stores:
            raise CommandError(
                f"Store {name!r} unavailable here. "
                f"Available: {', '.join(self.workspace.stores)}"
            )
        return self.workspace.stores[name]
