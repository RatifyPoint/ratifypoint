# Privacy and context

## What can other people see?

| Where you save something | Who can see it |
| --- | --- |
| Personal `default` store | It stays outside the project repository. Your connected clients can receive applicable records. |
| Team store in `.ratifypoint/` | People who receive the files through Git or another sharing method can read the records and their history. |
| Separate shared store | Access follows the permissions and distribution of the folder containing it. |
| Connected archive | The connection is local. Clients can request passages from the sources available to that store. |

RatifyPoint stores records locally. Your client can send the context it
receives to its model provider and may retain it in session logs. Keep
passwords, access tokens and other secrets out of records and source
folders. Use project scopes to select relevant knowledge. Use file and
repository permissions to control access.

On Linux, personal records normally live under
`~/.local/share/ratifypoint/default/`. To omit them from a work directory
and its children, add `exclude_paths` to your existing user settings,
normally `~/.config/ratifypoint/settings.json`. Preserve the other keys.
For example, the field can be `"exclude_paths": ["/home/alex/work"]`.
Shared stores still apply. Name a destination explicitly when saving there.

Indexing and search run locally. The indexes contain approved record text,
archive text and vectors. Reading an archive document can reveal its absolute path on the machine
running the server, file modification time and declared front matter such
as an author or date. These details can reach the client and its model provider.
Disconnecting a source leaves its original files in place and
does not securely erase cached data. See [archive storage](REFERENCE.md#archive)
for index locations and removal.

When you ask for [archive extraction](REFERENCE.md#archive-extraction), your
agent can send excerpts to its model provider. The local journal in
`$XDG_DATA_HOME/ratifypoint/.extractions/` can contain answers and drafts.
Keep it out of shared folders. Review the evidence before approving a change.
Any excerpt marked for retention travels with the saved record when you share it.

## Who recorded a change?

RatifyPoint asks you directly before an agent saves or edits a record.
Ask the agent to show its history, including the author, timestamps and
confirmation details. A replacement preserves the earlier record. A manual
change to a knowledge field triggers a warning until reviewed and confirmed.

Author details come from the local OS account and, for non-personal records,
available Git name and email settings. These fields provide attribution.
They do not authenticate a person or prove team approval. Use your normal
repository review process for shared decisions.

## How can I inspect applicable guidance?

Run `ratifypoint get_context path/to/file` in the intended checkout.
Review project-wide requirements with `ratifypoint get_context`. The result
describes the current selection. Compare it with the implementation before
accepting a change. No separate delivery journal is created.
