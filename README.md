# RatifyPoint

Give Codex CLI and Claude Code the project rules you want them to remember. Review each proposed record before it is saved. A fresh session in the same folder can retrieve the rule you approved.

[PyPI](https://pypi.org/project/ratifypoint/) · [CI](https://github.com/RatifyPoint/ratifypoint/actions/workflows/ci.yml) · [Apache 2.0](https://github.com/RatifyPoint/ratifypoint/blob/main/LICENSE)

## One rule across two sessions

<picture>
  <source srcset="docs/images/first-rule.png" type="image/png">
  <img src="https://raw.githubusercontent.com/RatifyPoint/ratifypoint/main/docs/images/first-rule.png" alt="The user approves storing monetary amounts as integer cents for the whole project. A fresh session retrieves rule-store-amounts-in-cents-r2h3 with the same wording.">
</picture>

The illustration shows an earlier session. New record IDs start with the store name, for example `default~rule-store-amounts-in-cents-r2h3`. Your client renders the dialog and RatifyPoint assigns the ID.

## Quick start

> **Upgrading?** Version 2026.12.3 reads 2026.12.2 stores without migration. If you use 2026.12.1, upgrade everyone who shares a store before writing new records. Clients on 2026.12.1 cannot read the new author fields. Projects on 2026.12.0 or earlier still need a separate migration. Read the [upgrade guide](https://github.com/RatifyPoint/ratifypoint/blob/main/docs/installation.md#existing-projects) before installing.

You'll need Python 3.11 or newer, uv, and either Codex CLI or Claude Code. The native client workflow has been exercised on Linux. [Install uv](https://docs.astral.sh/uv/getting-started/installation/) · [Get Codex CLI](https://developers.openai.com/codex/cli/) · [Get Claude Code](https://code.claude.com/docs/en/quickstart)

**1. Install the tool in your terminal.** One installation works for both clients.

```sh
uv tool install ratifypoint
```

**2. Connect the client you use.** Run its command, then open a fresh session **in the folder where you want to work**.

| Client | Terminal command | In the client |
| --- | --- | --- |
| Codex CLI | `ratifypoint install codex` | Start `codex`, open `/hooks`, review the RatifyPoint hooks and trust them. Allow MCP confirmation dialogs for saving and editing. |
| Claude Code | `ratifypoint install claude-code` | Start `claude`. The plugin loads the tools and delivers project context at session start. |

**3. Choose where to save.** Connecting your client creates a personal store called `default`. You can use it immediately, including outside Git. For a rule that travels with the project, [create a team store](#share-records-with-your-team) first.

**4. Try the two-session example.** In the first session, ask the agent to save a rule in your personal store.

> In RatifyPoint, save this rule to the default store for the current project only (scope `.`). Store monetary amounts as integer cents.

Review the wording and scope. Choose **Yes** to save it and get the record ID, **Change** to request a correction, or **Skip** to leave it unsaved. After saving, open a fresh session in the same folder with either connected client. Ask it to retrieve the rule.

> Which unit does this project use for monetary amounts? Show me the saved rule and its ID.

Look for *integer cents* and the ID returned in the first session. To see the startup context from a terminal, run `ratifypoint get_context` in that folder.

## Use it in your project

| If you want to… | Ask the agent |
| --- | --- |
| Find a decision | “Find our rule about monetary amounts and show me the record.” |
| Limit a rule to a folder | “In RatifyPoint, save this rule for the `docs/` folder: give each guide a worked example.” Substitute a folder that exists in your checkout. |
| See where a rule applies | “Show me the RatifyPoint records that apply to this file.” Give the agent the path to an existing file inside the folder you chose. |
| Change a rule | “Update our documentation rule to require a worked example only for tutorials. Show me the proposed change.” |
| Review old knowledge | “Find our rules for this folder and flag any that conflict or need review.” |

Changes require confirmation and preserve the earlier record. Alongside rules and decisions, you can keep procedures, facts, risks, open questions and profiles of project resources.

## Search a local archive

Put documents in a store's `archive/` directory, such as `.ratifypoint/archive/` for an embedded store. To search notes where they already live, connect a folder on this machine.

```sh
ratifypoint archive connect "$HOME/Notes/Team" --store default --name team
```

The personal `default` store applies across projects unless excluded. For project-specific notes, use the project store shown by `ratifypoint store list`. Each teammate connects their own local copy.

Ask your agent to find a meeting where the team discussed switching databases, quote the reason and show the source. To require an exact phrase, put it in double quotes. Results keep source excerpts separate from confirmed records. Reading a quotation checks that the file still matches the indexed revision.

Installation includes the multilingual search model. The MCP server indexes files locally while it runs and catches up on restart. Your client can send retrieved excerpts to its model provider. See [archive formats, privacy and indexing progress](https://github.com/RatifyPoint/ratifypoint/blob/main/docs/REFERENCE.md#archive).

## Share records with your team

Run these commands at the project root to create an embedded store named `orders` and see which stores are active.

```sh
ratifypoint store create orders --project shop/orders --language English
ratifypoint store list
```

Ask the agent to save shared rules in **orders**. Review and commit the project's `.ratifypoint/settings.json` and `.ratifypoint/records/` with your code. A teammate's client discovers the embedded store in that checkout. Each person keeps their own `default` store.

Choose `.` to limit a rule to the current project or `./` to share it across every project using the selected store. For a single folder use a path such as `payments/`. To see the rules that apply there, run `ratifypoint get_context payments/`. A session or subagent receives startup context automatically through the installed hooks.

## Guides

- [Installation, troubleshooting, updates and removal](https://github.com/RatifyPoint/ratifypoint/blob/main/docs/installation.md)
- [CLI commands, MCP tools and record formats](https://github.com/RatifyPoint/ratifypoint/blob/main/docs/REFERENCE.md)
- [Architecture and development](https://github.com/RatifyPoint/ratifypoint/blob/main/docs/ARCHITECTURE.md) · [Public releases](https://github.com/RatifyPoint/ratifypoint/blob/main/CHANGELOG.md)
