# Knowledge services

Rules RatifyPoint applies to several records at once, without reading the meaning of text. Pure logic: records in, results out.

## Inputs and outputs

| Function | Input | Output |
|---|---|---|
| `duplicate_of(new, records, today)` | a new record, saved records, date | `Duplicate(record, kind to keep, has news)` or `None` |
| `conflicts(lifecycle)` | dated record view | `{id: {id, …}}`: mechanical conflicts, both ways |
| `Lifecycle(records, at, known_at=...)` | records, effective instant, optional registration cutoff | effective states, replacement dates, current knowledge, delivered records and closed questions |
| `related_snapshot(record, lifecycle)` | a record, dated record view | fingerprints of linked knowledge and its successor versions |
| `related_changes(record, lifecycle)` | a record, dated record view | linked IDs to review against the last confirmed snapshot |
| `open_questions(lifecycle)` | dated record view | `{id: [question id, …]}`: the active, unanswered questions linked to each record by `related`, either way |
| `broken_links(checked, everything)` | records to check, all records | a problem line for each link to a missing record |
| `knowledge_hash(record)` | a record | the fingerprint that reveals a hand edit |
| `edited(record)` | a record | whether its knowledge was changed by hand |
| `secrets_in(record)` | a record | form errors for fields that hold a secret |

## Main logic

- **A repeat** is the same essence in the same place (scopes and exclusions as sets), with overlapping periods in effect; active records only. Text is compared after normalizing case, spaces, line breaks and a final dot. The strongest kind stays: rule > ADR > decision > recommendation > procedure > fact > risk > question. "Has news": the new record fills a field the saved one lacks or states differently (the title, the service fields and a legacy `source` do not count). A profile repeats the same entity (type and name); its news are new or different properties, compared as canonical JSON with exact keys and scalar types.
- **A conflict** is a pair of records currently in effect with a common scope and either facts with one `key` and different `value`, or profiles of one entity with different values of a property. Two records currently in effect replacing the same record always conflict. `marks.not_conflict` on either record clears the pair.
- **A question is closed** while a record currently in effect answers it: its `question_id`, or the question's `answered_by` set by `close`. When the answer stops being in effect, the question is open again.
- **The fingerprint** is sha256 of the canonical JSON of everything written at save, except fields RatifyPoint changes in place (state, metadata_history, version links, `answered_by`, marks, `state_changed`, the fingerprint, `format_version`, areas, related). A record whose fingerprint no longer matches was edited by hand.
- **Secrets** are known formats only: AWS keys, private keys, GitHub and Slack tokens, `password` / `secret` / `token` with a value.

`Lifecycle` resolves version chains using UTC instants from `model/time.py` for every consumer. A scheduled successor
keeps its predecessor current until the first successor takes effect; the old
record's own expiry still applies. Future knowledge is delivered with a marker
but cannot close a question or create a current conflict. Reading changes no files.

`related_review` snapshots live in existing service marks. They compare knowledge,
effective state and successor history, excluding review metadata to prevent loops.
Missing baselines require review once. Links never automatically invalidate records.
