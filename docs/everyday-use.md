# Working with RatifyPoint in chat

After the [quick start](../README.md#quick-start), try a real task in your
project. Pick a decision a new colleague could reasonably get wrong by
reading the code alone.

## Capture the reason while you have it

Suppose an agent suggests renaming an awkward column. Your partner's importer
would stop recognizing it. Reply in the conversation where you spotted it.

> Keep the column named `cust_id`. Our shipping partner matches headers
> exactly. Save that rule in RatifyPoint for `exports/shipping/` only.

Replace the folder with one that exists in your project. The agent prepares
a record. Review the text, scope and destination in the confirmation dialog.
**Save** writes the record, **Request changes** sends your correction back to
the agent for another review, and **Skip** leaves the record unsaved.
By default, the record is personal. To share it, name
the [team store](team-setup.md) in the request.

Here is an earlier example of a confirmation and the same rule in another
session. Your client renders the dialog. Current record IDs start with
the store name, such as `default~`.

![A user approves storing amounts as integer cents. A fresh session retrieves the same rule with its original ID.](images/first-rule.png)

## Change a decision and its consequences together

> The daily delivery moves from 16:00 to 15:30. Check the dispatch instructions
> and propose the related changes together.

If the trip still takes 45 minutes, check that the departure moves from 15:15
to 14:45. The travel estimate should stay the same. Choose **Apply all** to
approve the set, **Request changes** to correct it or **Skip** to leave it out.

Give the effective time when it differs from the time you record a change.
For example, a change that took effect at 14:00 might only be recorded at 15:20.
Ask what applied at 14:30 to include the later correction. Ask what had been
recorded by 14:30 to reconstruct what the team knew at that point. Specify the
time zone for both times.

## Choose the scope

The **store** determines where a record lives. The **scope** determines
where it applies. A personal rule can apply to just one project.

| Tell the agent | Scope | When to use it |
| --- | --- | --- |
| “Only in this project” | `.` | A project-specific definition of a sale |
| “Across projects using this store” | `./` | A standard used by every connected service in a family |
| “Inside the shipping exporter” | `exports/shipping/` | One partner's column names |
| “Only in this file” | `exports/shipping/orders.py` | A custom conversion for a single feed |
| “For these files” | `docs/**/tutorial-*.md` | Worked examples in tutorials |

A deeper scope overrides a broader one. Ask for an exclusion if a rule
should skip a path. A rule with exclusions is checked against file paths.
To compare startup and file-specific context, run these commands from the
project root, using a real path for the second command.

```sh
ratifypoint get_context
ratifypoint get_context exports/shipping/orders.py
```

The second command shows records specific to the file and its parent folders.
A folder request alone covers that folder. Use the full file path to see
file-specific rules.

## Find or revise a decision

| Situation | Ask in chat |
| --- | --- |
| You've forgotten the reason | “Find the decision about shipping headers. Show the reason, author and earlier versions.” |
| A rule may be stale | “Compare the shipping rules with the current partner specification. Flag disagreements for me to resolve.” |
| The partner has migrated | “The partner now requires `customer_id`. Replace the old rule for this exporter and show me the change.” |
| The integration has closed | “Retire the shipping partner's header rule. Show me which record you're changing.” |

Review the proposed change before confirming. Replacements preserve the
previous version. Retired records stay in history and leave active context.
You can also ask the agent to retire the sales rule in the example folder
after the quick start.

## Find the source

Use the archive to check what a document actually says. For example, copy a
specification into an embedded store's `.ratifypoint/archive/` folder or
connect an existing local folder. This example assumes a project store
named `orders` and an existing folder called `Team Vault`.

```sh
ratifypoint store list
ratifypoint archive connect "$HOME/Notes/Team Vault" --store orders --name team
```

> Find the passage in the shipping specification that lists required
> headers. Quote it with its location. Did we confirm the change or
> only discuss it?

Search runs locally with the bundled multilingual model. Start with a name
or identifier. Put a phrase in double quotes to require its exact wording.
The MCP server indexes files while running and catches up on restart.
New records can match by text immediately. A recent archive import may
still be indexing, so an empty search alone cannot rule out a decision.
An archive passage is evidence. Changing a rule requires your confirmation.

To read further, ask for the whole document or the section around the passage.
For a meeting with several decisions, you can explicitly ask your agent to
[prepare proposals from that file](REFERENCE.md#archive-extraction). Review
the original wording, affected paths and dates. **Request changes** returns a
new record for revision. **Skip** leaves the proposal unsaved.

The connection is local to this computer. Each teammate connects their
own copy. To detach the folder while keeping the originals, run
`ratifypoint archive disconnect team --store orders`.

[Supported formats and indexing](REFERENCE.md#archive) · [Privacy and sharing](privacy.md)
