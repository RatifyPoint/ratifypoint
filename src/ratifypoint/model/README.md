# Record model

The nine record kinds, their fields, the form check, ids and where a record applies. Pure logic: no files, Git or MCP.

## Inputs and outputs

| Function | Input | Output |
|---|---|---|
| `form_errors(record)` | a record from the agent (a JSON object) | errors as `<field>: <problem>. Fix: <what to do>.`; empty when the record is valid |
| `normalized(record)` | a record without form errors | the record in form order, empty values as `null` |
| `new_id(kind, title, taken)` | kind, title, ids in use | a new id `<kind>-<slug>-<4>` or `<kind>-<6>` |
| `applies(scopes, exclusions, path)` | the record's scopes and exclusions, a path from the root | whether the record applies to the path |
| `FORM` | — | the fields of each kind, read by the check and by `get_record_form` |

## Main logic

- **`FORM`** is one table: each field has a type, whether it is required, a limit, allowed values and nested fields. The check walks it recursively; `get_record_form` reads the same table. Rules over several fields are checked after it: an ADR has exactly one of `options` (2+) and `no_alternatives_because`; a verified fact has `observed_at`; a profile's `entity_type` is lower case; dates are in order.
- **The check** collects every error at once. A field the kind does not have is an error with the closest name as a hint, `source` included; a service field (`id`, `author`, `knowledge_hash`, …) is an error "set by RatifyPoint".
- **Legacy fields** (`LEGACY_FIELDS`: `source`) are those of records saved by earlier versions: storage keeps them as they are, nothing reads them.
- **Paths** in scopes and exclusions are from the project root; an absolute path or `..` is an error.
- **Not checked here:** that paths exist, links to other records, secrets, repeats, whether the project is set up — the commands check them.
- **Id:** the first 5 words of the title in lower case, everything but `[a-z0-9]` becomes `-`, up to 40 characters; an empty slug gives 6 random characters instead of 4; an id in use is drawn again.
- **`applies`:** `"project"` is the whole project (written and shown as `./`; `with_stored_paths` turns the scope `./` into `"project"` before the form check, which rejects any path left with `./` or `.`); a concrete path (`app/`, `app/main.py`) is from the root, and a folder covers everything inside it; a pattern (with `*`, `?` or `[`) follows `.gitignore` rules through `pathspec`: `*.md` at any depth, `src/*.py` from the root without subfolders, `**/docs/` at any depth. `!` is rejected by the form check. A record applies when the path is in at least one scope and in no exclusion.

- **Profile properties:** a non-empty open JSON object, validated recursively with finite numbers. The agent chooses keys and nesting; no server-specific schema is imposed. `profile_properties` reads legacy string pairs without rewriting stored knowledge. `at_pointer` selects JSON values with standard JSON Pointer paths.
