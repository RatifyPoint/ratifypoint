"""Server instructions and tool contracts."""

from ..delivery.context import PATH_CONTEXT_GUIDANCE

INSTRUCTIONS = (
    "RatifyPoint stores this project's user-confirmed rules, decisions, facts, "
    "procedures and entity profiles.\n"
    "- Reuse the start context delivered in this session. Call get_project_context "
    "without paths only if the start context is missing or outdated. "
    f"{PATH_CONTEXT_GUIDANCE}\n"
    "- Consult saved knowledge when the task needs project-specific requirements, "
    "earlier decisions, facts or procedures. Before connecting to, querying or "
    "changing a project resource, server, service, environment or database, "
    "consult its relevant profile, including for read-only work. Do this without "
    "waiting for the user to request a RatifyPoint lookup.\n"
    "- Reuse current record details across steps. For a listed record, use "
    "get_record if the details you need are missing or outdated. To locate a "
    "record, use search_records by topic, entity name or alias. "
    "Profile summaries omit parameters and restrictions; "
    "procedure summaries omit steps. Apply scopes, dates and warnings.\n"
    "- Propose only lasting knowledge the user stated or asked to keep. Read "
    "get_record_form for its kind first. Use save_record for new knowledge and "
    "edit_record to correct or extend existing knowledge. Before creating a "
    "profile, look for the same entity; before editing, read the current record. "
    "A supplied properties object replaces the whole object: preserve unchanged "
    "properties.\n"
    "- When the user corrects saved knowledge or a completed, user-approved "
    "change makes it outdated, read the affected records and propose edit_record "
    "before finishing the task, without waiting for a request to update "
    "RatifyPoint. Replace changed knowledge; retire records that no longer apply. "
    "If the change is uncertain or code merely conflicts with a saved rule, "
    "explain the discrepancy and clarify it with the user before proposing "
    "a replacement.\n"
    "- RatifyPoint asks the user directly through MCP. Never supply approval, "
    "retry a declined request without the user asking, or write record files "
    "to bypass confirmation. Report what the tool actually saved or changed.\n"
    "- Never store passwords, tokens or other secrets. Recording knowledge does "
    "not authorize operations on the infrastructure it describes."
)

DESCRIPTIONS = {
    "get_project_context": (
        "Call without paths only for missing or outdated start context: project-wide "
        "records and a count of scoped records. "
        f"{PATH_CONTEXT_GUIDANCE} "
        "With paths, returns applicable scoped records, including parent scopes; "
        "project-wide records remain in the start context. A folder request does not "
        "list its subtree. Use get_record for missing details of indexed records; use "
        "search_records to find knowledge by topic or entity."
    ),
    "get_record": (
        "Use for missing or outdated details of a listed or found record, including "
        "profile parameters, operating restrictions and procedure steps. Before "
        "editing a record, read its current version. Returns full records by "
        "default; fields selects exact "
        "JSON values as structured content and matching JSON text. All reading "
        "modes retain trust, lifecycle and date warnings. Apply scopes, dates and "
        "warnings before using the knowledge."
    ),
    "search_records": (
        "Use when the task needs project knowledge that has not been located, "
        "including profiles of resources, servers, services, environments and "
        "database connections for read-only work. Searches whole normalized words "
        "in record text, tags, scope paths and string property values; JSON keys "
        "and non-string values are not searched. Returns up to 50 summaries with "
        "ids, ranked by relevance; an empty query lists newest first. Read relevant "
        "results with get_record. Narrow the query when more results match."
    ),
    "get_record_form": (
        "Use before preparing a new record or changing record fields when its "
        "form is not already available. Returns required and optional fields, "
        "allowed values, limits, examples and the project's record language. "
        "Use the form to prepare one save_record or edit_record proposal; it does "
        "not read existing records."
    ),
    "save_record": (
        "Use for new lasting knowledge the user stated or asked to keep. Read its "
        "form first; before creating a profile, look for the same entity and update "
        "an existing profile instead. Proposes one record and saves only after "
        "direct MCP confirmation of its complete contents. Returns the saved id "
        "and contents, a duplicate notice, a skip result or requested corrections. "
        "No batches or agent-supplied approval. Do not retry a declined confirmation "
        "unless the user asks."
    ),
    "edit_record": (
        "Use to correct, extend, retire or recheck existing knowledge. When the "
        "user corrects saved knowledge or a completed, user-approved change makes "
        "it outdated, propose an update without waiting for a RatifyPoint request. "
        "Clarify uncertain changes or code/rule mismatches first. Read the current "
        "record. Proposes one operation for direct MCP confirmation "
        "of the exact change. replace creates a new version; identical replacement "
        "fields return Unchanged without writing. A supplied properties object "
        "replaces the whole object: preserve unchanged properties. Report the "
        "returned result and use the new id after replacement. No batches or "
        "agent-supplied approval. Do not retry a declined confirmation unless "
        "the user asks."
    ),
    "init_project": (
        "Use when the user wants to initialize RatifyPoint or change its knowledge "
        "storage mode or record language. Call without arguments. RatifyPoint asks "
        "both questions through MCP and writes settings after valid answers. "
        "Returns the selected mode and language. This configures knowledge storage, "
        "not the infrastructure described by profiles."
    ),
    "clean_memory": (
        "Use when the user requests knowledge cleanup. Returns the next portion "
        "of records to review for doubts, duplicates, contradictions and open "
        "questions; it does not change records. Follow the returned steps and "
        "propose changes separately with edit_record or save_record. After reviewing "
        "a portion and resolving any proposals, call again until Cleanup complete, "
        "then report what was checked and changed."
    ),
}
