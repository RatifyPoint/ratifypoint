# Storage

Where and how RatifyPoint's files live. It knows nothing about the meaning of records.

## Inputs and outputs

| Function | Input | Output |
|---|---|---|
| `open_project(folder, home)` | any folder inside a repository, the home folder | `Project`; outside Git — `NotInRepositoryError` |
| `Project.records`, `Project.settings` | — | the records folder and the settings path of the project |
| `Project.set_up` | — | whether the project is set up (`settings.json` exists) |
| `set_mode(project, mode)` | `local` or `shared` | the line `/.ratifypoint/` in `info/exclude` of the common Git folder, added or removed |
| `write_record(folder, record)` | the records folder, a record | the file `<kind>/<id>.json` |
| `write_records(project, records)` | approved records, with the session lock held | a resumable multi-file publication |
| `recover_records(project)` | the session lock held | finish a pending approved write or report why recovery is blocked |
| `read_records(project, folder)` | a project, the records folder | all readable records and a line for each damaged file |
| `read_language` / `write_language` | a project | the language of records from `settings.json` |

## Main logic

- **Folders.** `root` is the current worktree, `main` the main one (the first line of `git worktree list`). Shared-mode records and the settings are in `root`; in local mode they are in `main`, common to all worktrees.
- **The mode** is not a separate setting: local when `info/exclude` has the line `/.ratifypoint/`.
- **A record file** is JSON with an indent of 2, non-ASCII kept as is, a final line break; keys are `id`, the form fields in `FORM` order, a legacy `source` if the record has one, then the service fields (`SERVICE_ORDER`); missing and empty values are `null`. Any other key is an error. A file is written to a temporary file next to it and moved into place in one step.
- **Damaged files** do not stop the work: everything readable is read, and each bad file gives a line `<file> … Fix: … .`. Git merge conflict markers: "resolve the merge conflict"; invalid JSON: the line number and "correct the file" (for files in Git, "or restore it from Git"). A file in the current worktree is shown from its root, others from `~` (otherwise by the full path).

New records use `format_version: 3`. Service-only changes preserve an older record's format version and knowledge; legacy profile pairs stay intact in history.

Sessions serialize record reads and writes with the common Git directory's
`info/ratifypoint.lock`. Replacement batches first publish `ratifypoint-write.json`
in Git metadata. Shared storage uses the current worktree's Git directory; local
storage uses the common directory so another worktree can finish recovery.
Readers finish an interrupted batch before returning knowledge. Recovery validates
all records and original file hashes before publishing any remaining files, and
refuses to overwrite independent edits. Shared recovery also requires its original
branch and commit. The journal is removed after all records are published.
This protects against process termination; power-loss durability and concurrent
external Git or filesystem writers are outside that guarantee.
