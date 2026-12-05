"""Integrations with Claude Code and Codex: the plugin files."""

from .install import (
    CLIENTS,
    InstallError,
    files_version,
    install,
    uninstall,
    up_to_date,
)
from .plugin import plugin_files

__all__ = [
    "CLIENTS",
    "InstallError",
    "files_version",
    "install",
    "plugin_files",
    "uninstall",
    "up_to_date",
]
