# RatifyPoint

RatifyPoint gives Claude Code and Codex a shared memory for a Git project. Tell an agent a project rule or decision, review the record it proposes, and confirm it. In a fresh session, either agent can retrieve that decision. Your team can review and share the records through Git.

**Current release: 3.0.3.** The installation and session workflow has been exercised on Linux with both native clients. macOS and native Windows have not been verified for this release. [Downloads and checksums](https://github.com/semenovsd/ratifypoint-releases/releases/latest)

## Install

You need Git, Python 3.11 or newer, and a working installation of at least one supported client. You can use the same RatifyPoint installation for both clients. [Install uv](https://docs.astral.sh/uv/getting-started/installation/) · [Get Codex CLI](https://developers.openai.com/codex/cli/) · [Get Claude Code](https://code.claude.com/docs/en/quickstart)

Run this in your terminal. uv installs the published wheel and its Python dependencies in a dedicated environment. The download is public and requires no GitHub account.

```sh
uv tool install https://github.com/semenovsd/ratifypoint-releases/releases/download/v3.0.3/ratifypoint-3.0.3-py3-none-any.whl
```

If your shell cannot find `ratifypoint`, run `uv tool update-shell` and open a new terminal. If you prefer to download the files yourself, choose the wheel (`.whl`) under **Assets** and run the following command in the download directory. For checksum verification on Linux, download both package files and `SHA256SUMS` into the same directory and run `sha256sum -c SHA256SUMS`. The named `ratifypoint-3.0.3.tar.gz` asset contains the Python source distribution. [Version 3.0.3 files](https://github.com/semenovsd/ratifypoint-releases/releases/tag/v3.0.3)

```sh
uv tool install ./ratifypoint-3.0.3-py3-none-any.whl
```

With pip, activate a persistent virtual environment and install the same wheel. Keep the environment in place after connecting your clients. Their plugins store the absolute path to the installed CLI.

```sh
python -m pip install https://github.com/semenovsd/ratifypoint-releases/releases/download/v3.0.3/ratifypoint-3.0.3-py3-none-any.whl
```

### Connect Codex CLI

```sh
ratifypoint install codex
```

Restart Codex. Open `/hooks`, review the RatifyPoint hooks, and trust them to receive project context at session start. For setup and saving, your session must allow MCP confirmation dialogs. If Codex is configured with `approval_policy = "never"`, see [Troubleshooting](#troubleshooting).

### Connect Claude Code

```sh
ratifypoint install claude-code
```

Restart Claude Code. The plugin registers the MCP server and the hooks that deliver project context.

## Save your first rule and use it in another session

1. Open a terminal **inside the Git repository where you want to use RatifyPoint**. Records use the author returned by `git config user.name` and `git config user.email`. If either is empty, set it in this repository with `git config user.name "Your Name"` and `git config user.email "you@example.com"`, substituting your details.
2. Start `codex` or `claude` there. Ask **“Set up RatifyPoint for this project.”** In the two dialogs, choose where records should live and which language to write them in. **Local** keeps a new project's records on this machine. **Shared** puts them under version control when you commit them.
3. Try a rule that belongs in your project. For example, ask **“Save a project-wide rule in RatifyPoint: store monetary amounts as integer cents.”** Read the proposed wording and scope. Approve it to save, request a correction, or skip it. The agent reports the saved record ID after approval.
4. Close the session. Start a fresh session in the same project, using either connected client. Ask **“Which unit does this project use for monetary amounts? Show me the RatifyPoint record.”** With the example above, the answer should say *integer cents* and point to your saved rule. You can inspect the saved context yourself with `ratifypoint show`.

## Use it with your team

Choose **Shared** when setting up the project. Include `.ratifypoint/settings.json` and `.ratifypoint/records/` in your normal Git commits and code reviews. Teammates install the plugin on their own machines, pull the branch, and start their client in the project. A clone that already contains the settings and records is ready for use.

In **Local** mode, records live under `.ratifypoint/` in the main worktree and are excluded from Git through `.git/info/exclude`. Switching a previously shared project to Local does not untrack existing commits or files. Keep credentials and tokens out of records.

## Everyday use

| What you want to do | What to ask your agent |
| --- | --- |
| Save a scoped decision | “Record our decision to use integer cents for every monetary amount under `app/payments/`.” |
| Find knowledge by topic | “What did we decide about rounding payments? Show me the matching records.” |
| See which rules apply to a file | “Which RatifyPoint records apply to `app/payments/refund.py`?” |
| Correct a decision | “Update the payments decision to use integer micro-units. Show me the replacement.” |
| Retire a rule | “The old refund policy no longer applies. Retire its RatifyPoint record.” |
| Review old or conflicting records | “Run a RatifyPoint cleanup and take me through the records that need a decision.” |

Replacements and retirements require confirmation and preserve earlier versions. A project-wide rule uses the scope `./`. A folder or file scope lets an agent retrieve more specific instructions before it changes that path. You can also save facts, risks, open questions, procedures and profiles of project resources.

| Terminal command | What it tells you |
| --- | --- |
| `ratifypoint status` | Storage mode, record counts, plugin file status and data problems |
| `ratifypoint show` | Project context and records grouped by scope |
| `ratifypoint show app/payments/refund.py` | Context for a particular path |
| `ratifypoint report` | Whether client logs show delivery of current scoped records before file edits during the last seven days |

## Update or uninstall

To upgrade within the 3.x series, open the latest release, copy the new wheel URL, and run `uv tool install --force <new-wheel-URL>` with that URL. Run `ratifypoint install codex` or `ratifypoint install claude-code` again for each connected client, then start fresh sessions. In Codex, review any changed hooks in `/hooks`. Repeat the plugin installation if you move the uv tool environment. [Latest release](https://github.com/semenovsd/ratifypoint-releases/releases/latest)

If you already have **1.x or 2.x records**, 3.x requires a record-format migration. Back up the full `.ratifypoint/` directory before upgrading. Every record version, including replaced and retired ones, needs its `see_also` field renamed to `related` where present and `format_version` set to `3`. Preserve all other values, including `knowledge_hash`. After migration, run `ratifypoint status` in the project and review any reported problems.

To uninstall, run the removal command for each client you connected, then remove the Python tool. Your project's saved records stay in place.

```sh
ratifypoint uninstall codex
ratifypoint uninstall claude-code
uv tool uninstall ratifypoint
```

## Troubleshooting

| Symptom | What to do |
| --- | --- |
| The installer cannot find `codex` or `claude` | Install the corresponding CLI and run its plugin installation command from a terminal where that CLI is on `PATH`. |
| The agent says it needs a Git repository | Start a fresh client from inside the intended Git checkout. |
| A new session misses a known rule | Run `ratifypoint status` and `ratifypoint show` in that checkout. Confirm the right branch and scope, restart the client and check `/hooks` in Codex. Status checks the generated files. A fresh session shows whether the client actually loaded them. |
| Setup or saving is declined without a dialog | Check whether the client allows MCP elicitation. In Codex, enable `mcp_elicitations = true` in the active granular approval policy. A session launcher or managed policy may override user settings. Reading saved records works without confirmation dialogs. |
| A record shows `DO NOT TRUST` | A stored knowledge field was edited by hand. Review its full contents and ask the agent to run a cleanup to confirm or correct it. |

For a Codex setup that should allow only MCP dialogs, the following is a complete top-level `approval_policy` example for `~/.codex/config.toml`. If you already have a granular policy, preserve your other choices and enable only its `mcp_elicitations` field as needed. Restart the client after editing its configuration.

```toml
approval_policy = { granular = { sandbox_approval = false, rules = false, mcp_elicitations = true, request_permissions = false, skill_approval = false } }
```

For help, include your operating system, client, release version, command and error message. Review any output for personal or project information before posting. [Report an installation or usage issue](https://github.com/semenovsd/ratifypoint-releases/issues)

## Development

The [command and MCP reference](https://github.com/semenovsd/ratifypoint/blob/main/docs/REFERENCE.md) describes the public interfaces. The [architecture guide](https://github.com/semenovsd/ratifypoint/blob/main/docs/ARCHITECTURE.md) explains the source layout and how to run the complete functional workflow. See the [changelog](https://github.com/semenovsd/ratifypoint/blob/main/CHANGELOG.md) for changes by version.

Copyright 2026 RatifyPoint contributors. [Apache License 2.0](LICENSE)
