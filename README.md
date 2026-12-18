# RatifyPoint

**Stop explaining the same project rules to every AI agent.**

RatifyPoint gives Codex CLI and Claude Code a shared memory for the rules and
decisions you approve. Save a correction for your next chat, share it with a
teammate through Git, or use it across several projects.

[Quick start](#quick-start) · [Everyday prompts](#use-it-in-your-project) · [12 use cases](https://github.com/RatifyPoint/ratifypoint/blob/main/docs/use-cases/README.md) · [Team setup](https://github.com/RatifyPoint/ratifypoint/blob/main/docs/team-setup.md) · [PyPI](https://pypi.org/project/ratifypoint/) · [CI](https://github.com/RatifyPoint/ratifypoint/actions/workflows/ci.yml) · [Apache 2.0](https://github.com/RatifyPoint/ratifypoint/blob/main/LICENSE)

## Did we make 90 sales or 83?

A new chat shouldn't mean digging through last week's conversation to
explain what your team means by a sale.

| Monday · Codex CLI | Friday · Claude Code |
| --- | --- |
| “We count a sale when the customer receives the order. A paid order can still be cancelled.” | “Of 100 orders, 90 were paid and 83 delivered. How many sales should we report?” |
| You confirm the rule for this project. | The new session receives the rule. The report should say **83 sales** because delivery is what counts. |

In the [2026 Stack Overflow Developer Survey](https://survey.stackoverflow.co/2026/technology/data),
**49.3%** of 13,648 respondents named missing context among the AI mistakes
that cost them or their team the most time in the past year.

## Quick start

> **Upgrading?** This release removes `ratifypoint report`. Version 2026.12.3 stores need no migration. Upgrade teammates before sharing records with new fields. See the [compatibility and rollback guide](https://github.com/RatifyPoint/ratifypoint/blob/main/docs/installation.md#existing-projects) before installing.

You need Python 3.11+, [uv](https://docs.astral.sh/uv/getting-started/installation/)
and either [Codex CLI](https://developers.openai.com/codex/cli/) or
[Claude Code](https://code.claude.com/docs/en/quickstart). One client is
enough. The native integrations have been tested on Linux.

**1. Install once** in your terminal.

```sh
uv tool install ratifypoint
```

**2. Connect your client.** Use a new folder outside your projects so the
example rule stays separate from your work.

| Client | Terminal command | In the example folder |
| --- | --- | --- |
| Codex CLI | `ratifypoint install codex` | Start `codex`. Review and trust the RatifyPoint hooks in `/hooks`, allow MCP confirmation dialogs and start a fresh session. |
| Claude Code | `ratifypoint install claude-code` | Start a fresh `claude` session. The plugin loads the project context. |

**3. Save one rule.** Paste this into the chat.

> Save a rule in RatifyPoint's personal default store for this project only.
> Count an order as a sale only when delivered, because paid orders can still
> be cancelled.

Review the wording, destination and scope. Choose **Save**, **Request changes**
or **Skip**. Only **Save** writes the rule.

**4. Try a fresh chat in the same folder.** Use the same client or switch
to another connected client on this computer. Leave the rule out of your request.

> Write one line for our weekly report. Of 120 orders, 110 were paid and
> 97 were delivered. How many sales did we make, and why?

Look for **97 sales** and an explanation based on delivery. To see the rule
yourself, run `ratifypoint get_context` in that folder.
[Having trouble?](https://github.com/RatifyPoint/ratifypoint/blob/main/docs/installation.md#troubleshooting)

## Use it in your project

Start with the last correction you had to make twice. Tell your agent
where it applies and why. Use paths that exist in your project.

| You want to… | Ask your agent |
| --- | --- |
| Save a local exception | “Keep the old column names in `exports/` because our partner imports them by name. Save that rule for this folder only.” |
| Recover a decision | “Why did we keep the old export format? Show me the decision and who recorded it.” |
| Check a change | “Which rules apply to `exports/orders.csv`? Flag any conflicts.” |
| Revise a rule | “Our partner now requires the new names. Show me the proposed change to the export rule.” |

New records go to your personal `default` store unless you name a different
destination. [Everyday guide and confirmation example](https://github.com/RatifyPoint/ratifypoint/blob/main/docs/everyday-use.md)

## Where it helps

| Who benefits | What you can do |
| --- | --- |
| [You](https://github.com/RatifyPoint/ratifypoint/blob/main/docs/use-cases/README.md#for-you) | Return to code months later and find out why a seemingly redundant check is there. |
| [Your agents](https://github.com/RatifyPoint/ratifypoint/blob/main/docs/use-cases/README.md#for-agents) | Give parallel agents the same API contract while keeping export rules out of unrelated UI work. |
| [Your team](https://github.com/RatifyPoint/ratifypoint/blob/main/docs/use-cases/README.md#for-teams) | Give a new hire and their agent access to project decisions from the first assignment. |
| [Your company](https://github.com/RatifyPoint/ratifypoint/blob/main/docs/use-cases/README.md#for-companies) | Share standards across repositories and compare changes against the applicable rules. |

## How it works

Keep your `AGENTS.md` or `CLAUDE.md` for instructions you always want in
view. Use RatifyPoint when a decision needs a scope, a history or a way
to reach another agent.

1. **You approve the changes.** Review a decision and its dependent rules
   together. RatifyPoint keeps earlier versions so you can ask what applied
   at a particular time and what the team had recorded by then.
2. **Sessions and subagents get project context.** Codex and Claude Code
   hooks supply project-wide rules, risks, open questions and pointers
   to other records.
3. **The agent looks up details as needed.** It can search by topic and
   request rules for the files it plans to change. A more specific rule
   takes precedence over a broader one.

## Find a passage from a meeting or specification

Ask “Where did we discuss changing the definition of a sale? Quote the
passage.” RatifyPoint can search a [local archive](https://github.com/RatifyPoint/ratifypoint/blob/main/docs/everyday-use.md#find-the-source).
You decide whether a proposal in the notes becomes a rule.

To search a folder that already exists on your machine, connect it to a store.

```sh
ratifypoint archive connect "$HOME/Notes/Team" --store default --name team
```

The personal `default` store applies across projects unless excluded. For project-specific notes, use the project store shown by `ratifypoint store list`. Each teammate connects their own local copy.

Search covers approved knowledge and archive documents. Results show
confirmed terms separately from source quotations. Try a distinctive name
or put an exact phrase in double quotes. Ask for the full document when a
quotation shows only part of the requirements.

The MCP server indexes files locally while it runs and catches up on restart.
Installation includes the multilingual model for offline search. Reading a
quotation checks that the file still matches the indexed revision.
[Formats and indexing](https://github.com/RatifyPoint/ratifypoint/blob/main/docs/REFERENCE.md#archive)

### Extract knowledge from the archive (experimental)

Ask your agent to “Extract the decisions and outstanding questions from
`Calls/Monday.md` in the connected `team` vault, store `default`. Check
them against the current project and show me the proposed changes.”
Indexing alone never starts extraction. Your agent reviews the material in
batches, which uses model tokens and can miss or misinterpret decisions. The archive file
stays in place. Review the evidence, dates, conditions and paths in each
confirmation dialog. Only approved changes enter project memory.

[Extraction and review](https://github.com/RatifyPoint/ratifypoint/blob/main/docs/REFERENCE.md#archive-extraction) explains how
to resume a run, handle changed sources and work with the CLI.

## Share records with your team

[Create a team store](https://github.com/RatifyPoint/ratifypoint/blob/main/docs/team-setup.md) and ask your agent to save the
rule there. Commit the reviewed records with your code. A teammate who
pulls the change and starts a new session with RatifyPoint gets the shared
project context. [Use one standard across repositories](https://github.com/RatifyPoint/ratifypoint/blob/main/docs/organization.md)

## Privacy and verification

RatifyPoint keeps records in local files. You choose what to share through
Git or another sync tool. Your AI client can send context to its model
provider. Keep secrets out of records and connected sources.

Use `ratifypoint get_context path/to/file` to inspect the guidance that
applies to a file now. Review the actual change against the relevant
conditions and exceptions. [Storage and privacy](https://github.com/RatifyPoint/ratifypoint/blob/main/docs/privacy.md)

## Guides

[Installation and updates](https://github.com/RatifyPoint/ratifypoint/blob/main/docs/installation.md) · [Other MCP clients](https://github.com/RatifyPoint/ratifypoint/blob/main/docs/installation.md#other-mcp-clients) · [CLI and MCP reference](https://github.com/RatifyPoint/ratifypoint/blob/main/docs/REFERENCE.md) · [Architecture](https://github.com/RatifyPoint/ratifypoint/blob/main/docs/ARCHITECTURE.md) · [Releases](https://github.com/RatifyPoint/ratifypoint/releases)
