# RatifyPoint

Give Codex CLI and Claude Code the project rules you want them to remember. Review each proposed record before it is saved. A fresh session in the same Git project can retrieve the rule you approved.

[PyPI](https://pypi.org/project/ratifypoint/) · [CI](https://github.com/RatifyPoint/ratifypoint/actions/workflows/ci.yml) · [Apache 2.0](https://github.com/RatifyPoint/ratifypoint/blob/main/LICENSE)

## One rule across two sessions

<picture>
  <source srcset="docs/images/first-rule.png" type="image/png">
  <img src="https://raw.githubusercontent.com/RatifyPoint/ratifypoint/main/docs/images/first-rule.png" alt="The user approves storing monetary amounts as integer cents for the whole project. A fresh session retrieves rule-store-amounts-in-cents-r2h3 with the same wording.">
</picture>

The illustration uses the confirmation text and record ID from a real MCP session. Your client renders the dialog, and your saved rule gets its own ID.

## Quick start

You'll need Git, Python 3.11 or newer, uv, and either Codex CLI or Claude Code. The native client workflow has been exercised on Linux. [Install uv](https://docs.astral.sh/uv/getting-started/installation/) · [Get Codex CLI](https://developers.openai.com/codex/cli/) · [Get Claude Code](https://code.claude.com/docs/en/quickstart)

**1. Install the tool in your terminal.** One installation works for both clients.

```sh
uv tool install ratifypoint
```

**2. Connect the client you use.** Run its command, then open a fresh session **inside the Git project whose rules you want to save**.

| Client | Terminal command | In the client |
| --- | --- | --- |
| Codex CLI | `ratifypoint install codex` | Start `codex`, open `/hooks`, review the RatifyPoint hooks and trust them. Allow MCP confirmation dialogs for setup and saving. |
| Claude Code | `ratifypoint install claude-code` | Start `claude`. The plugin loads the tools and delivers project context at session start. |

**3. Set up the project in chat.** Ask **“Set up RatifyPoint for this project.”** Choose **Local** to try it on your machine, or **Shared** if you want to commit records for your team. In the language dialog, **English** completes setup. **Other** opens a text field for the language name. Before saving, make sure Git has the name and email you want in the record. [Check the Git author](https://github.com/RatifyPoint/ratifypoint/blob/main/docs/installation.md#git-author)

**4. Try the two-session example.** Send this request in the first session.

> Save a project-wide rule in RatifyPoint: store monetary amounts as integer cents.

Review the wording and scope. Choose **Yes** to save it and get the record ID, **Change** to request a correction, or **Skip** to leave it unsaved. After saving, open a fresh session in the same repository with either connected client. Ask it to retrieve the rule.

> Which unit does this project use for monetary amounts? Show me the saved rule and its ID.

Look for *integer cents* and the ID returned in the first session. To inspect the stored record yourself, run `ratifypoint show` in the project.

## Use it in your project

| If you want to… | Ask the agent |
| --- | --- |
| Find a decision | “Find our rule about monetary amounts and show me the record.” |
| Limit a rule to a folder | “In RatifyPoint, save this rule for the `docs/` folder: give each guide a worked example.” Substitute a folder that exists in your checkout. |
| See where a rule applies | “Show me the RatifyPoint records that apply to this file.” Give the agent the path to an existing file inside the folder you chose. |
| Change a rule | “Update our documentation rule to require a worked example only for tutorials. Show me the proposed change.” |
| Review old knowledge | “Run a RatifyPoint cleanup and walk me through what needs a decision.” |

Changes require confirmation and preserve the earlier record. Alongside rules and decisions, you can keep procedures, facts, risks, open questions and profiles of project resources.

## Share records with your team

| Storage | Where records live | What a colleague gets |
| --- | --- | --- |
| **Local** | In `.ratifypoint/` in the main worktree. Git excludes new local records. | Records stay on this machine. |
| **Shared** | In `.ratifypoint/` in the current worktree. | Commit `.ratifypoint/settings.json` and `.ratifypoint/records/`. A colleague who has connected their client gets the records after pulling the branch. |

## Guides

- [Installation, troubleshooting, updates and removal](https://github.com/RatifyPoint/ratifypoint/blob/main/docs/installation.md)
- [CLI commands, MCP tools and record formats](https://github.com/RatifyPoint/ratifypoint/blob/main/docs/REFERENCE.md)
- [Architecture and development](https://github.com/RatifyPoint/ratifypoint/blob/main/docs/ARCHITECTURE.md) · [Public releases](https://github.com/RatifyPoint/ratifypoint/blob/main/CHANGELOG.md)
