"""The context an agent gets: the start context and the answer by paths."""

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from ..knowledge.conflicts import conflicts, open_questions
from ..knowledge.integrity import edited
from ..knowledge.lifecycle import Lifecycle
from ..model.form import Record
from ..model.ids import short_id
from ..model.scope import STORE_WIDE, applies, scopes_text
from ..model.topics import topics

TOPIC_CHARS = 500
HEADINGS = (
    ("RULES", ("rule",)),
    ("RISKS", ("risk",)),
    ("QUESTIONS", ("question",)),
    ("ADR & DECISIONS", ("adr", "decision")),
    ("RECOMMENDATIONS", ("recommendation",)),
    ("PROCEDURES", ("procedure",)),
    ("FACTS & PROFILES", ("fact", "profile")),
)
# Shown in full in the start context; the other kinds are an index of titles.
FULL_IN_CORE = frozenset({"rule", "risk", "question"})
NOUNS = {
    "rule": "rule",
    "risk": "risk",
    "question": "question",
    "adr": "ADR",
    "decision": "decision",
    "recommendation": "recommendation",
    "procedure": "procedure",
    "fact": "fact",
    "profile": "profile",
}
KIND_ORDER = tuple(kind for _, kinds in HEADINGS for kind in kinds)
# How the scope "project" is shown: the project root, never a word to guess.
PROJECT_SCOPE = "./ (the whole project)"

START = "RatifyPoint context for the project"
PRECEDENCE = (
    'Deeper scope overrides broader. Full record: get_record(ids=["<id>"]). '
    "When a user correction or a completed, user-approved change makes saved "
    "knowledge outdated, read the affected records and propose edit_record "
    "before finishing, subject to direct MCP confirmation. Clarify uncertain "
    "changes or mere code/rule mismatches first."
)
NO_RECORDS = "No records yet."
PATH_CONTEXT_GUIDANCE = (
    "Reuse current context for the same file across steps. Before editing or "
    "creating files, call get_context with only the paths whose context "
    "is missing or outdated."
)
FOLDER_RECORDS = (
    "Records for folders and files: {counts}. "
    f"{PATH_CONTEXT_GUIDANCE} Topic or entity lookup, including resource, "
    "server, service, environment and database profiles: search_records."
)
# A folder's path gives what applies to the folder, never what lies inside it.
NOT_INSIDE = (
    "A folder gets only the records that apply to the folder itself, not those of "
    "the files inside it: ask for the paths you will change. To find records about "
    "a topic or a file anywhere in the project, use search_records with words, "
    'such as "epg" or the folder path.'
)
EDITED = "DO NOT TRUST: this record was edited by hand outside RatifyPoint."


@dataclass(frozen=True)
class Context:
    """What the answers are built from; the caller reads the files."""

    records: Sequence[Record]
    at: str
    problems: list[str]
    scope_keys: tuple[str, ...]
    stores: tuple[str, ...]
    index_stores: tuple[str, ...]


@dataclass(frozen=True)
class Item:
    """A record to show, with its marks."""

    record: Record
    marks: list[str]


@dataclass(frozen=True)
class ContextResponse:
    """Delivery text with per-store counts for start calls and no counts for paths."""

    text: str
    counts: dict[str, int]


def start_delivery(ctx: Context) -> ContextResponse:
    """Render and count the same selection, including title-only entries."""
    items = _items(ctx, include_links=False)
    core = []
    counts = dict.fromkeys(ctx.stores, 0)
    folders = []
    indexed_elsewhere = []
    for item in items:
        record = item.record
        if whole_project(record, ctx.scope_keys):
            owner = record["id"].partition("~")[0]
            if record["kind"] in FULL_IN_CORE or owner in ctx.index_stores:
                core.append(item)
                counts[owner] += 1
            else:
                indexed_elsewhere.append(item)
        elif scoped_in_project(record, ctx.scope_keys):
            folders.append(item)
    blocks = []
    if not core and not folders and not indexed_elsewhere:
        blocks.append([NO_RECORDS])
    if indexed_elsewhere:
        blocks.append(
            [
                "Search shared knowledge with search_records: "
                f"{_counts(indexed_elsewhere)}."
            ]
        )
    if core:
        blocks.append([f"Scope: {PROJECT_SCOPE}", *_core_lines(core)])
    if folders:
        blocks.append([FOLDER_RECORDS.format(counts=_counts(folders))])
    if folders or indexed_elsewhere:
        blocks.append(_topic_index([*folders, *indexed_elsewhere]))
    blocks.append(_problems(ctx))
    return ContextResponse(
        _join(
            [START, "Stores: " + (", ".join(ctx.stores) or "none"), PRECEDENCE], blocks
        ),
        counts,
    )


def _topic_index(hidden: list[Item]) -> list[str]:
    """Summarize only the records that were not already individually listed."""
    counts: Counter[str] = Counter()
    labels: dict[str, str] = {}
    untagged = 0
    for item in hidden:
        tagged = topics(item.record)
        if not tagged:
            untagged += 1
        for key, label in tagged.items():
            labels.setdefault(key, label)
            counts[key] += 1
    lines = []
    if counts:
        names = sorted(counts, key=lambda key: (-counts[key], key))
        listed: list[str] = []
        for key in names:
            name = labels[key]
            entry = f"{name} ({counts[key]})" if counts[key] > 1 else name
            if len(", ".join([*listed, entry])) > TOPIC_CHARS:
                break
            listed.append(entry)
        if len(listed) < len(names):
            while True:
                suffix = f"… {len(names) - len(listed)} more topics"
                if len(", ".join([*listed, suffix])) <= TOPIC_CHARS:
                    listed.append(suffix)
                    break
                listed.pop()
        lines.append("Knowledge topics: " + ", ".join(listed))
    if untagged:
        lines.append(f"Records without topic labels: {untagged}.")
    return lines


def start_context(ctx: Context) -> str:
    return start_delivery(ctx).text


def path_context(ctx: Context, paths: list[str]) -> str:
    """Records that apply to the paths, from the paths up; the records for the
    whole project are in the start context."""
    found = [
        item
        for item in _items(ctx)
        if applies_to_paths(item.record, paths, ctx.scope_keys)
    ]
    listed = ", ".join(paths)
    header = [
        f"RatifyPoint records for {listed}",
        "Project-wide records are in the start context; if it is missing, call "
        f"get_context() without paths. {PRECEDENCE}",
    ]
    if not found:
        empty = f"No records apply to {listed} beyond those for the whole project."
        return _join(header, [[empty + _folder_note(paths)], _problems(ctx)])
    lines = []
    for heading, kinds in HEADINGS:
        members = _ordered([item for item in found if item.record["kind"] in kinds])
        if members:
            lines.append(heading)
            lines += [scoped_line(item.record, item.marks) for item in members]
    return _join(header, [lines, _problems(ctx)])


def _folder_note(paths: list[str]) -> str:
    """For an empty answer: why a requested folder got nothing although files
    inside it may have records. A file needs no such note."""
    if any(path.endswith("/") for path in paths):
        return f" {NOT_INSIDE}"
    return ""


def whole_project(record: Record, scope_keys: tuple[str, ...]) -> bool:
    """Only unconditional project-wide knowledge belongs in the start context."""
    return not record.get("exclusions") and (
        STORE_WIDE in record["scopes"]
        or any(f"./{key}/" in record["scopes"] for key in scope_keys)
    )


def scoped_in_project(record: Record, scope_keys: tuple[str, ...]) -> bool:
    return not whole_project(record, scope_keys) and any(
        scope == STORE_WIDE
        or scope.startswith(tuple(f"./{key}/" for key in scope_keys))
        for scope in record["scopes"]
    )


def applies_to_paths(
    record: Record, paths: list[str], scope_keys: tuple[str, ...]
) -> bool:
    if whole_project(record, scope_keys):
        return False
    for path in paths:
        candidates = [f"{key}/{path}" for key in scope_keys]
        if any(
            applies(record["scopes"], [], target) for target in candidates
        ) and not any(
            applies(record.get("exclusions") or [], [], target) for target in candidates
        ):
            return True
    return False


def scoped_line(record: Record, marks: list[str]) -> str:
    """The record line and where it applies."""
    where = scopes_text(record["scopes"], record.get("exclusions"))
    return f"{record_line(record, marks)} Applies to: {where}"


def _items(ctx: Context, *, include_links: bool = True) -> list[Item]:
    """Records to show: active, in effect, not answered questions; with their
    marks."""
    lifecycle = Lifecycle(ctx.records, ctx.at)
    found = conflicts(lifecycle)
    doubts = open_questions(lifecycle)
    known = lifecycle.by_id.keys() if include_links else set()
    items = []
    for record in lifecycle.delivered:
        conflicting = found.get(record["id"], set())
        questions = doubts.get(record["id"], [])
        marks = summary_marks(record, conflicting, questions, lifecycle)
        for other in record.get("related") or []:
            if other in known and other not in questions:
                marks.append(f"Related: {short_id(other)}.")
        items.append(Item(record, marks))
    return items


def summary_marks(
    record: Record,
    conflicting: set[str],
    questions: list[str],
    lifecycle: Lifecycle,
) -> list[str]:
    marks = [f"Conflicts with {short_id(other)}." for other in sorted(conflicting)]
    marks += open_question_marks(questions)
    marks += record_marks(record, lifecycle)
    return marks


def record_marks(record: Record, lifecycle: Lifecycle) -> list[str]:
    """Trust, lifecycle and date warnings retained by every record reader."""
    marks = []
    if edited(record):
        marks.append(EDITED)
    if record["state"] == "replaced":
        starts = lifecycle.replacement_dates.get(record["id"])
        if starts and starts > lifecycle.at:
            marks.append(
                f"Current until replacement takes effect on {starts}; "
                f"next version: {record['replaced_by']}."
            )
        else:
            marks.append(f"Replaced by {record['replaced_by']}.")
    elif record["state"] == "outdated":
        marks.append("Outdated.")
    if record["id"] in lifecycle.closed:
        marks.append("Closed.")
    start = record.get("effective_from")
    if start and lifecycle.starts[record["id"]] > lifecycle.at:
        marks.append(f"Effective from {start}.")
    until = record.get("effective_until")
    if until and record["id"] in lifecycle.expired:
        marks.append(f"Expired on {until}: not delivered.")
    return marks


def open_question_marks(questions: list[str]) -> list[str]:
    """An unresolved doubt about a record, shown wherever the record is."""
    return [f"Open question: {short_id(question)}." for question in questions]


def _problems(ctx: Context) -> list[str]:
    return [f"Tell the user: {problem}" for problem in ctx.problems]


def _core_lines(items: list[Item]) -> list[str]:
    lines: list[str] = []
    indexed = False
    for heading, kinds in HEADINGS:
        members = _ordered([item for item in items if item.record["kind"] in kinds])
        if not members:
            continue
        full = kinds[0] in FULL_IN_CORE
        if not full and not indexed:
            lines.append(
                "INDEX (titles only; get_record for details, search_records for topics)"
            )
            indexed = True
        lines.append(heading)
        scopes: dict[str, list[Item]] = {}
        for item in members:
            where = scopes_text(item.record["scopes"], None)
            scopes.setdefault(where, []).append(item)
        for where, scoped in scopes.items():
            lines.append(f"Applies to: {where}")
            for item in scoped:
                if full:
                    lines.append(record_line(item.record, item.marks))
                else:
                    lines.append(title_line(item.record, item.marks))
    return lines


def title_line(record: Record, marks: list[str]) -> str:
    """A navigation entry carries the same warnings as the knowledge itself."""
    return " ".join([f"[{short_id(record['id'])}]", record["title"], *marks])


def _ordered(items: list[Item]) -> list[Item]:
    """Marked records first, then newest first."""
    items = sorted(items, key=lambda item: item.record["created_at"], reverse=True)
    return sorted(items, key=lambda item: not item.marks)


def record_line(record: Record, marks: list[str]) -> str:
    """`[id]`, the essence and what the agent needs to act."""
    return " ".join([f"[{short_id(record['id'])}]", record_summary(record), *marks])


def record_summary(record: Record) -> str:
    """Keep the actionable text with its prohibitions and conditions."""
    kind = record["kind"]
    identity = short_id(record["id"])
    parts: list[str] = []
    if kind == "procedure":
        parts.append(_sentence(record["title"]))
        if record.get("trigger"):
            parts.append(f"Run when: {_sentence(record['trigger'])}")
        parts.append(f'Steps and conditions: get_record(ids=["{identity}"]).')
    elif kind == "profile":
        parts.append(
            f"{record['entity_type']} {record['entity_name']}. "
            f'Parameters and restrictions: get_record(ids=["{identity}"]).'
        )
    elif kind == "rule" and record["type"] == "forbidden":
        # The statement names the forbidden action; the line must say it is one.
        parts.append(f"Forbidden: {_sentence(record['statement'])}")
    else:
        parts.append(_sentence(record["statement"]))
    if kind == "rule" and record.get("when"):
        parts.append(f"When: {_sentence(record['when'])}")
    if kind == "risk" and record.get("mitigation"):
        parts.append(f"Mitigation: {_sentence(record['mitigation'])}")
    if kind == "question" and record.get("until_answered"):
        parts.append(f"Until answered: {_sentence(record['until_answered'])}")
    return " ".join(parts)


def _counts(items: list[Item]) -> str:
    """`3 rules, 1 decision`, in the order of the headings."""
    counts = Counter(item.record["kind"] for item in items)
    return ", ".join(_count(kind, counts[kind]) for kind in KIND_ORDER if counts[kind])


def _count(kind: str, count: int) -> str:
    noun = NOUNS[kind]
    if count != 1:
        noun += "s"
    return f"{count} {noun}"


def _sentence(text: str) -> str:
    text = text.strip()
    if text.endswith((".", "!", "?")):
        return text
    return text + "."


def _join(header: list[str], blocks: Iterable[list[str]]) -> str:
    parts = ["\n".join(header)]
    parts += ["\n".join(block) for block in blocks if block]
    return "\n\n".join(parts) + "\n"
