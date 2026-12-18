# Presentation: record, search, form, windows, errors

The texts of `get_record`, `search_records`, `get_record_form`, a record in words for windows and answers, and the list of form errors. Pure logic: the caller selects and reads the records.

## Inputs and outputs

| Function | Input | Output |
|---|---|---|
| `record_text(record, lifecycle, details, history, local_key)` | a record, dated record view, flags | warnings and lines `<field>: <value>` |
| `search_text` | dated knowledge, ranked records and archive excerpts, query, local project key and warnings | one page with grouped summaries, source citations and any remaining archive offset |
| `form_text(kinds, language)` | kinds, the language of records | the fields of the kinds, their rules, an example, the language line |
| `errors_text(errors)` | form error lines | `N errors. Fix and call again.` and the lines |
| `window.RecordReview` | current project scope keys and record snapshot | titles, complete proposal contents, changed fields and applicable paths for direct confirmation |
| `window.card(record, local_key)` | a record | the whole record in words: the head, the other fields named in words, the question it answers, `Tags (for search)` |

## Main logic

- **A whole record:** all the knowledge in form order (a legacy `source` is not shown); `related` with titles (links to missing records are left out); `details` adds author, time, confirmation, client, state and marks; `history` adds the versions back through `replaces` and forward through `replaced_by`. Trust, lifecycle and date warnings from delivery's `record_marks` precede the fields and accompany historical versions. Selected-field responses preserve the same warnings alongside the exact requested values.
- **Search** displays ranked knowledge by topic and kind, including scope, exclusions, conditions and warnings. It groups untrusted excerpts by document. The [search service](../services/search/) chooses which complete results fit in 5,000 characters. Path delivery is independent of this limit.
- **Forms** use the field definitions in the model. Common fields appear once.
  Each kind adds its fields, constraints and one compact example.
- **Candidate review** lists version IDs first and groups the numbered bodies by
  scope and reason. Full supporting notes and links remain available via `get_record`.
- **Profiles** preserve nested types. Read an existing profile before supplying
  a complete replacement for its properties. The compact example shows a nested CPU count.
- **Confirmation** shows the title once, followed by distinct content, structured
  lists and a separate scope block. Replacements show the old and new values of
  changed fields. Profile properties use JSON to preserve types and nesting.
  Save receipts include the saved ID. Local paths use the project-relative form.
