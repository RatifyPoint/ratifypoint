# Delivery

What the agent receives: the start context and the answer by paths. Pure logic: the caller passes the records, the date, the problems in the data and whether the project is set up.

## Inputs and outputs

| Function | Input | Output |
|---|---|---|
| `start_context(ctx)` | `Context` | the records for the whole project and a count of the others, with the header |
| `path_context(ctx, paths)` | `Context`, 1–10 paths from the root (a folder ends with `/`) | the records that apply to the paths, without those for the whole project |
| `record_line(record, marks)` | a record, its marks | the record's line: `[id]`, the essence and what the agent must not miss |
| `scoped_line(record, marks)` | a record, its marks | its line ending with `Applies to: <scopes>`; `search_records` shows its lines with it |
| `folder_records(ctx)` | `Context` | every record for folders and files with where it applies, for `ratifypoint show` |
| `open_question_marks(ids)` | ids of open questions about a record | the `Open question: <id>.` marks; `search_records` uses them too |
| `HEADINGS`, `EDITED` | — | the kind sections in order; the `DO NOT TRUST` mark of a hand edit |
| `record_marks(record, lifecycle)` | a record, dated record view | trust, lifecycle and date warnings shared by context, search and record reads |

`Context`: the project's records, today's date, lines about damaged files and broken links, whether the project is set up.

## Main logic

- **Selection:** active records in effect (`effective_until` not passed) and not answered questions. Marks: `Conflicts with <id>.`, `Open question: <id>.` for an open question linked to the record either way (it replaces `Related` for that question), `DO NOT TRUST` for a hand edit, `Effective from …` for a record not in effect yet, `Related: <id>.` for links to existing records.
- **The start context:** a two-line header (`RatifyPoint context for the project`, the precedence line with `get_record(ids=["<id>"])`); the `not set up` line or `No records yet.`; the records with the scope `project` under `Scope: ./ (the whole project)` — rules, risks and questions in full, the other kinds as `INDEX` lines of `[id] title`. The index heading identifies `get_record` for profile details and procedure steps, and `search_records` for topics or entities. Both forms retain scope exclusions and marks. One line counts the other records by kind and names `get_project_context` for all file paths in the current change, unless context is already available, and `search_records` for topics or entities, including infrastructure profiles; problems appear as `Tell the user: …` lines.
- **The answer by paths:** every record without the scope `project` that `model.applies` to at least one of the paths — its scope is the path or a folder above it, or a pattern that matches; exclusions are checked. The header points to `get_project_context()` without paths when the start context is missing. A record inside a requested folder does not apply to the folder. Each line ends with `Applies to: <scopes>` and `; not in <exclusions>`. With none: `No records apply to <paths> beyond those for the whole project.`; when a requested path is a folder, a line adds that a folder gets only the records of the folder itself, not those of the files inside it, and that a topic or a file is found anywhere with `search_records` by words, such as `epg` or the folder path.
- **Order:** kinds RULES → RISKS → QUESTIONS → ADR & DECISIONS → RECOMMENDATIONS → PROCEDURES → FACTS & PROFILES; marked records first, then the newest.
- **A line:** `[id]` and the statement; a forbidden rule's statement comes after `Forbidden:`; `When:` for a rule, `Mitigation:` for a risk, `Until answered:` for a question; a procedure shows its title, `Run when:` and `Steps and conditions: get_record(ids=["<id>"]).`; a profile shows its entity type and name and `Parameters and restrictions: get_record(ids=["<id>"]).`. These calls use the actual record id. The shared formatter supplies the same navigation in path context, search, cleanup and CLI output; marks and scopes retain their positions.

## Delivery evidence

Path context responses append a versioned delivery receipt from `receipt.py`.
It contains exactly the ids rendered in that response and fingerprints of their
actual source records, plus whether record loading was complete. Empty scoped
responses carry an empty receipt. The client retains it in its existing tool log;
RatifyPoint writes no separate delivery journal. `Lifecycle.delivered` owns the
active/answered/expiry and scheduled replacement selection shared with the report. Scope filtering and
exclusions use `applies_to_paths`. Search ranking never limits this selection.
