"""Select the applicable stores for one concrete client path."""

from dataclasses import dataclass
from pathlib import Path

from .project import DEFAULT, Project, SettingsError, Store
from .settings import PersonalScope, StoreConnection, UserSettings


@dataclass(frozen=True)
class Workspace:
    project: Project
    stores: dict[str, Store]
    connections: dict[str, StoreConnection]
    problems: list[str]
    author: str
    personal_scope: PersonalScope

    @classmethod
    def open(
        cls, start: Path, user: UserSettings, *, project: Project | None = None
    ) -> "Workspace":
        project = project or Project.discover(start)
        settings = user.load()
        personal_scope = user.personal_scope(settings)
        author = settings.get("author")
        if not isinstance(author, str) or not author.strip():
            raise SettingsError(f"{user.settings}: expected a non-empty author")
        stores: dict[str, Store] = {}
        problems: list[str] = []
        connections = user.connections(settings)
        embedded = project.embedded
        if embedded is not None:
            if embedded.name == DEFAULT:
                raise SettingsError(
                    f"{embedded.directory}: reserved store name {DEFAULT}"
                )
            if embedded.name not in connections:
                connections[embedded.name] = user.discover(embedded)
        for name, connection in connections.items():
            if not connection.connected or (
                name == DEFAULT and not personal_scope.includes(start)
            ):
                continue
            path = connection.directory
            try:
                # The embedded checkout takes precedence over the registered copy.
                store = (
                    embedded if embedded and name == embedded.name else Store.read(path)
                )
                if store.name != name:
                    raise SettingsError(
                        f"Registered {name!r} at {path}, found {store.name!r}"
                    )
                if name == DEFAULT or store == embedded or store.matches(project.name):
                    stores[name] = store
            except SettingsError as error:
                problems.append(str(error))
        return cls(project, stores, connections, problems, author, personal_scope)
