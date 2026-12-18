"""The record form for the agent and the list of form errors."""

import json

from ..model.form import FORM, HEAD, KIND_FIELDS, TAIL, Field

# What each kind is for.
KIND_MEANINGS = {
    "rule": "an explicit requirement or prohibition",
    "recommendation": "what is advisable; deviating needs a reason",
    "decision": "a choice made, including architecture without a complete ADR",
    "adr": "the statement is the architecture decision, with context, options "
    "and consequences in the other fields",
    "fact": "what is true about the project",
    "risk": "what can go wrong and what to know in advance",
    "procedure": "how to do something, step by step",
    "question": "an unresolved issue. No implicit permission to proceed",
    "profile": "one entity's current parameters, access method and "
    "operating restrictions",
}

# What each top-level field means; nested fields are described with their parent.
MEANINGS = {
    "title": "the knowledge itself in a few words, with its key value: indexes "
    "show only the title",
    "statement": "one self-contained point including current terms and exceptions",
    "scopes": "the narrowest applicable file, folder/ (including descendants) "
    'or .gitignore pattern like "**/docs/". Use "." for the current project or "./" '
    'for all consumers of this store. No "!"',
    "exclusions": "paths or patterns where it does not apply",
    "areas": "reuse matching labels from context for discovery beyond paths; "
    "add a label for a distinct topic. Labels do not change applicability",
    "additions": "background or examples only. Put changes to behavior in statement",
    "effective_from": "applies from this date (for a fact: true from)",
    "effective_until": "applies until this date (for a fact: true until)",
    "question_id": "the id of the question this record answers; the question "
    "becomes closed",
    "related": "ids of closely related records",
    "type": "required or forbidden; for forbidden the statement names the "
    'forbidden action, and the agent sees "Forbidden: <statement>"',
    "when": "trigger or condition for this rule. Omit for unconditional rules",
    "why": "the reason; ask the user, do not invent it",
    "how_to_verify": "how to check that it is followed",
    "when_to_deviate": "when it is fine not to follow it",
    "decided_by": "who decided, if not the author",
    "context": "the context and the problem",
    "decision_drivers": "what the choice depended on",
    "options": "the options considered: [{name, pros: [...], cons: [...]}]",
    "no_alternatives_because": "why there were no alternatives",
    "chosen_option": "the option chosen",
    "rationale": "why it was chosen",
    "consequences": "{positive: [...], negative: [...]}",
    "known_how": "how it is known: verified (checked directly), user-stated, "
    "source-stated (reported by a document), agent-inferred or assumption",
    "observed_at": "when it was checked or measured",
    "key": "a key such as python.version; facts with one key and different values "
    "are marked as conflicting",
    "value": "the value for the key",
    "likelihood": "how likely",
    "impact": "how bad",
    "mitigation": "how to reduce it",
    "trigger": "when to run it",
    "steps": "the steps, in order",
    "expected_result": "what the result should be",
    "preconditions": "what must hold before",
    "abort_when": "when to stop",
    "must_not": "what must not be done",
    "rollback": "how to undo it",
    "until_answered": "what to do until it is answered",
    "resolution_criteria": "what counts as an answer",
    "ask": "whom to ask",
    "entity_type": "the kind of entity, lowercase",
    "entity_name": "the name of the entity",
    "properties": "a non-empty JSON object; choose keys and nested structure for the "
    "entity. Keep numbers, booleans, nulls, arrays and objects as JSON values, not "
    "encoded strings. Separate measurements from dates and caveats; never secrets",
}

KIND_RULES = {
    "risk": "Include impact and likelihood only if known.",
    "procedure": "Give steps, plus trigger and expected result when known.",
    "question": "Only include interim instructions if explicit. Ask if blocked, "
    "otherwise continue independent work.",
    "adr": "Set exactly one of options (2 or more, each with non-empty pros and "
    "cons) and no_alternatives_because. consequences need at least one positive "
    "and one negative.",
    "fact": "observed_at is required when known_how is verified.",
    "profile": "Search for the same entity before creating a profile. To extend "
    "an existing entity, read its current record with get_record, then propose "
    "edit_record. A supplied properties object replaces the whole object: preserve "
    "unchanged properties. Include the entity name or alias in the title because "
    "the start index shows titles only. Store access instructions, never passwords "
    "or tokens.\n"
    "Base entity types: person (role, responsibility, work contacts), "
    "server (address, OS, access), environment (dev/stage/prod and specifics), "
    "service (an OpenSearch cluster, a database, a queue: address, how to work "
    "with it; for a database connection: engine, environment, database, address, "
    "existing connection name, access method and restrictions), site (a dev site, "
    "Swagger: address, how to log in). Another type is allowed.",
}

EXAMPLES: dict[str, dict[str, object]] = {
    "rule": {
        "kind": "rule",
        "type": "required",
        "title": "Run tests with make test",
        "statement": "Run the tests with make test.",
        "areas": ["testing"],
        "scopes": ["."],
    },
    "recommendation": {
        "kind": "recommendation",
        "title": "Small pull requests",
        "statement": "Keep pull requests under 400 changed lines.",
        "when_to_deviate": "Generated code.",
        "areas": ["reviews"],
        "scopes": ["."],
    },
    "decision": {
        "kind": "decision",
        "title": "Catalog cache TTL",
        "statement": "The catalog cache keeps entries for 10 minutes.",
        "areas": ["catalog"],
        "scopes": ["services/catalog/"],
    },
    "adr": {
        "kind": "adr",
        "title": "Search on OpenSearch",
        "statement": "Organization search runs on OpenSearch.",
        "context": "Search over 40 million organizations.",
        "decision_drivers": ["Reindex without downtime"],
        "options": [
            {"name": "Postgres", "pros": ["One store"], "cons": ["Reindex locks"]},
            {"name": "OpenSearch", "pros": ["Scales"], "cons": ["Second store"]},
        ],
        "chosen_option": "OpenSearch",
        "rationale": "Reindexes without downtime.",
        "consequences": {"positive": ["No downtime"], "negative": ["Second store"]},
        "areas": ["search"],
        "scopes": ["app/search/"],
    },
    "fact": {
        "kind": "fact",
        "title": "Runs on Python 3.12",
        "statement": "The project runs on Python 3.12.",
        "known_how": "verified",
        "observed_at": "2026-09-26",
        "key": "python.version",
        "value": "3.12",
        "areas": ["python"],
        "scopes": ["."],
    },
    "risk": {
        "kind": "risk",
        "title": "Empty results after alias switch",
        "statement": "Switching the alias before warm-up returns empty results.",
        "likelihood": "medium",
        "impact": "high",
        "mitigation": "Warm up the new index first.",
        "areas": ["search"],
        "scopes": ["app/search/"],
    },
    "procedure": {
        "kind": "procedure",
        "title": "Reindex geonames",
        "statement": "Build a new index and switch the alias.",
        "trigger": "GeoNames needs an update.",
        "steps": ["Build the new index.", "Warm it up.", "Switch the alias."],
        "expected_result": "The alias points to the new index.",
        "areas": ["search"],
        "scopes": ["app/search/"],
    },
    "question": {
        "kind": "question",
        "title": "Replace the country by address?",
        "statement": "May the pipeline replace an existing country by the address?",
        "until_answered": "Keep the existing country.",
        "areas": ["geography"],
        "scopes": ["app/geo/"],
    },
    "profile": {
        "kind": "profile",
        "title": "Development server dev-1",
        "statement": "The development server.",
        "entity_type": "server",
        "entity_name": "dev-1",
        "properties": {
            "address": "dev-1.example.com",
            "environment": "dev",
            "access": {"method": "ssh", "alias": "dev-1"},
            "cpu": {"cores": 48},
            "memory": {"bytes": 134721630208},
            "restrictions": ["Development workloads only."],
        },
        "areas": ["infrastructure"],
        "scopes": ["."],
    },
}


def form_text(kinds: list[str], language: str | None) -> str:
    """Explain how to divide knowledge, then show fields, rules and examples."""
    kinds = list(dict.fromkeys(kinds))
    guidance = (
        "Classify each point independently, even within one document or batch. "
        "A meeting can report increased load (fact), approve a database switch "
        "(decision), require new modules to use it (rule) and leave migration "
        "timing open (question). Use procedure for repeatable steps. "
        "Source-stated describes how a fact is known. A document can also "
        "support a proposed decision or rule for user review. Never treat a "
        "suggestion as approval or a scheduled change as already in force. "
        "Save each obligation once. Use related for connections, the narrowest "
        "applicable scope and areas for discovery. Do not infer missing details."
    )
    if {"profile", "procedure", "fact"}.intersection(kinds):
        guidance += (
            " Profiles hold current entity details. Keep steps with their safeguards. "
            "When workflows share steps, save them once as a named procedure and "
            "reference it from each workflow. Omit incidental progress unless "
            "requested."
        )
    blocks = [guidance]
    fields_by_kind = FORM
    if len(kinds) > 1:
        common = ["Fields for all requested kinds"]
        common.extend(_field_line(field) for field in HEAD + TAIL)
        blocks.append("\n".join(common))
        fields_by_kind = KIND_FIELDS
    for kind in kinds:
        lines = [f"kind: {kind} — {KIND_MEANINGS[kind]}."]
        lines.extend(_field_line(field) for field in fields_by_kind[kind])
        if kind in KIND_RULES:
            lines.append(KIND_RULES[kind])
        lines.append("Example: " + json.dumps(EXAMPLES[kind], ensure_ascii=False))
        blocks.append("\n".join(lines))
    blocks.append("effective_from must not be later than effective_until.")
    if language:
        blocks.append(f"Write records in {language}.")
    return "\n\n".join(blocks) + "\n"


def errors_text(errors: list[str]) -> str:
    """`N errors. Fix and call again.` and one line per error."""
    count = f"{len(errors)} errors"
    if len(errors) == 1:
        count = "1 error"
    return "\n".join([f"{count}. Fix and call again.", *errors]) + "\n"


def _field_line(field: Field) -> str:
    line = f"- {field.name} ({_facts(field)}): {MEANINGS[field.name]}."
    if field.fields:
        nested = "; ".join(f"{inner.name} ({_facts(inner)})" for inner in field.fields)
        line += f" Fields: {nested}."
    return line


def _facts(field: Field) -> str:
    """Required or not, allowed values and limits, from the model table."""
    facts = ["required" if field.required else "optional"]
    if field.values:
        facts.append("one of: " + ", ".join(field.values))
    if field.type in ("text", "line"):
        facts.append(f"up to {field.limit} chars")
    if field.type in ("texts", "paths"):
        facts.append(f"up to {field.limit} chars each")
    if field.type == "line":
        facts.append("one line")
    if field.type == "date":
        facts.append("YYYY-MM-DD")
    if field.max_items is not None:
        facts.append(f"{field.min_items}–{field.max_items} items")
    if field.max_items is None and field.min_items:
        facts.append(f"at least {field.min_items}")
    return ", ".join(facts)
