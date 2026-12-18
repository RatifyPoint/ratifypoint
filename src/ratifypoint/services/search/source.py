"""Store-visible bindings and local cache locations have different identities."""

import hashlib
import os
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from importlib.resources import files
from pathlib import Path
from typing import ClassVar

from ...model.form import Record

# Bump for changes to extraction, token projections or the serialized index.
INDEX_VERSION = "4"


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:24]


@cache
def encoder_version() -> str:
    """Prevent reading vectors produced by a different encoder or tokenizer."""
    spec = files("ratifypoint_embeddings").joinpath("encoder.json")
    return digest(spec.read_text(encoding="utf-8"))


@dataclass(frozen=True)
class Source:
    store: str
    alias: str
    root: Path
    index: Path

    @classmethod
    def bind(cls, store: str, alias: str, root: Path, cache: Path) -> "Source":
        directory = cache / digest(os.path.normcase(str(root)))
        return cls(
            store,
            alias,
            root,
            directory / f"{INDEX_VERSION}-{encoder_version()}.sqlite3",
        )

    def identity(self, relative: str) -> str:
        return f"{self.store}~archive-{digest(self.alias)[:16]}.{digest(relative)}"

    def checked_file(self, relative: str) -> Path:
        path = self.root / relative
        if (
            self.root.is_symlink()
            or not path.is_relative_to(self.root)
            or ".." in Path(relative).parts
            or path.resolve(strict=True) != path
            or not path.is_file()
        ):
            raise OSError(f"Unavailable archive file {self.alias}/{relative}")
        return path


@dataclass(frozen=True)
class RecordSource:
    """A store's validated records have their own cache, never an archive binding."""

    store: str
    root: Path
    index: Path
    read: Callable[[Path], Record | None]
    alias: ClassVar[str] = "records"

    @classmethod
    def bind(
        cls, store: str, root: Path, cache: Path, read: Callable[[Path], Record | None]
    ) -> "RecordSource":
        directory = cache / digest(os.path.normcase(str(root)))
        return cls(
            store,
            root,
            directory / f"records-{INDEX_VERSION}-{encoder_version()}.sqlite3",
            read,
        )
