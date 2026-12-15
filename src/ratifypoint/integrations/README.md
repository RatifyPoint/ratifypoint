# Integrations

The RatifyPoint plugin for Claude Code and Codex. Each client has its own local marketplace in `$XDG_DATA_HOME/ratifypoint/integrations/<client>/` with the MCP server and the start hook; it is installed and removed with the client's own commands.

The [application operations](../../../docs/ARCHITECTURE.md) for installation and removal use the selected client and user home without opening a project workspace.

## Inputs and outputs

| What | Input | Output |
|---|---|---|
| `plugin_files(client)` | `claude-code` or `codex` | relative path → content of the client's marketplace folder |
| `install(client, home)` | client, home folder | a line for a person; a missing or refusing client — `InstallError` |
| `uninstall(client, home)` | the same | a line for a person; records stay |
| `up_to_date(client, home)` | the same | `None` when not installed; otherwise whether the plugin files match to the byte |
| `files_version(client, home)` | the same | the RatifyPoint version that wrote the installed plugin files |
| `CLIENTS` | — | the title, program and plugin verbs of each client |

## Main logic

- The layout and keys are those each client expects: a marketplace, the plugin manifest, `.mcp.json`, `hooks/hooks.json`.
- `EXECUTABLE` comes from the current Python environment's `sysconfig` scripts directory. MCP and both start hooks use this one absolute CLI path; the hook command is shell-quoted. Client `PATH` lookup cannot select another RatifyPoint installation.
- Hooks: `SessionStart` and `SubagentStart` give the start context. The hook command names the client: `<absolute CLI> hook session-start codex`.
- Both clients start `ratifypoint mcp serve`. Confirmation uses direct MCP forms; the client must allow elicitation. Installing a plugin never changes the client's approval policy. Updated plugin messages explicitly require a client restart.
- Codex hooks get `additionalContextLimit: 0`: Codex passes their text in full instead of about 2,500 tokens.
- **Install:** find the client, validate the RatifyPoint CLI and prepare all plugin contents before changing an existing integration. Then write the plugin folder again in full and renew registration with the client's commands. Preparation failure preserves the existing integration; a refused registration removes the newly written folder. Output names the selected executable.
- `up_to_date` compares files against this same generator. It does not establish that a client has loaded them or trusted the hooks. Acceptance requires a fresh actual client using the installed plugin, including a process whose `PATH` omits the RatifyPoint CLI directory.
