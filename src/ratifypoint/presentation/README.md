# Presentation: record, search, form, windows, errors

The texts of `get_record`, `search_records`, `get_record_form`, a record in words for windows and answers, and the list of form errors. Pure logic: the caller selects and reads the records.

## Inputs and outputs

| Function | Input | Output |
|---|---|---|
| `record_text(record, lifecycle, details, history)` | a record, dated record view, flags | warnings and lines `<field>: <value>` |
| `search_text(lifecycle, query, kinds, states)` | dated record view, query, kinds, states | at most 50 context lines in relevance order, each with where it applies and expiry marks |
| `form_text(kinds, language)` | kinds, the language of records | the fields of the kinds, their rules, an example, the language line |
| `errors_text(errors)` | form error lines | `N errors. Fix and call again.` and the lines |
| `window.RecordReview` | current project scope keys and record snapshot | titles, complete proposal contents, changed fields and applicable paths for direct confirmation |
| `window.card(record)` | a record | the whole record in words: the head, the other fields named in words, the question it answers, `Tags (for search)` |

## Main logic

- **A whole record:** all the knowledge in form order (a legacy `source` is not shown); `related` with titles (links to missing records are left out); `details` adds author, time, confirmation, client, state and marks; `history` adds the versions back through `replaces` and forward through `replaced_by`. Trust, lifecycle and date warnings from delivery's `record_marks` precede the fields and accompany historical versions. Selected-field responses preserve the same warnings alongside the exact requested values.
- **Search:** Unicode NFKC and case folding; punctuation and underscores split words. Any whole normalized query word can match string form values, including nested profile strings, tags and scope paths; JSON keys and non-string values are not searched. BM25 (k1=1.2, b=0.75) ranks matching records within the selected kinds and states; ties use creation time and id, newest first. No stemming, synonyms or embeddings. Empty queries browse newest first; punctuation-only queries find nothing. Ranking precedes the 50-result limit and is not regrouped by kind. States default to active; answered questions use `closed`. Expired active records remain searchable with a warning. Scope delivery uses neither ranking nor this limit.
- **The form** is built from `FORM`: required fields, values, limits; the meaning of each field comes from `MEANINGS` ; rules the table does not hold (ADR, fact, base profile types); the example follows the form; `Write records in <language>.` when the project has one.
- **Profiles:** the form explains reading before extending an existing entity,
  complete replacement of `properties`, recognizable titles and access instructions
  without secrets. Its server example includes environment, SSH alias and operating
  restrictions alongside typed hardware values. Database connections are described
  as services; a full database example is in the public reference. Rendering and
  model validation are unchanged.
- **Confirmation** shows the title once, followed by distinct content, structured
  lists and a separate scope block. Replacements show the old and new values of
  changed fields. Profile properties use JSON to preserve types and nesting.
  Save receipts retain the machine-readable ID and stored paths.
