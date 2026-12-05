# RatifyPoint architecture

How the code is organized, for someone who changes it. What the product does is in
the [README](../README.md); formats, tools and texts are in the
[reference](REFERENCE.md).

## 1. Boundaries

RatifyPoint is deterministic. It checks the form of records, stores them as files,
compares them mechanically (repeats, conflict keys, the fingerprint of the
knowledge) and builds texts for the agent. It never interprets meaning: the user
states knowledge, the agent prepares records, the user confirms, Git keeps history
and shares the shared-mode records. There is no daemon, index, cache, database,
telemetry or log; every call reads the files again.

Three kinds of processes run the same code:

| Process | Started by | Lives | State in memory |
|---|---|---|---|
| `ratifypoint mcp serve` | the client, once per session (stdio) | the session | the current request and read-only cleanup progress |
| `ratifypoint hook session-start` | the client, at a session or subagent start | one call | none |
| `ratifypoint install\|uninstall\|status\|show\|report` | a person | one call | none |

The project root is the Git root of the folder the process started in, found once.
Outside Git the server answers every call with an error and the hook stays silent.

## 2. Layers

| Package | Imports |
|---|---|
| `model` | nothing of RatifyPoint |
| `integrations` | only the version (`ratifypoint.__version__`) |
| `knowledge`, `storage` | `model` |
| `delivery` | `model`, `knowledge` |
| `presentation` | `model`, `knowledge`, `delivery` |
| `commands` | all of the above except `integrations` |
| `adapter` | `commands`, `model`, `storage` |
| `hooks` | `commands`, `delivery` |
| `status`, `show`, `report` | `commands`, `delivery`, `integrations`, `model`, `storage` |
| `cli` | `adapter`, `hooks`, `integrations`, `status`, `show`, `report` |

No package imports one listed below it in this table.

| Package | Responsibility |
|---|---|
| `model` | The nine kinds and their fields (`FORM`), the form check, ids, scopes and patterns. Pure functions. |
| `knowledge` | Rules over several records: repeats and the weight of kinds, conflict marks, closed questions, broken links, the fingerprint of the knowledge and hand edits, secrets, effective lifecycle and related-record review. Pure logic. |
| `storage` | Where files live: the project (root, main worktree, mode), record files, `settings.json`, `.git/info/exclude`. Lines about damaged files instead of failures. |
| `delivery` | What the agent receives: the start context and the answer by paths. |
| `presentation` | Texts of `get_record`, `search_records`, `get_record_form`, a record in words for windows and answers, and the list of input errors. |
| `commands` | One method per MCP tool over a `Session` (the project and its records): reading, `Saver`, `Editor`, `Initializer`, `Cleaner`. Windows go through `Session.ask(Window) -> Answer`, which rejects unavailable or invalid confirmation before writes. |
| `adapter` | The MCP server on the official SDK (low-level `Server`, stdio): tool list, calls one at a time, elicitation forms, structured JSON and `isError` results. Checks tool names and unknown arguments; commands validate their inputs. |
| `hooks` | The start hook of Claude Code and Codex: JSON in, JSON out, silent on any error. |
| `integrations` | The plugin files of each client and their registration with the client's own commands. |
| `status`, `show`, `report`, `cli` | `ratifypoint status`, `show` (the knowledge as the agent gets it), `report` (whether agents asked for a file's records before changing it, from the clients' session logs) and the command line. A hook never imports the MCP SDK, so it starts in about 0.06 s. |

Each package has a `README.md` with its inputs, outputs and main
logic.

## 3. Main flows

**Save.** `adapter` passes one record to `Saver.save`. The record is checked in
full (`model.form_errors`, `knowledge.secrets_in`, the set-up, paths, links), then
checked for duplicates. A direct MCP form presents the complete record. Only an
accepted Yes response reaches `commands.versions.create`, which sets the id,
author, time, knowledge fingerprint and related-review snapshot, then atomically publishes the JSON file.
The answer includes the saved record. Unavailable or declined forms return an
error without writing; there is no chat confirmation or pending batch.

**Change.** `Editor.edit` plans one operation, presents its exact changes, obtains
direct confirmation and verifies that the source records have not changed.
A new version is
a new file; in the old file only service fields change: the state (`replaced`,
`outdated`, `active`) with `state_changed`, `answered_by`, `marks`, and the
`knowledge_hash` when the user confirms a hand edit; `areas` and `related` are
not part of the knowledge and change in place. Knowledge in a saved file is never
rewritten, so a changed knowledge field always means a hand edit. A field kept from
an earlier version (`source`) stays in the old file and is not copied to the new
version.

**Deliver.** `Session.context()` reads the records and builds a `Context`;
`knowledge.Lifecycle` determines effective states, scheduled replacement dates,
closed questions and delivery eligibility. Delivery, search, cleanup and report
share this dated view; future knowledge retains its marker. The start context renders those for
the whole project and counts the others; the answer by paths renders the records
that `model.applies` to a path, with their scopes.

## 4. Tests and checks

Behavior is verified only by the complete functional run in
`scripts/functional_run.py`: real CLI processes, MCP stdio, generated input, Git,
files, hooks, server restart and readback. It covers local and shared storage,
confirmation failures, every edit action, typed profiles, field selection, related
review, scheduled replacements and question closure.
An optional installed 1.x executable exercises creation and migration of legacy
profiles. Native confirmation windows in Codex and Claude Code require a separate
run in those clients; generated MCP responses do not verify their UI. Isolated
tests, mocks and stubs are not used.

```bash
uv sync --locked --group dev
uv run ruff check .
uv run ruff format --check .
uv run mypy src scripts
uv run python -m compileall -q src scripts
uv run python scripts/functional_run.py
uv build
uv run twine check dist/*
uv run check-wheel-contents dist/*.whl
```

CI builds the wheel and source distribution once per run. It installs the wheel in a clean environment on Python 3.11 through 3.14 and runs the complete functional workflow against each installation. The GitHub release and PyPI use the same distribution files.
