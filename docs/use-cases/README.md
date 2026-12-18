# When is a project decision worth saving?

Start with a correction you have made twice. If someone else could make the
same mistake tomorrow, write down what to do, where it applies and why.

[For you](#for-you) · [For agents](#for-agents) · [For teams](#for-teams) · [For companies](#for-companies)

## For you

### 1. Stop rewriting the same prompt

Every time you ask for a migration plan, you add “include a rollback plan
and say how we'll know the migration worked.” Save that as a personal rule
for the project. Next time, ask for the migration plan in your own words.
Check for the rollback steps and a concrete way to verify the outcome.

### 2. Switch tools halfway through a task

You and Codex decided that a weekly report closes on Thursday because
payroll runs on Friday. Confirm the decision, including the reason. Open
Claude Code in the same folder and ask it to design the date picker. The
decision is available even though the conversation took place elsewhere.

### 3. Return to code six months later

A second address check looks redundant. Before removing it, ask “Why do
we validate the address again at dispatch?” A saved decision can explain
that customers may edit the address after checkout. You now know which
behavior to preserve in the refactor.

[Save your first rule](../../README.md#quick-start) · [Find or revise a decision](../everyday-use.md)

## For agents

### 4. Keep local exceptions out of a long instructions file

A partner's CSV importer depends on an old column spelling. Scope the rule
to the partner's export folder. An agent changing the exporter can request
that rule before editing. An agent changing a checkout button can work
without carrying every partner's file format in its startup context.

### 5. Give parallel agents the same contract

One agent writes the API, another builds the mobile client, and a third
reviews the change. Save “An omitted discount means unknown. Zero means
no discount” for the relevant projects. Ask the reviewer to check both
cases. Each agent needs access to the same version of the shared records.

### 6. Distinguish a proposal from a decision

A meeting note suggests storing prices as decimal dollars. The approved
project rule still says to store integer cents. Ask the agent to quote the
proposal and identify the current rule before changing the calculation.
You can resolve the discrepancy while reviewing the evidence.

[Choose where a rule applies](../everyday-use.md#choose-the-scope) · [Find the original passage](../everyday-use.md#find-the-source)

## For teams

### 7. Make a first assignment easier to review

A new hire is adding sales totals to the dashboard. The shared repository
already includes the rule that an order counts on delivery. After connecting
their client and pulling the records, the new hire can ask why the totals
differ from payment counts without waiting for the analyst to come online.

### 8. Turn a review comment into a reusable rule

A reviewer spots a retry that could send a customer two receipts. Agree on
the retry policy, save it for the notification module, and review the record
with the fix. The next developer working on reminders can find the same
constraint before touching that code.

### 9. Hand over an unfinished decision

The team has agreed on a new export format but has no cutover date. Save
the date as an open question with an interim instruction to keep the current
format. Once the partner confirms the date, record the answer and close the
question. The next shift can tell what is still open.

[Set up a shared repository](../team-setup.md)

## For companies

### 10. Change a standard across services

The API, reporting service and mobile app need the same definition of an
active subscription. Give them a shared store and scope the definition to
all three. Keep the legacy importer exception specific to that importer.
Distribute the updated records through the team's usual review process.

### 11. Investigate a recurring mistake

An export broke again. Start with the rule's author and version history.
Inspect the context for the affected file in the relevant checkout.
Check the branch, store, scope and exceptions. If the original session
is available, review the guidance the agent received before editing and
compare the result with the requirements in force at that time.

### 12. Decide whether shared knowledge pays for itself

Pick a recurring task such as adding a new partner export. For comparable
accepted changes, track time spent briefing agents, correcting work, reviewing
code and maintaining rules. Combine that with model usage from your provider.
Compare total cost per accepted change and count defects that reached users.

[Share standards and evaluate costs](../organization.md) · [Inspect applicable guidance](../privacy.md#how-can-i-inspect-applicable-guidance)
