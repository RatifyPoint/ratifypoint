# Keep project decisions available as teams change

When an engineer leaves, the code stays. The reason for an unusual exception
may leave with them. Start with one decision that another team regularly
has to ask about.

In the [2026 Stack Overflow Developer Survey](https://survey.stackoverflow.co/2026/knowledge/data),
12,374 people answered a question about barriers to finding the context they need
at work. They could select more than one answer.

| Barrier | Share of respondents |
| --- | ---: |
| Important knowledge lives in people’s heads | 60.9% |
| Information is out of date | 56.5% |
| Information is scattered across too many tools | 53.4% |

## Share a standard across repositories

Suppose the orders service and mobile app both show sales totals. They
need the same definition of a sale. The orders service also has a legacy
partner export with its own rules.

**1. Identify the projects.** Give each repository a portable name in
`.ratifypoint/settings.json`. For new markers, use `{"project":"shop/orders"}`
and `{"project":"shop/mobile"}` respectively. If an existing marker already
names the project, use that name and preserve the rest of the settings.
Review and commit the markers in their respective repositories.

**2. Create a separate store once.** The following example uses a new
folder for the team's shared records. The quoted selector matches projects
in the `shop` family, including future ones.

```sh
ratifypoint store create standards --path "$HOME/Documents/ShopStandards" --applies-to 'shop/*'
```

**3. Save the shared definition.** From a matching project, ask your agent
to propose a record.

> In the standards store, save this rule for every project using that store.
> Count a sale on delivery. A customer can cancel a paid order before it
> arrives.

Review the destination and the store-wide scope `./`. For an exception
specific to the orders exporter, use a narrower scope such as
`./orders/exports/legacy/` in this store. To limit a rule to the current
project, use `.`.

**4. Distribute the reviewed store.** Use Git or your usual file sync system.
On each additional machine, connect the local copy once, substituting its
actual path. In each project, check that `standards` is active and that the
definition appears in the startup context.

```sh
ratifypoint store connect "$HOME/Documents/ShopStandards"
ratifypoint store list
ratifypoint get_context
```

Each machine needs an up-to-date copy. Connecting a directory registers
its location locally. Your team controls distribution and access.

To change which projects use the store, run
`ratifypoint store update standards --applies-to shop/orders shop/mobile`.
This replaces the previous selectors. To stop using it on one machine, run
`ratifypoint store disconnect standards`. The files stay in place.

## Review knowledge during a handover

Ask the outgoing team to identify the exceptions that have caused repeat
incidents. Pick one and ask the incoming team to find the rule, its reason,
its author, and the decision it replaced. If a review turns up a stale rule,
confirm a replacement and distribute the change. For a missed file-specific
rule, inspect the [local delivery report](privacy.md#what-can-a-delivery-report-show).

## Measure the cost of an accepted change

Pick a recurring task and agree on acceptance criteria. Compare similar
completed tasks with your usual workflow and with RatifyPoint. Keep the
model and review standard comparable and include failed attempts.

| Question | Evidence to collect |
| --- | --- |
| Did the result meet the requirements on the first attempt? | Reviewer decisions, corrections and defects found after acceptance |
| How much work did people do? | Time spent explaining, investigating, reviewing and fixing, plus time maintaining records |
| How much did you spend on models? | Input, cached input and output tokens, retries and actual charges from client or provider usage reports |
| Did the relevant rules reach the client? | Local evidence for covered file edits from `ratifypoint report` |

Divide total model charges and labor costs, including setup and upkeep,
by the number of accepted changes. Compare quality alongside cost. Report
time separately if you have no agreed labor rate. RatifyPoint's delivery
report does not calculate token costs, savings or return on investment.

[Team setup](team-setup.md) · [Storage and privacy](privacy.md) · [CLI reference](REFERENCE.md#6-cli)
