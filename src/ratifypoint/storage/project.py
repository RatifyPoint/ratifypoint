"""Filesystem projects and portable store descriptors."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from filelock import FileLock

from ..model.json import JSONValue, json_value

FOLDER = ".ratifypoint"
SETTINGS = "settings.json"
DEFAULT = "default"
NAME = r"[\w-][\w.-]*"
PROJECT_NAME = rf"{NAME}(?:/{NAME})?"
SELECTOR = rf"(?:{PROJECT_NAME}|{NAME}/\*|\*)"


class SettingsError(ValueError):
    """An invalid descriptor or conflicting registration needs attention."""


def read_settings(path: Path) -> dict[str, JSONValue]:
    try:
        document = json_value(json.loads(path.read_text(encoding="utf-8")), str(path))
    except (OSError, ValueError) as error:
        raise SettingsError(f"Cannot read settings {path}: {error}") from error
    if not isinstance(document, dict):
        raise SettingsError(f"Expected a JSON object in {path}")
    return document


def write_json(path: Path, document: object) -> None:
    """Publish one complete JSON document in its destination directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False
    ) as file:
        temporary = Path(file.name)
        try:
            json.dump(document, file, ensure_ascii=False, indent=2)
            file.write("\n")
            file.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


@contextmanager
def directory_lock(directory: Path) -> Iterator[None]:
    """Serialize record and manifest operations in this directory."""
    if os.name == "posix":
        import fcntl

        descriptor = os.open(directory, os.O_RDONLY)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX)
            yield
        finally:
            os.close(descriptor)
    else:
        with FileLock(directory / ".write.lock"):
            yield


@dataclass(frozen=True)
class Store:
    """One named record collection with an optional set of project selectors."""

    name: str
    directory: Path
    applies_to: tuple[str, ...]
    language: str

    @classmethod
    def read(cls, directory: Path) -> "Store":
        return cls.from_descriptor(directory, read_settings(directory / SETTINGS))

    @classmethod
    def from_descriptor(
        cls, directory: Path, descriptor: dict[str, JSONValue]
    ) -> "Store":
        name = descriptor.get("store")
        selectors = descriptor.get("applies_to", [])
        language = descriptor.get("language", "English")
        if not isinstance(name, str) or not re.fullmatch(NAME, name):
            raise SettingsError(f"{directory}: invalid store name {name!r}")
        if not isinstance(selectors, list) or not all(
            isinstance(entry, str) and re.fullmatch(SELECTOR, entry)
            for entry in selectors
        ):
            raise SettingsError(f"{directory}: invalid applies_to {selectors!r}")
        if not isinstance(language, str) or not language.strip():
            raise SettingsError(f"{directory}: invalid record language {language!r}")
        return cls(name, directory, tuple(str(entry) for entry in selectors), language)

    @property
    def records(self) -> Path:
        return self.directory / "records"

    @property
    def archive(self) -> Path:
        return self.directory / "archive"

    @property
    def write_journal(self) -> Path:
        return self.directory / ".pending-write.json"

    def scope_family(self, project: str | None) -> str | None:
        """Find the family for short project names in this store."""
        families = {selector.partition("/")[0] for selector in self.applies_to}
        if len(families) == 1 and all("/" in selector for selector in self.applies_to):
            return next(iter(families))
        if self.applies_to:
            return None
        return project.partition("/")[0] if project and "/" in project else None

    def matches(self, project: str | None) -> bool:
        return "*" in self.applies_to or (
            project is not None
            and any(
                selector == project
                or (selector.endswith("/*") and project.startswith(selector[:-1]))
                for selector in self.applies_to
            )
        )

    def checkout(self) -> list[str]:
        """Also bind approvals to the Git revision when this is a checkout."""
        identity = [
            str(self.directory),
            str(self.directory.stat().st_ino),
            hashlib.sha256((self.directory / SETTINGS).read_bytes()).hexdigest(),
        ]
        if not shutil.which("git"):
            return identity
        repository = subprocess.run(
            ["git", "-C", str(self.directory), "rev-parse", "--is-inside-work-tree"],
            capture_output=True,
        )
        if repository.returncode:
            return identity
        for args in (
            ("symbolic-ref", "-q", "HEAD"),
            ("rev-parse", "--verify", "-q", "HEAD"),
        ):
            done = subprocess.run(
                ["git", "-C", str(self.directory), *args],
                capture_output=True,
                text=True,
            )
            if done.returncode not in (0, 1):
                done.check_returncode()
            identity.append(done.stdout.strip())
        return identity


@dataclass(frozen=True)
class Project:
    """The nearest marked directory, or the client's working directory."""

    root: Path
    name: str | None
    local_key: str
    embedded: Store | None

    @classmethod
    def discover(cls, start: Path) -> "Project":
        start = start.resolve()
        for root in (start, *start.parents):
            directory = root / FOLDER
            if not (directory / SETTINGS).is_file():
                continue
            settings = read_settings(directory / SETTINGS)
            name = settings.get("project")
            if not isinstance(name, str) or not re.fullmatch(PROJECT_NAME, name):
                raise SettingsError(f"{directory}: expected a portable project name")
            embedded = (
                Store.from_descriptor(directory, settings)
                if "store" in settings
                else None
            )
            return cls(root, name, cls.folder_key(root), embedded)
        return cls(start, None, cls.folder_key(start), None)

    @staticmethod
    def folder_key(root: Path) -> str:
        return "@local/" + hashlib.sha256(os.fsencode(root)).hexdigest()

    @property
    def key(self) -> str:
        return self.name or self.local_key

    @property
    def scope_keys(self) -> tuple[str, ...]:
        """Earlier personal scopes in this folder survive declaring its project name."""
        return (self.name, self.local_key) if self.name else (self.local_key,)

    def local_path(self, scope: str) -> Path | None:
        """Resolve only scopes belonging to the current logical project."""
        for key in self.scope_keys:
            prefix = f"./{key}/"
            if scope.startswith(prefix):
                return self.root / scope.removeprefix(prefix)
        return None
