# Install and manage RatifyPoint

For your first project, follow the [quick start](../README.md#quick-start). The CLI requires Git and Python 3.11 or newer. Keep the Python environment you install into. The client plugins use the absolute path of its executable.

## Install the Python tool

| Method | In your terminal |
| --- | --- |
| uv | Run `uv tool install ratifypoint`. If your shell cannot find the command afterward, run `uv tool update-shell` and open a new terminal. |
| pip | Activate a persistent virtual environment, then run `python -m pip install ratifypoint`. Activate the same environment whenever you manage this installation. |
| Release wheel | Download the wheel, source archive and `SHA256SUMS` into one folder. On Linux, run `sha256sum -c SHA256SUMS` there. In a persistent virtual environment, run `python -m pip install ./FILENAME.whl`, substituting the downloaded wheel name. [GitHub releases](https://github.com/RatifyPoint/ratifypoint/releases/latest) |

Run [the connection step](../README.md#quick-start) for each client you want to use. The installer registers the MCP server and project-context hooks with that client. If you move the Python environment, run the connection step again from its new location.

### Git author

In the project where you will save records, check which name and email will appear in the record's author field. Teammates can read these fields in shared records.

```sh
git config user.name
git config user.email
```

To set an identity for just this repository, substitute the name and address you want to use.

```sh
git config --local user.name "Your Name"
git config --local user.email "you@example.com"
```

### Other MCP clients

For a client that supports MCP over standard input and output, configure the absolute path to the installed `ratifypoint` executable and pass `mcp` and `serve` as two arguments. Start the server with its working directory inside the target Git repository. The client can request project-wide context with `get_project_context`. Setup, saving and editing also require support for interactive MCP forms. The packaged client plugins provide automatic session-start context for Codex CLI and Claude Code.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| The installer cannot find the client | Run the connection command from a terminal where the client's own command (`codex` or `claude`) is on `PATH`. |
| The agent asks for a Git repository | Restart the client from inside the intended checkout. |
| A new session misses a rule | Run `ratifypoint status` to see the storage mode, record count and plugin file status. Run `ratifypoint show` to inspect the stored context. Check the branch and scope. In Codex, review hook trust in `/hooks`, then start a new session to check delivery. |
| Setup or saving is declined without a dialog | Enable MCP form elicitation in the client. In Codex, an active granular policy needs `mcp_elicitations = true`. A launcher or managed policy can override local settings. |
| A record shows `DO NOT TRUST` | Read the full record. A stored knowledge field changed outside the confirmation flow. Ask the agent to walk you through cleanup so you can confirm or correct it. |

If you use a granular policy in `~/.codex/config.toml`, enable its `mcp_elicitations` field and preserve your other choices. This complete top-level example enables MCP dialogs as the sole approval category.

```toml
approval_policy = { granular = { sandbox_approval = false, rules = false, mcp_elicitations = true, request_permissions = false, skill_approval = false } }
```

Restart Codex after changing the policy. When reporting a problem, include the operating system, client, RatifyPoint version, command and error message. Remove personal or project information from the output before posting. [Report an issue](https://github.com/RatifyPoint/ratifypoint/issues)

## Update or uninstall

| Installation | Upgrade | Remove the Python tool |
| --- | --- | --- |
| uv | `uv tool upgrade ratifypoint` | `uv tool uninstall ratifypoint` |
| pip | `python -m pip install --upgrade ratifypoint` | `python -m pip uninstall ratifypoint` |

**After upgrading**, run the original connection command for each client, then start a new session. In Codex, review any changed hooks in `/hooks`.

**Before uninstalling**, run `ratifypoint uninstall codex` or `ratifypoint uninstall claude-code` for each client you connected. Then remove the Python tool using the matching command above. Project records stay in `.ratifypoint/`. Switching a previously shared project to Local also leaves already tracked files and commits in Git.
