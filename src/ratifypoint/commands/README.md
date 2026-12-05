# Commands

`Session` owns the project, reading and the direct confirmation boundary.
`Saver.save(record)`, `Editor.edit(edit)` and `Initializer.init()` have no pending
state or agent-supplied answers. Each operation validates, asks, then writes.
A rejected or unavailable MCP form raises CommandError before persistence.

Save checks form, author, project setup, scopes, secrets and links before a full
record form. Duplicate detection runs before the form and again before writing.
Duplicates requiring an update point to reading the existing record before an
edit proposal; profile updates preserve unchanged properties in the complete
replacement object.
Edit builds a Change with source snapshots and a replacement or action fields,
shows its diff, then rereads the targets to reject stale approvals. Save and
replace create versions through `versions.create`; state transitions retain
history. Merge and tag rename are explicit single operations naming all targets.

The dialog holds no storage lock. After approval, the session locks storage,
finishes any interrupted replacement, checks the original branch and commit, and
revalidates affected records before writing. A replacement and retirement of its
predecessors are published as one recoverable batch.

Setup asks storage mode and language directly; both valid replies precede writes.
The cleaner retains only its read-only progress through review portions. Each
portion's next-step text identifies cleanup as read-only and directs corrections
and new knowledge to separate edit_record or save_record calls, each with direct
MCP confirmation before the next portion.

Record selection uses optional JSON Pointers and retains JSON scalar types.
Legacy profile string pairs remain readable; replacements use open JSON objects.
