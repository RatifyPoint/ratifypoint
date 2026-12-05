# Changelog

## 3.0.4

- Publish the Python package on PyPI for installation with pip and uv.
- Include the public user guide and the full Apache 2.0 license in both
  distributions. GitHub and PyPI receive the same verified release files.

## 3.0.3

- Launch plugin MCP servers and start hooks through the absolute CLI path of the
  installing Python environment. Codex and Claude Code no longer need that
  executable's directory in their `PATH`; shell hook paths are quoted.
- Validate the CLI and prepare plugin contents before replacing an existing
  integration. Installation output identifies the selected executable.

## 3.0.2

- Report invalid UTF-8 in record or settings files without losing readable
  project context. Extend the complete recovery workflow to cover both files.

## 3.0.1

- Serialize record writes across MCP processes. Recheck the approved source
  records inside the lock so concurrent replacements cannot both succeed.
- Reject an approval if its Git branch or committed revision changed while the
  confirmation was open.
- Resume interrupted replacements from an approved write journal in Git metadata.
  Recovery checks every affected file before writing and stops if the checkout
  or file contents changed independently. This covers process termination, not
  a guarantee against power loss or arbitrary external Git/file writes.
- Validate persisted record structure and report damaged files while keeping
  healthy knowledge readable. Preserve existing fingerprints and history.
- Add complete runtime workflows for concurrent clients, branch changes,
  worktrees, merge conflicts, damaged files, abrupt termination and recovery.

## 3.0.0

- **Related knowledge review.** `related` replaces `see_also` in forms, records
  and links. Cleanup flags changes to the linked record or its later versions,
  including manual edits, retirement, restoration and effective dates. The user
  decides whether the referring record needs an update; no automatic invalidation.
  Confirming a record acknowledges the reviewed versions without creating review
  loops. Existing links without a review snapshot need one initial review.
- **Scheduled replacements.** An old version stays current until its successor
  takes effect, subject to its own expiry. Future versions retain their explicit
  date marker. Context, search, cleanup, question closure and delivery reports
  share the same date-based selection. Future answers do not close questions early.
- **Breaking record field rename.** Before using 3.x, migrate all record files
  from `see_also` to `related` and set `format_version` to 3. Preserve stored
  knowledge hashes, approvals and history. Old-schema files produce an explicit
  migration warning; there is no compatibility alias. Back up first and use a
  separate migration script outside the repository.
- **Functional verification.** The complete real MCP run includes linked-record
  review, future replacements, successor chains, manual edits and server restart.

## 2.1.1

- **Preserve conditions when reading knowledge.** Project-wide context and its
  title index retain scope exclusions. Indexed records retain their warnings.
- **Consistent trust and lifecycle warnings.** Search, full records, historical
  versions and selected fields show manual-edit, replaced, outdated, closed,
  future-date and expiry warnings. Selected-field responses add `warnings` per
  record without changing the requested JSON values.

## 2.1.0

- **Ranked local search.** Questions can match some of their words. Unicode
  normalization, case folding and punctuation splitting feed BM25 ranking over
  knowledge, tags and scope paths. Results stay in relevance order across kinds;
  empty queries browse newest first. No new dependencies or external services.
  Search's 50-result limit never limits scope delivery.
- **Evidence of context delivery.** Path context responses include a compact
  receipt with record ids and SHA-256 revisions of the actual source records.
  Receipts stay in the clients' existing logs; no separate journal is created.
- **Honest coverage reports.** Only successful tool results establish delivery
  and edits. Reports compare current applicable versions against received ones;
  legacy responses and changed versions are unverified. Expired and answered
  records are excluded by the same selection used by delivery. The report does
  not reconstruct past policy or claim the agent followed the rules.
- **Complete functional verification.** Real MCP lifecycles cover ranked search,
  Unicode, expiry, exclusions, answered questions, version receipts and delivery
  of more than 50 scoped records. A separate full run uses authenticated Codex
  and Claude Code to produce real edits and report evidence.

Update the installed package and plugins, then start fresh client sessions.
Earlier logs remain readable but cannot establish exact delivered versions.

## 2.0.0

- **Direct user confirmation only.** Codex and Claude Code both use MCP forms.
  Complete save contents or the edit diff are included before approval.
  Unavailable, declined, cancelled and malformed replies write nothing.
  Removed chat mode, agent-supplied approvals and pending batches.
- **One operation per call.** New MCP tools are `save_record(record)` and
  `edit_record(edit)`. Old plural tool names and `confirm` arguments are rejected.
  `init_project()` accepts no arguments and collects both settings directly.
- **Open JSON profiles.** The agent chooses property keys and nesting. Values
  retain JSON types. Existing string-pair profiles stay readable, and replacements
  retain the original record and history.
- **Selective reading.** `get_record(fields=["/properties/cpu"])` returns typed
  values in structured JSON; missing paths are errors.
- **Complete functional verification.** Real CLI and MCP lifecycles cover local
  and shared storage, refusals, profile round trips, edits, restart, hooks and
  optional migration from an installed 1.x server.

This release changes the MCP contract. Update installed plugins and start fresh
client sessions. Codex must permit MCP elicitation; see README for the granular
policy that enables these dialogs without enabling other approval categories.


## 1.1.9

- **Reliable Codex confirmation.** The Codex plugin uses
  `ratifypoint mcp serve --confirmation chat`: the agent shows the proposed
  changes, waits for the user's answer, and passes it in `confirm`. This avoids
  silently declined MCP windows under `approval_policy = "never"`.
- **Clear edit outcomes.** Matching fields return `unchanged` without a window
  or a new version. Explicit keep/cancel answers and client declines identify
  their cause instead of returning `kept: nothing changed`. Tool instructions
  include an exact replacement example and tell agents not to guess another
  format or retry a declined confirmation.
- **Validate window responses.** Missing content, unknown choices and invalid
  text cannot approve a save or edit. The remaining batch stops and completed
  changes remain visible in the result. Setup can continue through chat when
  its second window fails, and restarting setup clears stale pending answers.
- **Full functional verification.** CI runs the CLI server over stdio with the
  official MCP client and generated projects, through setup, saving, editing,
  cancellation, history and restart. No isolated tests or replacement components.

After upgrading, run `ratifypoint install codex` and/or
`ratifypoint install claude-code`, then restart the corresponding agents.

## 1.1.8

- **`ratifypoint show`** prints the project's knowledge as the agent gets it: the
  start context and every record for folders and files with where it applies.
  `ratifypoint show app/pay.py` prints what the agent gets for that file.
- **`ratifypoint report`** reads the session logs Claude Code and Codex keep on
  your computer and tells you how often agents had a file's records before they
  changed it, per client, with the edits that missed them. Only sessions that got
  RatifyPoint's start context count. `--since YYYY-MM-DD`, the last 7 days by
  default. Nothing is stored or sent.
- **A cleanup about duplicates and contradictions.** Three passes: records to
  doubt, duplicates and contradictions, open questions. Records to doubt now
  include a record whose file changed in Git more than a day after it was saved
  or last confirmed: the code may have moved on. `edit_records confirm` now means
  "checked, still correct" for any record. Pairs worded alike are pointed out in
  their scope. The pass of similar areas is gone.
- **Open doubts are shown where a rule applies.** An open question linked to a
  record by `see_also` puts `Open question: <id>.` next to that record in the
  start context, path answers and search until it is answered. A contradiction
  the user can't decide yet becomes such a question.

## 1.1.7

- **You confirm the version you saw.** An approved edit is applied only if its
  records did not change after you were asked; if another session or a hand edit
  changed one meanwhile, nothing changes and the agent is told to read it again.
- **Expired records are marked in search.** `search_records` found an active
  record past its `effective_until` as if it were in effect, while the context
  left it out; it now ends with `Expired on <date>: not delivered.`

## 1.1.6

- **One role per tool.** `get_project_context(paths)` gives the records that apply
  to the files you will change; `search_records(query, kinds, states)` finds
  records anywhere in the project by words. The words match the text, the tags and
  the scope paths, so `"epg"` finds the records of `app/services/epg.py` and
  `"app/services/"` those of everything inside the folder.
- **`search_records` has no `path` and no `areas`.** `path` repeated
  `get_project_context`, and agents used it to explore a topic and got nothing for
  a folder; the words already match the tags.
- **Unknown arguments are errors.** An argument a tool does not have, such as the
  old `path`, gives `path: unknown argument. Fix: use query, kinds, states.`
  instead of being ignored.

Run `ratifypoint install claude-code` and `ratifypoint install codex` again after
upgrading.

## 1.1.5

- **A topic before the files.** When a task names a topic ("deal with EPG") and
  the files are not known yet, the agent is pointed to `search_records` with
  words: the empty answer for a folder and the description of `search_records`
  now say so. Words match the knowledge and the scope paths, so "epg" finds the
  records of `app/services/epg.py` too.

## 1.1.4

- **Fixed:** `search_records` with a folder path still explained the folder rule
  when its other filters (kinds, words, areas, states) emptied the answer, as in
  `{"path": "app/services/ssp/", "kinds": ["question"]}`. The note now comes
  only when no record applies to the folder at all.

## 1.1.3

- **The folder note only for a folder.** An empty answer of
  `get_project_context` or of `search_records` with a path explains that a folder
  gets only its own records only when a requested path is a folder. For a file,
  or a search emptied by its other filters, the empty answer is plain.

## 1.1.2

- **A firm rule for asking.** The server instructions, the description of
  `get_project_context` and the start context now say the same: before you edit
  or create any file, call `get_project_context` with the paths of all files you
  plan to change in this step, unless you already did for these paths in this
  conversation. Before, the agent was told to call it "when you know which files
  you will change".
- **An empty answer for a folder explains itself.** A folder gets only the records
  that apply to the folder itself, not those of the files inside it; the empty
  answer of `get_project_context` and of `search_records` with a path now says so
  and asks for the paths the agent will change.

Run `ratifypoint install claude-code` and `ratifypoint install codex` again after
upgrading.

## 1.1.1

Knowledge comes from you, and the agent gets what applies to the files it
changes.

- **You are the source.** RatifyPoint no longer collects knowledge from files:
  you state a rule or a decision, the agent formats it, you confirm. When you say
  something in a conversation that should hold for future work, the agent may
  offer to record it.
- **Setup asks two questions.** `init_project` asks only where to keep the
  records and their language; the project starts empty and fills up as you
  work. No blocks, no import of instruction files, manifests or documents.
- **Project knowledge only.** Personal records for this project and for all
  projects are gone; keep your own habits in your agents' instruction files.
  Old files in `.ratifypoint/personal/` and `~/.ratifypoint/personal/` are no
  longer read.
- **No sources.** Records have no `source` field: no quotes, no file
  fingerprints, no `DO NOT TRUST` for a changed file, no hiding of what a client
  loads itself, no notes about changed instruction files, no `skip_changes`.
  Old records keep their `source` as it is; a record edited by hand is still
  marked `DO NOT TRUST`.
- **A short start context.** At the start the agent gets the records for the
  whole project and one line counting the records for folders and files; no
  folder index, no import notes, no language line (it comes with the form).
- **Records for the files you change.** The touch hook is gone. When the agent
  knows which files it will change, it calls `get_project_context` with their
  paths and gets the records that apply to them — of each file and of every
  folder above it — each with where it applies, without the records for the
  whole project. `search_records` filters by path the same way.
- **A window of three lines per record:** what it is, where it applies and its
  essence, with Yes / Skip / Change; Change asks what to change. After you
  confirm, the agent shows you the saved records in full.

Run `ratifypoint install claude-code` and `ratifypoint install codex` again after
upgrading: the plugin drops the touch hook.

## 1.1.0

Fixes from the first live runs in Claude Code and Codex.

- **Windows you can read.** Claude Code shows only the first 3 lines of a window,
  so each window now has a short head (`#3 rule: <title>`,
  `Project · applies to app/`) and its content in the field below, shown in full
  in both clients: a group lists its record titles by scope; a record shows its
  statement, its fields in words, `Source: <file>:<lines>` and its tags. No JSON,
  no quotes. Choices have plain titles: Save all / Review one by one / Skip all;
  Yes / Skip / Change.
- **Decline skips, Esc stops.** Declining a window skips only its group, record or
  edit, and the next window comes; Esc stops the rest. Before, declining one
  group dropped every group after it.
- **Setup can't be skipped by the agent.** `init_project` takes `mode` and
  `language` only as the user's answers to its own questions; to change them, run
  the setup again. While a setup runs, every `save_records` answer reminds the
  agent of the next block, and the agent sends all records of a block in one call.
- **Better records from setup.** The agent is told not to record comments,
  generated markers, `@path` imports, instructions about RatifyPoint or other
  memory tools, or one client's own tools and hooks; one record is one
  requirement with the shortest quote; a title carries the knowledge; manifests
  give only what the file alone does not show; documents give what an agent must
  know before reading them, not a retelling, scoped to the folder they describe;
  a contradiction with the code becomes an open question. Documents show what is
  already recorded from them, so a stopped setup continues by running it again.
- **Cleanup checks quality and reports.** Pass 3 also asks which records are not
  knowledge, fit one client only or hold several requirements, covers single
  records, and no longer repeats the same set of records; empty passes are named,
  and the end counts the items of every pass.
- **You see that RatifyPoint works.** At a session start the client shows one
  line: how many project and personal records the agent got, that the project is
  not set up, or why there is no context.
- **`./` is the whole project** in records too. A scope `./` is stored as
  `project`; `./app/` or `.` is an error instead of a record that applies nowhere.
- **Fixed:** changing a record imported from a file (`edit_records replace`
  without a new source) failed with `source.files[1].hash: set by RatifyPoint`.
- `status` names both versions when the plugin files are out of date.

Run `ratifypoint install claude-code` and `ratifypoint install codex` again after
upgrading.

## 1.0.1

- **Forbidden rules read as forbidden.** A forbidden rule's line now starts with
  `Forbidden:`; before, only its statement was shown, and a statement that names
  the forbidden action read as an order to do it.
- **Hooks give everything.** Touching a file gives all records of its folders
  however many there are, instead of a pointer line over 10,000 characters. The
  Codex plugin sets `additionalContextLimit: 0`, so Codex passes hook text in
  full; in Claude Code a text over 10,000 characters starts by asking the agent to
  read the file it was saved to. Run `ratifypoint install codex` again to update
  the plugin.
- **The project scope is shown as `Scope: ./ (project level)`** instead of
  `Scope: project`. Records keep `"project"` in `scopes`.

## 1.0.0 — first release

- **Records.** Nine kinds — rule, recommendation, decision, ADR, fact, risk,
  procedure, question, profile — as JSON files, one per record, in
  `.ratifypoint/records/<kind>/`. Scopes are paths from the project root or
  `.gitignore`-style patterns. Ids are readable: `rule-run-tests-with-make-1a2b`.
- **Personal knowledge** of any kind, for one project or for all projects, kept
  outside Git.
- **Storage modes.** Shared (records go to Git) or local (hidden by
  `.git/info/exclude`), chosen at setup and switched with `init_project(mode)`.
- **Eight MCP tools:** `get_project_context`, `get_record`, `search_records`,
  `get_record_form`, `save_records`, `edit_records`, `init_project`,
  `clean_memory`, on the official MCP Python SDK.
- **Confirmation** of every save and change by the user, in elicitation windows
  or through the agent; each decision is applied at once.
- **Delivery in three levels:** the start context by a hook on every session
  start, folder records by a hook on the first touch of a file, the rest on
  request. Records the client already loads from its own instruction files are
  not repeated.
- **Instruction files** (`CLAUDE.md`, `AGENTS.md`, global files) are imported with
  quotes; a changed or removed quote marks the record `DO NOT TRUST`, and a cleanup
  finds files that say things differently.
- **Memory cleanup** in portions with one question per item: outdated records,
  open questions, duplicates and contradictions, changed source files.
- **CLI:** `install` and `uninstall` for Claude Code and Codex (a plugin with the
  server and hooks in a local marketplace per client), `status`, `mcp serve`,
  `hook`.
- **Problems in the data** (damaged files, merge conflict markers, broken links)
  are reported to the agent and by `ratifypoint status`; work continues with
  everything readable.
