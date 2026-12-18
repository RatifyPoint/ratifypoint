# Share project knowledge through Git

A new teammate should be able to find out why the dashboard counts delivered
orders even if nobody from the original discussion is online. Keep that
definition with the code that uses it.

## Set up one repository

Each teammate [installs RatifyPoint and connects a client](../README.md#quick-start).
One person sets up the shared store in the project root.

```sh
ratifypoint store list
```

If the repository already has a store, use its name in the following
requests. Otherwise, create one. In this example `orders` names the store
and `shop/orders` is the portable project name used across checkouts.

```sh
ratifypoint store create orders --project shop/orders --language English
```

Ask your agent to save the first shared record.

> In the orders store, save a rule for this project only. Count each order
> as a sale on delivery. Paid orders can still be cancelled before delivery.

Check that the proposed destination is **orders**. A new record defaults
to your personal store if you leave out the destination. Confirm the rule,
then inspect the project context.

```sh
ratifypoint get_context
```

## Review a change

Include `.ratifypoint/settings.json` and the relevant files under
`.ratifypoint/records/` in your usual Git review. On a replacement, include
both the updated predecessor and its new version. Review these questions
with the code change.

- Can a new teammate tell what to do, where and why?
- Does the rule cover the right files, exceptions and effective dates?
- Did the change supersede another rule or leave a question open?
- May everyone with repository access see the contents and author details?

Review archive files separately before sharing any of them. Keep personal
preferences in `default`. Confirmation saves a local change. Your normal Git
process determines when teammates receive it.

## Join an existing project

Pull the reviewed records. Start a new session in the repository with
RatifyPoint connected. The client discovers the embedded store. You can
run `ratifypoint store list` to check that `orders` is active.

Give the agent a first assignment that depends on the team's definition.

> Our dashboard shows fewer sales than paid orders. Explain the gap and
> show the rule the dashboard should follow.

For a rule limited to a file, ask about that path explicitly. If a teammate
sees a different answer, compare branches, active stores and record versions
before adding another rule. Someone who previously disconnected the embedded
store can reconnect it from the repository root with
`ratifypoint store connect .ratifypoint`.

[Share across repositories](organization.md) · [Inspect applicable guidance](privacy.md#how-can-i-inspect-applicable-guidance) · [Troubleshooting](installation.md#troubleshooting)
