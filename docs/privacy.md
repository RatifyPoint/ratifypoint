# Privacy and delivery reports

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

Archive indexing and search run locally. The index contains source text
and vectors. Disconnecting a source leaves its original files in place and
does not securely erase cached data. See [archive storage](REFERENCE.md#archive)
for index locations and removal.

## Who recorded a change?

RatifyPoint asks you directly before an agent saves or edits a record.
Ask the agent to show its history, including the author, timestamps and
confirmation details. A replacement preserves the earlier record. A manual
change to a knowledge field triggers a warning until reviewed and confirmed.

Author details come from the local OS account and, for non-personal records,
available Git name and email settings. These fields provide attribution.
They do not authenticate a person or prove team approval. Use your normal
repository review process for shared decisions.

## What can a delivery report show?

Suppose a partner export lost an important column. Did the client receive
the rule for that file before the edit? Run this command in the project on
the machine where the work happened.

```sh
ratifypoint report
```

The default window is seven days. Use `ratifypoint report --since YYYY-MM-DD`
with an actual start date for a longer review. Check the results for each
client.

| Evidence | What to do next |
| --- | --- |
| Verified coverage | Review the change against the rule. The client received a matching version before the edit. |
| Missing evidence (`not received`) | Check the session logs, active store and path scope. A missing receipt alone cannot explain what the agent knew. |
| Unverified version | Compare the current record with earlier versions. The log may contain a different version or an incomplete response. |

The report compares today's applicable file and folder records created before
the edit with successful context responses before the first recorded native
file edit. It covers eligible Codex and Claude Code sessions that received
startup context. Shell writes, project-wide rules and Claude sessions started
in subfolders are outside its coverage.

Delivery evidence cannot establish that the agent read the full record,
followed the rule or produced a correct result. Review the actual change.
[Report details and limitations](REFERENCE.md#6-cli)
