"""Install and uninstall the plugin with the client's own commands. Each client
has its own marketplace folder."""

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from ..storage import UserSettings
from .plugin import EXECUTABLE, MARKETPLACE, NAME, plugin_files

PLUGIN_ID = f"{NAME}@{MARKETPLACE}"


@dataclass(frozen=True)
class Client:
    title: str
    program: str
    missing: str
    loaded: str
    # The client's verbs for a plugin: (install, uninstall).
    verbs: tuple[str, str]


CLIENTS = {
    "claude-code": Client(
        title="Claude Code",
        program="claude",
        missing="Claude Code (claude) not found. Install Claude Code first",
        loaded="Restart Claude Code to load it.",
        verbs=("install", "uninstall"),
    ),
    "codex": Client(
        title="Codex",
        program="codex",
        missing="Codex CLI (codex) not found. Install Codex first",
        # Codex runs no hook until the user trusts it (learn.chatgpt.com/docs/hooks).
        loaded="Restart Codex to load it, then trust its hooks with /hooks.",
        verbs=("add", "remove"),
    ),
}


class InstallError(Exception):
    """The client is missing or refused; the text says what to do."""


def folder_of(client: str, home: Path) -> Path:
    return UserSettings.for_home(home).data / "integrations" / client


def install(client: str, home: Path) -> str:
    """Write the plugin and register it again: a repeated install updates it."""
    known = CLIENTS[client]
    program = shutil.which(known.program)
    if program is None:
        raise InstallError(f"{known.missing}, then run this again.")
    if not EXECUTABLE.is_file() or not os.access(EXECUTABLE, os.X_OK):
        raise InstallError(
            f"Cannot install RatifyPoint for {known.title}: "
            f"CLI is missing or not executable: {EXECUTABLE}"
        )
    UserSettings.for_home(home).install()
    plugin_contents = plugin_files(client)
    folder = folder_of(client, home)
    updated = folder.exists()
    if updated:
        shutil.rmtree(folder)
    for path, text in plugin_contents.items():
        target = folder / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode())
    _unregister(program, known)
    install_verb, _ = known.verbs
    try:
        _run(program, known, ("plugin", "marketplace", "add", str(folder)))
        _run(program, known, ("plugin", install_verb, PLUGIN_ID))
    except InstallError:
        # Not registered: the folder must not look installed.
        shutil.rmtree(folder)
        raise
    if updated:
        installation_status = (
            f"RatifyPoint is already installed for {known.title}; plugin files updated."
        )
    else:
        installation_status = f"RatifyPoint installed for {known.title}."
    return f"{installation_status} Executable: {EXECUTABLE}\n{known.loaded}"


def uninstall(client: str, home: Path) -> str:
    """Remove the registration, if the client is still there, and the plugin
    folder; records stay."""
    known = CLIENTS[client]
    program = shutil.which(known.program)
    if program is not None:
        _unregister(program, known)
    folder = folder_of(client, home)
    if folder.exists():
        shutil.rmtree(folder)
    return (
        f"RatifyPoint removed from {known.title}. Your records in .ratifypoint/ are "
        "kept."
    )


def up_to_date(client: str, home: Path) -> bool | None:
    """None when not installed; otherwise whether the plugin files are the same
    to the byte."""
    folder = folder_of(client, home)
    if not folder.exists():
        return None
    for path, text in plugin_files(client).items():
        target = folder / path
        if not target.exists() or target.read_bytes() != text.encode():
            return False
    return True


def files_version(client: str, home: Path) -> str:
    """The RatifyPoint version that wrote the installed plugin files."""
    names = plugin_files(client)
    manifest = next(name for name in names if name.endswith("/plugin.json"))
    target = folder_of(client, home) / manifest
    if not target.exists():
        return "unknown"
    return str(json.loads(target.read_text(encoding="utf-8"))["version"])


def _unregister(program: str, known: Client) -> None:
    """Nothing to remove is fine: the same steps serve a first install."""
    _, uninstall_verb = known.verbs
    for arguments in (
        ("plugin", uninstall_verb, PLUGIN_ID),
        ("plugin", "marketplace", "remove", MARKETPLACE),
    ):
        subprocess.run([program, *arguments], capture_output=True, text=True)


def _run(program: str, known: Client, arguments: tuple[str, ...]) -> None:
    done = subprocess.run([program, *arguments], capture_output=True, text=True)
    if done.returncode != 0:
        command = " ".join([known.program, *arguments])
        raise InstallError(f"{known.title} refused `{command}`: {done.stderr.strip()}")
