# RatifyPoint reference

What RatifyPoint stores, which tools it offers and what the agent receives. For
installation and everyday use see the [README](../README.md); for the code see
[ARCHITECTURE](ARCHITECTURE.md).

## 1. Records

A record is one JSON file. The knowledge comes from the user; the agent fills in
the fields; RatifyPoint sets the service fields; the user confirms every save and
every change.

### 1.1. Fields of every record

| Field | Value |
|---|---|
| `kind` | `rule`, `recommendation`, `decision`, `adr`, `fact`, `risk`, `procedure`, `question`, `profile` |
| `title` | one line, up to 120 characters: the knowledge in a few words, with its key value (indexes show only the title) |
| `statement` | the essence, up to 1,000 characters: one requirement or one piece of knowledge, only what the user stated or confirmed |
| `scopes` | 1–32: `./` (the whole project), a folder (`app/`, everything inside it), a file (`app/pay.py`) or a `.gitignore`-style pattern (`**/docs/`, `**/*_test.py`) |
| `exclusions` | 0–32 paths or patterns where the record does not apply |
| `areas` | 0–5 topic tags; they help search and never change where a record applies |
| `additions` | details for `get_record`, up to 20,000 characters |
| `effective_from`, `effective_until` | dates; after `effective_until` a record is not delivered; before `effective_from` it is delivered with `Effective from …` |
| `question_id` | the open question this record answers; the question counts as closed while the answer is in effect |
| `related` | 0–10 ids of related records |

Except for open profile JSON values, every other text field holds up to 1,000 characters; in lists, each item. A path in
`scopes` and `exclusions` must exist when the record is saved; a pattern is not
checked. `./` is stored as `project`; any other path starting with `./`, and `.`,
is an error.

Records saved by RatifyPoint 1.1.0 and earlier may have a `source` field (where the
record came from, with quotes and file fingerprints). It is kept as it is and no
longer read; a new version of such a record has none.

### 1.2. Fields of each kind

| Kind | Required | Optional |
|---|---|---|
| `rule` | `type`: `required` or `forbidden` | `when`, `why`, `how_to_verify` |
| `recommendation` | — | `when`, `why`, `when_to_deviate` |
| `decision` | — | `decided_by` |
| `adr` | `context`, `decision_drivers` (1+), `chosen_option`, `rationale`, `consequences` (`positive` 1+, `negative` 1+); `options` (2+, each `name`, `pros` 1+, `cons` 1+) or `no_alternatives_because` | `decided_by` |
| `fact` | `known_how`: `verified`, `user-stated`, `agent-inferred` or `assumption`; `observed_at` when `verified` | `observed_at`, `key`, `value` |
| `risk` | `likelihood`, `impact`: `low`, `medium` or `high` | `mitigation` |
| `procedure` | `trigger`, `steps` (1–50, up to 500 characters each), `expected_result` | `preconditions`, `abort_when`, `must_not`, `rollback` |
| `question` | `until_answered` — what to do until there is an answer | `resolution_criteria`, `ask` |
| `profile` | `entity_type` in lower case (`person`, `server`, `environment`, `service`, `site` or your own), `entity_name`, `properties` (a non-empty JSON object; the agent chooses keys and nesting) | — |

`get_record_form` returns the same form for the agent, with a short example and the
language to write in.

### Profile values and field selection

`properties` is an open JSON object. RatifyPoint defines no CPU, RAM, server or
service schema: the agent chooses keys and nesting for the entity. JSON values
retain their types; non-finite numbers are rejected. Put measurable values and
their dates or caveats in separate keys, without encoding JSON inside strings.

One profile describes one identifiable entity with its parameters, access method
and restrictions. Search for the same entity before creating a profile. To extend
an existing entity, read its current record with `get_record`, then propose
`edit_record`. A supplied `properties` object replaces the whole object, so
preserve unchanged properties. Include the entity name or alias in the title
because the start index shows titles only. Store access instructions, never
passwords or tokens.

The form's server example includes the address, environment, SSH alias, CPU,
memory and a restriction. A database connection can use `entity_type: service`:

```json
{
  "kind": "profile",
  "title": "Staging database connection orders-stage",
  "statement": "The orders-stage connection accesses the staging orders database.",
  "entity_type": "service",
  "entity_name": "orders-stage",
  "properties": {
    "engine": "PostgreSQL",
    "environment": "stage",
    "database": "orders",
    "access": {
      "method": "IDE data source",
      "name": "orders-stage"
    },
    "restrictions": ["Read-only queries."]
  },
  "scopes": ["./"]
}
```

These keys and values are illustrative, not a required database schema. Recording
this knowledge does not establish a connection or authorize infrastructure work.
Profiles can also describe people, resources, environments, other services and
sites; custom lower-case entity types remain allowed.

Measurements retain JSON number types, for example:

```json
{"properties": {"cpu": {"cores": 48, "threads": 96}, "memory": {"bytes": 134721630208}}}
```

Optional `get_record.fields` is a non-empty list of RFC 6901 JSON Pointers:

```json
{"ids": ["<profile-id>"], "fields": ["/properties/cpu", "/properties/memory/bytes"]}
```

The result has `records: [{id, fields: {"/requested/path": <JSON value>}, warnings}]` and
`problems`, in both MCP structured content and JSON text. Numbers, false, zero
and null are retained. Array indexes start at 0; keys escape `~` as `~0` and `/`
as `~1`. A missing path is an error. Do not combine fields with details/history;
omit fields to read the usual full record. Legacy name/value lists remain
readable, including numeric JSON Pointer indexes. A replacement uses the new
object format; old versions and their knowledge fingerprints are preserved.
`warnings` is a list of strings about trust, lifecycle and effective dates,
present even when those fields were not requested; an empty list means no such
warnings. Full records and history retain these warnings too.

### 1.3. Service fields

Set by RatifyPoint: `id`, `author` (`user.name` and `user.email` from Git),
`producer` (the client's name), `confirmation` (`elicitation` — the user answered
a direct MCP window; legacy records may contain `agent`), `created_at`, `state`, `replaced_by`,
`replaces`, `answered_by`, `marks`, `state_changed` (who, when, how),
`knowledge_hash` (the fingerprint of the knowledge) and `format_version`.

**Id:** `<kind>-<first words of the title>-<4 random characters>`, for example
`rule-run-tests-with-make-1a2b`; a title with no Latin letters or digits gives
`<kind>-<6 random characters>`.

**States** in the file: `active`; `replaced` (a newer version exists); `outdated`
(deleted — not delivered, the file stays). A question is **closed** while an
record in effect answers it — through that record's `question_id` or the question's
`answered_by` (`edit_record close`); if the answer stops being in effect, the
question is open again. Future and expired answers do not close it.

**Scheduled replacement.** Saving a replacement immediately records the version
link, but the predecessor remains current until the replacement's `effective_from`
(or its creation date, when no later start is set). The predecessor's own
`effective_until` still applies. The date boundary uses the machine's local date;
`effective_until` includes that date. Future versions are also delivered, marked
`Effective from …`, so the agent can distinguish plans from current requirements.

If a future version is replaced again, the first successor to take effect retires
its predecessors. Update the latest pending version to reschedule it. Deleting a
replacement does not restore an earlier version; restoration requires an explicit
confirmed action. Full record details and search states show the effective state;
`get_record` with `/state` returns the stored state with lifecycle warnings.
This is current-date selection, not a historical or bitemporal query API.

### 1.4. Where a record applies

A record applies to a path when the path is in one of its scopes and in none of
its exclusions: a folder scope covers everything inside it, a file scope that
file, a pattern follows `.gitignore` rules. For a path the agent gets the records
that apply to it — those of the file and of every folder above it; a deeper scope
overrides a broader one. A record of a file does not apply to its folder.

### 1.5. Repeats and conflicts

A **repeat** is a record with the same essence, the same scopes and exclusions and
overlapping periods in effect, whatever the kind; case, spaces and a final dot do
not matter. A repeat is not saved: either `already recorded`, or the agent is asked
to merge both into one version through `edit_record replace`, keeping the stronger
kind: rule, ADR, decision, recommendation, procedure, fact, risk, question. A
profile repeats one with the same type and name.

A **conflict mark** is put mechanically: two facts currently in effect with one `key` and
different values, or two profiles of one entity with different values of a
property, sharing a scope; or two versions replacing the same record. RatifyPoint
does not choose; the user does in a cleanup (`not_conflict` removes the mark).

## 2. Files

| Path | What |
|---|---|
| `.ratifypoint/records/<kind>/<id>.json` | the project's records |
| `.ratifypoint/settings.json` | the project is set up; `{"language": "…"}` |
| `~/.ratifypoint/integrations/<client>/` | the plugin written by `ratifypoint install` |

**Modes.** Shared: `.ratifypoint/` is in Git; every worktree has its own records
from its branch. Local: the line `/.ratifypoint/` in `.git/info/exclude` hides it
from Git, and records of all worktrees live in the main worktree.

RatifyPoint 1.1.0 and earlier also kept personal records in
`.ratifypoint/personal/` and `~/.ratifypoint/personal/`; they are no longer read.

**Upgrading to 3.x.** Back up `.ratifypoint/records/`, rename `see_also` to
`related` in every record (including replaced and outdated records), and set
`format_version` to 3. Keep all other values, including `knowledge_hash`, unchanged.
The link field and format version are excluded from the knowledge fingerprint;
a rename must not approve an existing manual edit. Use the separately prepared
migration script with its preview and backup modes. Version 3 refuses old-schema
records with a migration warning rather than silently dropping their links.
Update the package and plugins together and start fresh client sessions.

**Editing by hand** is allowed. A changed knowledge field makes the record
`DO NOT TRUST` until the user confirms it (`edit_record confirm`); `areas`,
`related` and the service fields are not part of the knowledge.

## 3. MCP tools

The server speaks MCP over stdio in the handshake era (`initialize`); a client that
first probes the 2026-07-28 era falls back to it, so confirmation windows reach
the user as requests in the middle of a call. The project root is the Git root of
the folder the client started the server in. Every answer is one text block; an
error is a result with `isError: true`. Input errors come as a list:

```text
2 errors. Fix and call again.
#3 when: 1240 chars, limit 1000. Fix: shorten to 1000 chars or less.
#5 scopes[2]: path "src/billng/" does not exist. Fix: use an existing path or a path pattern.
```

An argument a tool does not have is an error too: `path: unknown argument. Fix:
use query, kinds, states.`

| Tool | Input | When to use and result |
|---|---|---|
| `get_project_context` | `paths` (0–10) | when start context is missing or before editing or creating files; without paths — project-wide records and a count of scoped records; with paths — applicable scoped records, without those for the whole project; read relevant indexed records with `get_record` |
| `get_record` | `ids` (1–20), `details`, `history`, `fields` | read details of listed or found records or read before editing; full records by default, including profile parameters and restrictions; `details` adds metadata, `history` adds version summaries, `fields` selects exact JSON values |
| `search_records` | `query`, `kinds`, `states` | find project knowledge not yet located, including entity profiles for read-only work; up to 50 summaries in relevance order; read relevant results with `get_record` and narrow the query when more match |
| `get_record_form` | `kinds` | before preparing new records or changing fields when the form is not already available; required and optional fields, values, limits, examples and record language; use for a `save_record` or `edit_record` proposal |
| `save_record` | `record` (one object) | new lasting knowledge the user stated or asked to keep; direct MCP confirmation before saving; returns saved id and contents, a duplicate notice, a skip result or requested corrections |
| `edit_record` | `edit` (one object) | correct, extend, retire or recheck existing knowledge after reading it; proactively propose an update after a user correction or completed, user-approved change makes it outdated; clarify uncertainty or code/rule mismatches first; one directly confirmed operation; identical replacement fields return `Unchanged`; use the new id after replacement |
| `init_project` | no arguments | when the user wants setup or a change of storage mode or record language; asks both questions through MCP and returns the chosen settings; configures knowledge storage, not infrastructure |
| `clean_memory` | no arguments | when the user requests cleanup; returns the next review portion without changing records; apply proposals separately and continue until `Cleanup complete`, then report what was checked and changed |

Every existing tool argument has a `description` in `inputSchema`. Types,
required flags and enum values describe the call shape; descriptions explain
purpose, formats, defaults and existing command-level restrictions. The record
forms still come from `get_record_form`, built from the model rather than copied
into the adapter. The `edit` argument description lists all actions and their
fields; these are documented below.

| Argument | Type and requiredness | Meaning and existing restrictions |
|---|---|---|
| `get_project_context.paths` | optional string array | up to 10 project paths; prefer paths relative to the repository root and end folders with `/`; omit or pass `[]` for start context; a folder request does not list its subtree |
| `get_record.ids` | required string array | 1–20 record ids from context or search results |
| `get_record.details` | optional boolean | author, timestamps, confirmation, client and lifecycle metadata; defaults to false; cannot be true with `fields` |
| `get_record.history` | optional boolean | summaries of earlier and later versions; defaults to false; cannot be true with `fields`; read a version by id for its full contents |
| `get_record.fields` | optional string array | non-empty list of RFC 6901 JSON Pointers, e.g. `/properties/memory/bytes`; array indexes start at 0; escape `~` as `~0` and `/` as `~1` in keys; missing paths are errors; do not combine with `details/history`; omit for full records |
| `search_records.query` | optional string | topic words, a question, entity name or alias; any whole normalized query word can match, ignoring case, with punctuation separating words; omit or leave empty for newest first within the selected filters |
| `search_records.kinds` | optional kind array | kinds to include; omit or pass `[]` for all kinds |
| `search_records.states` | optional state array | lifecycle states to include; omit or pass `[]` for `active`; future or expired active knowledge can appear with warnings; use `replaced`, `outdated` or `closed` when needed |
| `get_record_form.kinds` | required kind array | non-empty list of kinds whose forms are needed |
| `save_record.record` | required object | one new record with `kind` and form fields; no list, id, author, timestamps or confirmation; scope it to where it applies and exclude secrets |
| `edit_record.edit` | required object | one action, its target and action-specific fields; changed form fields go directly inside it, without a `changes` wrapper; see 3.3 |

Allowed kinds are `rule`, `recommendation`, `decision`, `adr`, `fact`, `risk`,
`procedure`, `question` and `profile`. Search states are `active`, `replaced`,
`outdated` and `closed`.

Search reads record text, tags, scope paths and string property values, including
nested strings. It matches whole normalized words, not word fragments or meaning;
JSON keys and non-string values are not searched. Empty queries browse newest
first. A search result is a summary, so use `get_record` for the details needed
by the task. This ranking and its 50-result limit do not limit scope delivery.

The four reading tools and `clean_memory` only read. `save_record`,
`edit_record` and `init_project` never destroy data, and repeating a call with
the same arguments changes nothing more.

The server's instructions tell the agent to reuse available context and call
`get_project_context` without paths when the start context is missing. Before
editing or creating files, request context for their paths unless it is already
available.

Consult saved knowledge when the task needs project-specific requirements,
earlier decisions, facts or procedures. Before connecting to, querying or changing
a project resource, server, service, environment or database, consult its relevant
profile, including for read-only work, without waiting for the user to request a
RatifyPoint lookup. Read a listed record with `get_record`; otherwise, find it
with `search_records` by topic, entity name or alias, then read the relevant
results. Profile summaries omit parameters and restrictions; procedure summaries
omit steps. Apply scopes, dates and warnings.

Propose only lasting knowledge the user stated or asked to keep, after reading
`get_record_form` for its kind. Use `save_record` for new knowledge and
`edit_record` to correct or extend existing knowledge. Look for the same entity
before creating a profile; read the current record before editing. A supplied
`properties` object replaces the whole object, so preserve unchanged properties.
When the user corrects saved knowledge or a completed, user-approved change makes
it outdated, read the affected records and propose `edit_record` before finishing
the task, without waiting for a request to update RatifyPoint. Replace changed
knowledge; retire records that no longer apply. If a change is uncertain or code
merely conflicts with a saved rule, explain the discrepancy and clarify it with
the user before proposing a replacement.
Never store passwords, tokens or other secrets. RatifyPoint asks the user directly
through MCP; the agent cannot supply approval or bypass confirmation by writing
record files, and must not retry a declined request unless the user asks. Report
what the tool actually saved or changed. Recording knowledge does not authorize
operations on the infrastructure it describes.

The format and its rationale are documented in
[Instruction and description format](design/decisions/03-tools-and-clients.md#instruction-and-description-format).

### 3.1. Confirmation

All clients use `ratifypoint mcp serve`. RatifyPoint requests MCP form elicitation;
no tool accepts approval from the agent. The client must permit these dialogs.
Codex supports `approval_policy.granular.mcp_elicitations = true`; `never` can
automatically decline a request without showing it.

Each operation validates its input, shows its complete contents or replacement
diff in the form's choice description, receives a decision, and only then writes.
The short message identifies the record and scope; details are not deferred until
after saving. Yes approves, Skip leaves files unchanged, and Change on a save
asks for a correction without saving. A protocol decline/cancel, unavailable
form or malformed accepted answer returns an error without writing. The message
identifies a client response, not an assumed user decision. No automatic retry,
chat fallback, `confirm` parameter or pending batch exists.

An edit also rereads its targets after confirmation. If a source record has
changed meanwhile, the operation stops and asks for a new proposal.

### 3.2. `save_record`

Send `{"record": {"kind": "rule", ...}}`. The record must pass form, author,
project setup, secret, scope and link checks before a window is requested.
Read the form first. Before creating a profile, look for the same entity and use
`edit_record` to extend an existing profile instead.
Duplicates return `Already recorded` or direct the agent to `edit_record`.
A duplicate requiring an update points to `get_record(ids=["<id>"])` before
proposing the edit; for a profile, it also reminds the agent to send the complete
properties object while preserving unchanged properties.
A successful call returns `Saved as <id>` and the saved contents. Lists and the
old `save_records` name are rejected. Skip returns a non-save result; Change
returns the requested correction for a revised proposal. A declined confirmation
must not be retried unless the user asks.

### 3.3. `edit_record`

Read the current record first. Send one edit object, with changed fields directly
inside it:

```json
{"edit": {"id": "<id>", "action": "replace", "statement": "New wording."}}
```

There is no `changes` wrapper or `confirm` argument. Identical normalized form
fields return `Unchanged` without a write or a dialog. Merging records and
renaming a tag remain explicit single operations; their dialog identifies all
affected records. To change profile properties, send the complete JSON object.
Preserve unchanged properties in that object. Report the operation's result and
use the new id after a replacement.

`action` is required. Use `id` for the target, except that `replace` can merge at
least two distinct record `ids` instead of `id`, and `rename_area` takes no id.
For `replace`, form fields follow the selected kind's `get_record_form`;
`clear` lists fields to remove and the resulting record must remain valid.

| Action | Data | Effect |
|---|---|---|
| `replace` | the changed fields; `kind`; `clear: [field]`; `properties` as a complete JSON object | a new version; the old one is stored as `replaced` but stays current until the replacement starts; `ids` merges several records |
| `delete` | — | `outdated`: no longer delivered, the file stays |
| `restore` | — | an outdated or replaced record is active again |
| `confirm` | — | the user checked the record and it is correct as it is: clears `DO NOT TRUST` after a hand edit, and acknowledges current file and related-record review baselines |
| `close` | `answer_id` | a question is answered by an existing record |
| `not_conflict` | `other_id` | removes a conflict mark |
| `link` | `other_id` | adds one `related` link |
| `rename_area` | `area`, `new_area` (no `id`) | renames an area in every record |

The `confirm` action requests direct user confirmation that an existing record is
correct; it is not approval supplied by the agent. A declined confirmation must
not be retried unless the user asks.

### 3.4. `init_project`

Call without arguments. The user selects storage mode and record language in
MCP forms. No settings are written before both valid answers arrive. Running it
again changes the settings; refusal or failure leaves them unchanged.

### 3.5. `clean_memory`

The first call remembers the active records; each call returns the next portion
of up to about 8,000 tokens; after the last one, `Cleanup complete`. Three passes,
each item with one question:

1. **records to doubt**, each with its reasons: `DO NOT TRUST`, a scope path that
   no longer exists, an expired date, or a file in its scopes that changed in Git
   more than a day after the record was saved or last confirmed (`app/pay.py
   changed in Git after the record was saved or last confirmed on 2026-10-01
   (commits: 3).`) — the code a record is about may have moved on; the first day's
   commits are the work the record was saved with; folders and patterns are not
   checked this way; `edit_record confirm` says the record still holds;
2. **duplicates and contradictions**: all records currently in effect of one scope and one
   section of the context (ADRs with decisions, facts with profiles), with the
   pairs worded alike (`Worded alike: [a] and [b].` when at least half of their
   significant words are the same): which say the same thing, which contradict
   each other, which state several requirements; a set of records already shown
   under another scope is not shown again. A contradiction the user can't decide
   yet becomes a question whose `related` names both records;
3. **open questions** and records currently in effect in their scope that share
   words with them.

Pass 1 also flags changes to records named in `related`: their knowledge, state,
effective dates or successor versions. Links retain their original IDs; later
versions are followed for review. This is a review prompt, not a dependency or a
verdict that the referring record is wrong. It does not add linked records to
scope delivery or propagate invalidation through the graph. Confirming the
referring record records a snapshot under `marks.related_review`; subsequent
confirmation of either record alone does not trigger another review. Adding a
link acknowledges only that new link, preserving any outstanding reviews.
Migrated records have no baseline and need one initial review of their links.

Records that stopped being active during the run are left out of later portions.
Empty passes are named in the next portion; `Cleanup complete` counts the items
of each pass, and the agent tells the user what was checked, found and changed.
Each portion's next-step text states that cleanup only reads records. Corrections
and new records use separate `edit_record` or `save_record` calls, each requiring
direct MCP confirmation, before proceeding to the next portion.

## 4. Delivery

A record line is `[id]`, the essence and what the agent must not miss:
`Forbidden:` before the statement of a forbidden rule, `When:` for a rule,
`Mitigation:` for a risk, `Until answered:` for a question; a procedure shows its
title and `Run when:`, followed by `Steps and conditions: get_record(ids=["<id>"]).`;
a profile shows its entity type and name, followed by
`Parameters and restrictions: get_record(ids=["<id>"]).` The call contains the
actual id of that record. These shared lines appear in search, path context,
cleanup and CLI output. Marks follow the line:

| Mark | When |
|---|---|
| `Conflicts with <id>.` | a conflict mark (see 1.5) |
| `Open question: <id>.` | an open question linked to the record by `related`, either way: a doubt about it the user has not resolved; it goes when the question is answered |
| `DO NOT TRUST: this record was edited by hand outside RatifyPoint.` | the knowledge was changed in the file |
| `Effective from YYYY-MM-DD.` | not in effect yet |
| `Related: <id>.` | a related record |
| `Current until replacement takes effect on YYYY-MM-DD; next version: <id>.` | a predecessor whose replacement is scheduled for a later date |

`search_records` also finds an active record past its `effective_until`, which the
context leaves out, and marks it `Expired on YYYY-MM-DD: not delivered.`
Search and all forms of `get_record` preserve manual-edit and future-date marks,
along with `Replaced by …`, `Outdated.`, `Closed.` and expiry where applicable.

**Start context:** the records with the scope `./`, under `Scope: ./ (the whole
project)` — rules, risks and open questions in full, an index `[id] title` of the
other kinds. Both forms retain scope exclusions and warnings. One line counts
the records for folders and files and names `get_project_context` for all file
paths in the current change, unless that context is already available, and
`search_records` for topics or entities, including resource, server, service,
environment and database profiles. The index heading reads:

```text
INDEX (titles only; profile details and procedure steps: get_record; topic or entity lookup: search_records)
```

The header uses `get_record(ids=["<id>"])` for full records. Answered questions are not
delivered. A project not set up gets `RatifyPoint is not set up here. If the user
wants it, call init_project.`; a set-up project without records gets `No records
yet.`

**By path:** the records that apply to any of the paths (see 1.4), without those for
the whole project, by section. The header says to call `get_project_context()`
without paths if the start context is missing; it does not add project-wide
records to this response. Each line ends with `Applies to: <scopes>` and the
exclusions as `; not in <paths>`. With none: `No records apply to <paths> beyond
those for the whole project.`; when a requested path is a folder, a line follows
saying that a folder gets only the records of the folder itself, not those of the
files inside it, and that records about a topic or a file anywhere in the project
are found by `search_records` with words, such as `epg` or the folder path. For a
file the empty answer is plain.

**Problems in the data** come as `Tell the user: <what>. Fix: <what to do>.` in the
same answer: a damaged file, Git merge conflict markers, a link to a record that
does not exist. RatifyPoint delivers everything it can read and repairs nothing.

## 5. Hooks

| Client | Event | Command | Gives |
|---|---|---|---|
| Claude Code, Codex | `SessionStart`, `SubagentStart` | `ratifypoint hook session-start <client>` | the start context |

The hook gives the whole start context, however long. Codex gets it in full: the
plugin sets `additionalContextLimit: 0`. Claude Code shows up to 10,000 characters
in place and saves a longer text to a file with a preview of its beginning; such a
text starts with `RatifyPoint context of <N> characters. If you see only its
beginning and a file path, read the whole file now: all of it applies.` Outside
Git the hook prints nothing.

At a session start (not a subagent's) the user sees one line (`systemMessage`):
`RatifyPoint: 12 project records; the agent got the start context.`,
`RatifyPoint is not set up here; the agent knows it can set it up.`, or
`RatifyPoint: no start context: <error>`.

## 6. CLI

| Command | What it does |
|---|---|
| `ratifypoint install claude-code\|codex` | writes the plugin and registers it with the client; again — updates it |
| `ratifypoint uninstall claude-code\|codex` | removes the registration and the plugin; records stay |
| `ratifypoint status` | the project, integrations, start context size and problems; exit 1 on problems; outside Git — the integrations, exit 0 |
| `ratifypoint show [PATH…]` | the project's knowledge as the agent gets it: without paths the start context and every record for folders and files with where it applies; with paths (from the current folder) the answer of `get_project_context` for them |
| `ratifypoint report [--since YYYY-MM-DD]` | compare current scoped record versions with successful context responses before each file’s first edit in the client logs (default: last 7 days); verified, missing evidence and unverified versions per client |
| `ratifypoint mcp serve` | the MCP server on stdio; direct confirmation in all clients |
| `ratifypoint hook session-start <client>` | the start hook (started by the client) |

```text
RatifyPoint installed for Claude Code. Executable: /absolute/path/bin/ratifypoint
Restart Claude Code to load it.
RatifyPoint installed for Codex. Executable: /absolute/path/bin/ratifypoint
Restart Codex to load it, then trust its hooks with /hooks.
RatifyPoint is already installed for Claude Code; plugin files updated. Executable: /absolute/path/bin/ratifypoint
Restart Claude Code to load it.
Codex CLI (codex) not found. Install Codex first, then run this again.
Claude Code refused `claude plugin install ratifypoint@ratifypoint-local`: <its message>
RatifyPoint removed from Claude Code. Your records in .ratifypoint/ are kept.
```

Both integrations launch the absolute CLI from the installing Python environment's
scripts directory. Hook paths are shell-quoted. The client does not need that
directory in `PATH`. Installation validates the CLI and prepares plugin contents
before replacing an existing integration. Repeating `install` regenerates these
paths and renews client registration. Run it from the persistent installation you
intend to use, including after moving that installation. `status` compares plugin
files; it does not establish runtime loading or hook trust in the client.

`report` reads the logs only: Claude Code's sessions of the project folder under
`~/.claude/projects/` and Codex sessions under `~/.codex/sessions/` started inside
the project. Only sessions that received RatifyPoint's start context count.
Claude sessions started in a subfolder are not included. Shell writes and
project-wide context are not assessed.

For the first successful native file-tool edit of each file, the report compares
**today's applicable records** created before the edit against the versions in
successful `get_project_context` responses before it, including responses before
`--since`. Active, unanswered and unexpired records are selected by the same
function as delivery; exclusions apply. Future `effective_from` dates remain
visible with their normal marker.

Path responses end with `RatifyPoint delivery v1: {"records": {...}, "complete": true}`.
Each record id maps to a SHA-256 fingerprint of the actual source record,
including service fields and in-place edits. The receipt describes the source
versions behind the summaries, not a claim that the full records were read.
No separate database, record history or log file is created. Receipts are retained
as part of the clients' existing tool responses. This is local diagnostic
evidence, not a tamper-proof signature.

A request alone or a failed result is not delivery evidence. Old successful
responses without receipts, incomplete responses and differing source versions
leave coverage unverified. Missing evidence and unknown versions are listed by id.
Unreadable records or malformed receipts prevent an authoritative report and
produce an explicit error. A partially appended final log line is ignored until
complete. The report does **not** reconstruct past applicability or prove that an
agent followed a rule. Retired/deleted records are not assessed against old edits.

Example summary lines:

```text
Codex: 2 sessions; files with records for folders and files changed: 3; current versions received before the change: 2; unverified: 1.
Verified coverage: 2 of 3 (67%).
```

## 7. Functional verification

From a repository checkout:

```bash
uv sync --locked --group dev
uv run ruff check .
uv run ruff format --check .
uv run mypy src scripts
uv run python -m compileall -q src scripts
uv run python scripts/functional_run.py
git diff --check
```

The functional run creates real Git projects and starts the actual CLI server
as a separate process. The official MCP client supplies generated records and
form answers over stdio. Local and shared lifecycles cover setup, saving,
refusal, editing, history, structured field selection, restart and both client
hooks. Missing or invalid confirmation must leave the record files unchanged.
No RatifyPoint component is replaced and no isolated tests are run.

`--executable /path/to/ratifypoint` verifies an installed package.
`--legacy-executable /path/to/1.x/ratifypoint` additionally creates an old profile
through that real server and verifies migration with retained history.
`--workspace /path/to/empty/folder` keeps the generated projects for inspection.

Native client display is a separate acceptance step: start a fresh Codex or
Claude Code session, propose a generated record, inspect the complete form,
and choose Skip and then Yes on separate requests. Check the saved record after
a client restart. The SDK run does not establish how a client renders its UI.

To also verify native client consumption, file edits and revision-aware reports
with installed, authenticated Codex and Claude Code:

```bash
uv run python scripts/client_functional_run.py --executable .venv/bin/ratifypoint --workspace /tmp/ratifypoint-clients-new
```

This creates a fresh generated project through MCP, runs actual clients and reads
their real session logs. It uses the clients' configured accounts and may consume
subscription usage. It does not fabricate client logs. Keep the workspace to
inspect the before/after reports and client output.
