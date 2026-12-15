"""Resolve the caller's identity in the request directory."""

import getpass
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from ..model.form import DEFAULT_TEXT_LIMIT
from .project import DEFAULT, SettingsError, Store


@dataclass(frozen=True)
class Author:
    """OS account and optional Git identity captured for one request."""

    username: str
    git_name: str | None = None
    git_email: str | None = None

    def __post_init__(self) -> None:
        for name, value in (
            ("username", self.username),
            ("git_name", self.git_name),
            ("git_email", self.git_email),
        ):
            if value is None and name != "username":
                continue
            if not value or not value.strip() or len(value) > DEFAULT_TEXT_LIMIT:
                raise SettingsError(
                    f"Invalid author {name}: expected nonblank text up to "
                    f"{DEFAULT_TEXT_LIMIT} characters."
                )

    @classmethod
    def resolve(cls, cwd: Path) -> "Author":
        """Read effective Git settings only inside the caller's working tree."""
        username = getpass.getuser()
        git = shutil.which("git")
        if not git:
            return cls(username)
        repository = subprocess.run(
            [git, "rev-parse", "--is-inside-work-tree"],
            cwd=cwd,
            env={**os.environ, "LC_ALL": "C"},
            capture_output=True,
        )
        if repository.returncode:
            if repository.stderr.startswith(b"fatal: not a git repository"):
                return cls(username)
            raise SettingsError(
                f"Cannot identify Git work tree at {cwd}: Git exited with "
                f"status {repository.returncode}."
            )
        if repository.stdout.strip() != b"true":
            return cls(username)

        config = subprocess.run(
            [git, "config", "--null", "--get-regexp", r"^user\.(name|email)$"],
            cwd=cwd,
            capture_output=True,
            encoding="utf-8",
        )
        if config.returncode == 1:
            return cls(username)
        if config.returncode:
            raise SettingsError(
                f"Cannot read Git author at {cwd}: Git exited with "
                f"status {config.returncode}."
            )
        # Git lists values in precedence order, with the effective value last.
        identity: dict[str, str | None] = {}
        for entry in config.stdout.removesuffix("\0").split("\0"):
            key, _, value = entry.partition("\n")
            identity[key] = value.strip() or None
        return cls(
            username,
            git_name=identity.get("user.name"),
            git_email=identity.get("user.email"),
        )

    def as_record(self, store: Store) -> dict[str, str]:
        """Personal records keep only the OS account, even inside Git projects."""
        author = {"username": self.username}
        if store.name == DEFAULT:
            return author
        if self.git_name:
            author["git_name"] = self.git_name
        if self.git_email:
            author["git_email"] = self.git_email
        return author
