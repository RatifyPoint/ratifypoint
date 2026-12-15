# Delivery

What the agent receives: the start context and the answer by paths. Pure logic: the caller passes the records, the date, the problems in the data and the active store and project identities.

The dated knowledge view `Context` belongs to delivery. The [request context](../../../docs/ARCHITECTURE.md) supplies execution state to the application.

## Inputs and outputs

| Function | Input | Output |
|---|---|---|
| `start_delivery(ctx)` | `Context` | `ContextResponse` containing rendered text and counts for every active store |
| `start_context(ctx)` | `Context` | the records for the whole project and a count of the others, with the header |
| `path_context(ctx, paths)` | `Context`, 1–10 paths from the root (a folder ends with `/`) | the records that apply to the paths, without those for the whole project |
| `record_line(record, marks)` | a record, its marks | the record's line: `[id]`, the essence and what the agent must not miss |
| `scoped_line(record, marks)` | a record, its marks | its line ending with `Applies to: <scopes>`; `search_records` shows its lines with it |
| `open_question_marks(ids)` | ids of open questions about a record | the `Open question: <id>.` marks; `search_records` uses them too |
| `HEADINGS`, `EDITED` | — | the kind sections in order; the `DO NOT TRUST` mark of a hand edit |
| `record_marks(record, lifecycle)` | a record, dated record view | trust, lifecycle and date warnings shared by context, search and record reads |

`Context`: the project's records, today's date, lines about damaged files and broken links, active stores and logical project keys.

## Main logic

- **Selection:** active records in effect (`effective_until` not passed) and not answered questions. Marks: `Conflicts with <id>.`, `Open question: <id>.` for an open question linked to the record either way (it replaces `Related` for that question), `DO NOT TRUST` for a hand edit, `Effective from …` for a record not in effect yet, `Related: <id>.` for links to existing records.
- **Start context.** Unconditional project-wide rules, risks and questions appear in full. Other project-wide items from personal and embedded stores appear by title. Corporate store entries of these kinds are counted and available by topic search. Folder records are counted separately.
- **Path context.** Evaluate each scope and exclusion against the file’s logical project path. A project-wide rule with an exclusion is delivered only by path. Each response carries one delivery receipt covering all requested folders and files.
- **Order:** kinds RULES → RISKS → QUESTIONS → ADR & DECISIONS → RECOMMENDATIONS → PROCEDURES → FACTS & PROFILES; marked records first, then the newest.
- **A line:** `[id]` and the statement; a forbidden rule's statement comes after `Forbidden:`; `When:` for a rule, `Mitigation:` for a risk, `Until answered:` for a question; a procedure shows its title, `Run when:` and `Steps and conditions: get_record(ids=["<id>"]).`; a profile shows its entity type and name and `Parameters and restrictions: get_record(ids=["<id>"]).`. These calls use the actual record id. The shared formatter supplies the same navigation in path context, search and CLI output; marks and scopes retain their positions.

## Delivery evidence

Path context responses append a versioned delivery receipt from `receipt.py`.
It contains exactly the ids rendered in that response and fingerprints of their
actual source records, plus whether record loading was complete. Empty scoped
responses carry an empty receipt. The client retains it in its existing tool log;
RatifyPoint writes no separate delivery journal. `Lifecycle.delivered` owns the
active/answered/expiry and scheduled replacement selection shared with the report. Scope filtering and
exclusions use `applies_to_paths`. Search ranking never limits this selection.
