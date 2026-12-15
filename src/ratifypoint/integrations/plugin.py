"""The plugin of Claude Code or Codex in a local marketplace of its own: the MCP
server and the hooks, in the layout and keys each client expects."""

import json
import os
import shlex
import sysconfig
from pathlib import Path
from typing import Any

from .. import __version__

NAME = "ratifypoint"
MARKETPLACE = "ratifypoint-local"
DESCRIPTION = (
    "User-confirmed project knowledge for AI agents: rules, decisions, facts, "
    "procedures and profiles of resources, servers, services, environments "
    "and database connections."
)
PLUGIN = f"plugins/{NAME}"
AUTHOR = {"name": "RatifyPoint"}
EXECUTABLE = Path(sysconfig.get_path("scripts")) / NAME


def plugin_files(client: str) -> dict[str, str]:
    """The marketplace folder of `client` (claude-code or codex): relative path →
    content. Launch the CLI belonging to this Python environment by absolute path."""
    xdg = {
        key: os.environ[key]
        for key in ("XDG_CONFIG_HOME", "XDG_DATA_HOME")
        if key in os.environ and Path(os.environ[key]).is_absolute()
    }
    server = {
        "command": str(EXECUTABLE),
        "args": ["mcp", "serve"],
        **({"env": xdg} if xdg else {}),
    }
    manifest = {
        "name": NAME,
        "version": __version__,
        "description": DESCRIPTION,
        "author": AUTHOR,
        "mcpServers": "./.mcp.json",
    }
    hooks = {
        "SessionStart": [_hook("session-start", client)],
        "SubagentStart": [_hook("session-start", client)],
    }
    files: dict[str, Any] = {f"{PLUGIN}/hooks/hooks.json": {"hooks": hooks}}
    if client == "claude-code":
        files[".claude-plugin/marketplace.json"] = {
            "name": MARKETPLACE,
            "owner": AUTHOR,
            "description": DESCRIPTION,
            "plugins": [{"name": NAME, "source": f"./{PLUGIN}"}],
        }
        files[f"{PLUGIN}/.claude-plugin/plugin.json"] = manifest
        files[f"{PLUGIN}/.mcp.json"] = {"mcpServers": {NAME: server}}
    if client == "codex":
        files[".agents/plugins/marketplace.json"] = {
            "name": MARKETPLACE,
            "interface": {"displayName": "RatifyPoint Local"},
            "plugins": [
                {
                    "name": NAME,
                    "source": {"source": "local", "path": f"./{PLUGIN}"},
                    "policy": {
                        "installation": "AVAILABLE",
                        "authentication": "ON_INSTALL",
                    },
                    "category": "Productivity",
                }
            ],
        }
        files[f"{PLUGIN}/.codex-plugin/plugin.json"] = {
            **manifest,
            "interface": {"displayName": "RatifyPoint"},
        }
        files[f"{PLUGIN}/.mcp.json"] = {"mcpServers": {NAME: server}}
    return {path: json.dumps(data, indent=2) + "\n" for path, data in files.items()}


def _hook(command: str, client: str) -> dict[str, Any]:
    handler: dict[str, Any] = {
        "type": "command",
        "command": shlex.join([str(EXECUTABLE), "hook", command, client]),
    }
    if client == "codex":
        # Codex keeps about 2,500 tokens of hook text by default; 0 gives it all.
        handler["additionalContextLimit"] = 0
    return {"hooks": [handler]}
