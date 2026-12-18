# Install and manage RatifyPoint

Start with the [quick start](../README.md#quick-start). Once your client is connected, [save a decision](everyday-use.md) or [join your team's project](team-setup.md#join-an-existing-project).

The CLI requires Python 3.11 or newer. You can use a personal store without Git. Keep the Python environment you install into. The client plugins use the absolute path of its executable.

## Install the Python tool

| Method | In your terminal |
| --- | --- |
| uv | Run `uv tool install ratifypoint`. If your shell cannot find the command afterward, run `uv tool update-shell` and open a new terminal. |
| pip | Activate a persistent virtual environment, then run `python -m pip install ratifypoint`. Activate the same environment whenever you manage this installation. |
| Release wheel | Download the wheel, source archive and `SHA256SUMS` into one folder. On Linux, run `sha256sum -c SHA256SUMS` there. In a persistent virtual environment, run `python -m pip install ./FILENAME.whl`, substituting the downloaded wheel name. [GitHub releases](https://github.com/RatifyPoint/ratifypoint/releases/latest) |

Run [the connection step](../README.md#quick-start) for each client you want to use. The installer registers the MCP server and project-context hooks with that client. If you move the Python environment, run the connection step again from its new location.

### Stores and authorship

The first installation creates a personal store in `~/.local/share/ratifypoint/default/`. Keep `~/.config/ratifypoint/settings.json` local. RatifyPoint honors `XDG_DATA_HOME` and `XDG_CONFIG_HOME` when set to absolute directories.

Personal records contain only your OS username. In other stores, records also include the Git name and email available in the project you are working in. Check `git config user.name` and `git config user.email` in that project before sharing records. The old `author` setting is ignored. See [authorship](REFERENCE.md#13-service-fields).

To use a standalone store with multiple projects, create it once. The example below selects projects with names such as `shop/orders` in their project settings.

```sh
ratifypoint store create policies --path "$HOME/team-policies" --applies-to 'shop/*'
ratifypoint store update policies --language English
ratifypoint store list
```

To disable that store locally, run `ratifypoint store disconnect policies`. Its records stay on disk. To reconnect it or register a copy on another machine, run `ratifypoint store connect "$HOME/team-policies"` with the directory containing its `settings.json`.

### Other MCP clients

For a client that supports MCP over standard input and output, configure the absolute path to the installed `ratifypoint` executable and pass `mcp` and `serve` as two arguments. Start the server with its working directory in the target project. The client can request project-wide context with `get_context`. Saving and editing also require support for interactive MCP forms. The packaged client plugins provide automatic session-start context for Codex CLI and Claude Code.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| The installer cannot find the client | Run the connection command from a terminal where the client's own command (`codex` or `claude`) is on `PATH`. |
| A new session misses a rule | Run `ratifypoint store list` to check active stores, then `ratifypoint get_context` to see startup context. Supply a file path to check scoped rules. Check the branch and scope. In Codex, review hook trust in `/hooks` and open a fresh session. |
| Saving or editing is declined without a dialog | Enable MCP form elicitation in the client. In Codex, an active granular policy needs `mcp_elicitations = true`. A launcher or managed policy can override local settings. |
| A record shows `DO NOT TRUST` | Read the full record. A stored knowledge field changed outside the confirmation flow. Ask the agent to review the current contents so you can confirm or correct it. |

If you use a granular policy in `~/.codex/config.toml`, enable its `mcp_elicitations` field and preserve your other choices. This complete top-level example enables MCP dialogs as the sole approval category.

```toml
approval_policy = { granular = { sandbox_approval = false, rules = false, mcp_elicitations = true, request_permissions = false, skill_approval = false } }
```

Restart Codex after changing the policy. When reporting a problem, include the operating system, client, RatifyPoint version, command and error message. Remove personal or project information from the output before posting. [Report an issue](https://github.com/RatifyPoint/ratifypoint/issues)

## Existing projects

### From 2026.12.4

This update keeps record format 4. Existing records, archive files and
project bindings need no migration. The first session builds a local index
of confirmed records in the user data directory. Treat the index as private.
Text search works while semantic indexing continues in the background.

Clients that parse search output should accept grouped summaries, a shared
5,000-character limit and the new empty result message
`No relevant matches found.` Use the returned `archive_offset` to continue
through archive matches. The number of excerpts per page can vary.

Close connected clients before upgrading. To roll back, reinstall
`ratifypoint==2026.12.4` with the original package manager and reconnect
the clients. Keep your existing stores and archives.

### From 2026.12.3

This release keeps record format 4. Existing stores and archive files need no
migration. Close connected clients and back up your stores and local settings
before upgrading. The first search may take longer while the local index updates.
Repeat saved archive searches to obtain fresh references. Full record IDs remain valid.

The `ratifypoint report` command and delivery receipts have been removed. Use
`ratifypoint get_context path/to/file` to inspect current guidance. This cannot
reconstruct what a previous session received.

Upgrade everyone sharing a store before saving records with extraction evidence,
facts marked `source-stated`, or risks and procedures that omit previously
required fields. Older clients may reject these records. For a rollback, stop
the clients, preserve a copy of any newer work and restore the compatible store
snapshot if necessary.
Reinstall `ratifypoint==2026.12.3` with the original package manager and reconnect
the clients. Keep any unfinished extraction work private until you resume on a
compatible version.

### From 2026.12.2

Version 2026.12.3 keeps format 4 and requires no record migration. The installer downloads the multilingual model as a separate dependency (about 83 MB). The MCP server indexes supported files in each store's `archive/` folder. Review those folders before restarting clients and keep the [local index](REFERENCE.md#archive) private.

Close clients and back up your stores and local settings before upgrading. To roll back, keep your source files and records, disconnect any external archives with `ratifypoint archive disconnect ALIAS --store NAME`, reinstall `ratifypoint==2026.12.2` with your original package manager and reconnect your clients. The previous version ignores archive files. You can remove the index separately while the servers are stopped.

### From 2026.12.1

Versions 2026.12.2 and 2026.12.3 read existing format 4 records without migration. New records and edits use new author fields that 2026.12.1 cannot read. Close connected clients and back up your personal store, shared stores and local settings. Coordinate the upgrade with everyone who uses each store before resuming writes.

To roll back, preserve a separate copy of any new work, reinstall `ratifypoint==2026.12.1` with your original package manager, restore the pre-upgrade stores and settings, then reconnect your clients. Restoring the backup excludes later changes.

### From 2026.12.0 or earlier

Versions 2026.12.1 through 2026.12.3 require format 4. Version 2026.12.0 used format 3 and different project settings. There is no automatic conversion. Changing the format number by hand will leave record IDs, links, scopes and verification data inconsistent.

1. Before upgrading, close connected clients and back up the entire `.ratifypoint/` directory, including untracked files. For the old Local mode, check the main Git worktree. Keep the original checkout and backup intact.
2. If you need continued access to existing history, keep using 2026.12.0 until you can migrate your records. To return to that version, use `uv tool install --force ratifypoint==2026.12.0` or `python -m pip install ratifypoint==2026.12.0` in the original environment. Reconnect each client and reopen the original checkout.
3. To start fresh, use a separate folder outside the old project with no old project marker. Create an embedded store there or use the personal store. Review and save the rules you still need through MCP. These are new records with new IDs. The previous history stays in the backup.
4. Update client integrations to use MCP `get_context` in place of `get_project_context`. Manage stores through the CLI. Use `ratifypoint store list` and `ratifypoint get_context` in place of `status` and `show`.

## Update or uninstall

| Installation | Upgrade | Remove the Python tool |
| --- | --- | --- |
| uv | `uv tool upgrade ratifypoint` | `uv tool uninstall ratifypoint` |
| pip | `python -m pip install --upgrade ratifypoint` | `python -m pip uninstall ratifypoint` |

**After upgrading**, run the original connection command for each client, then start a new session. In Codex, review any changed hooks in `/hooks`.

**Before uninstalling**, run `ratifypoint uninstall codex` or `ratifypoint uninstall claude-code` for each client you connected. Then remove the Python tool using the matching command above. Uninstalling a client plugin leaves your personal and shared records in place.
