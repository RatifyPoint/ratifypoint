"""Render selected search evidence in the established knowledge group order."""

from dataclasses import dataclass

from ..delivery import HEADINGS
from ..delivery.context import record_summary, summary_marks
from ..knowledge import Lifecycle, conflicts, open_questions
from ..model.ids import short_id
from ..model.scope import scopes_text
from ..services.search import RESPONSE_CHARS, RecordMatches, Results, fit_response
from .archive import archive_text


@dataclass(frozen=True)
class Entry:
    """A record and its applicability must be shown together."""

    topic: bool
    kind: str
    scope: str
    line: str


def search_text(
    lifecycle: Lifecycle,
    matches: RecordMatches,
    archive: Results,
    query: str,
    local_key: str,
    problems: list[str],
) -> str:
    """Return one bounded page including any omissions and coverage warnings."""
    entries = _entries(lifecycle, matches, query, local_key)
    notices = [f"Tell the user: {problem}" for problem in problems]
    notices.extend(
        f"Incomplete archive coverage: {issue}" for issue in archive.warnings
    )
    warnings = _warnings(notices)
    if not entries and not archive.hits:
        return (warnings or "No relevant matches found.") + "\n"

    def render(knowledge: int, evidence: int) -> str:
        parts = _groups(entries[:knowledge], query)
        if knowledge < matches.total:
            parts.append(f"{matches.total - knowledge} more knowledge matches.")
        if evidence:
            parts.append(archive_text(archive.hits[:evidence]))
        if evidence and (archive.more or evidence < len(archive.hits)):
            offset = archive.hits[evidence - 1].ordinal
            parts.append(f"More archive matches · archive_offset={offset}")
        if warnings:
            parts.append(warnings)
        return "\n".join(parts) + "\n"

    return fit_response(matches, archive, render)


def _entries(
    lifecycle: Lifecycle, matches: RecordMatches, query: str, local_key: str
) -> list[Entry]:
    if not matches.hits:
        return []
    doubts = open_questions(lifecycle)
    conflicting = conflicts(lifecycle)
    prefix = f"./{local_key}/"

    def scope_path(path: str) -> str:
        if not path.startswith(prefix):
            return path
        return "current project/" + path.removeprefix(prefix)

    entries: list[Entry] = []
    for hit in matches.hits:
        record = hit.record
        identity = record["id"]
        marks = summary_marks(
            record,
            conflicting.get(identity, set()),
            doubts.get(identity, []),
            lifecycle,
        )
        if identity in matches.filenames:
            marks.append(f"Exact match for {query}.")
        if record["kind"] == "fact":
            marks.append(record["known_how"])
            if record.get("observed_at"):
                marks.append(record["observed_at"])
        if (
            record.get("effective_until")
            and record["effective_until"] >= lifecycle.today
        ):
            marks.append(f"Until {record['effective_until']}.")
        scope = scopes_text(
            [scope_path(path) for path in record["scopes"]],
            [scope_path(path) for path in record.get("exclusions") or []],
        )
        summary = record_summary(record)
        if record["kind"] in {"procedure", "profile"}:
            summary = record["statement"] + " " + summary
        if record["title"] not in summary:
            summary = f"{record['title']} — {summary}"
        line = " ".join([f"[{short_id(identity)}]", summary, *marks])
        evidence = hit.evidence
        if (
            evidence
            and evidence.text not in line
            and evidence.text not in scope
            and not (hit.topic and evidence.pointer.startswith("/areas/"))
        ):
            match = f"\n  Match {evidence.pointer}"
            if (
                len(line) + len(scope) + len(match) + len(evidence.text) + 2
                <= RESPONSE_CHARS // 2
            ):
                line += f"{match}: {evidence.text}"
            else:
                line += f"{match} (get_record)."
        if len(line) + len(scope) > RESPONSE_CHARS // 2:
            # Never detach an action from its exceptions or trust warnings.
            scope = ""
            line = (
                f"[{short_id(identity)}] DO NOT USE without reading scope, warnings "
                "and details with get_record."
            )
        entries.append(Entry(hit.topic, record["kind"], scope, line))
    return entries


def _groups(entries: list[Entry], query: str) -> list[str]:
    lines: list[str] = []
    for topic in (True, False):
        records = [entry for entry in entries if entry.topic == topic]
        if not records:
            continue
        if topic:
            label = " ".join(query.split())
            lines.append(
                f"TOPIC: {label} ({len(records)})" if len(label) <= 120 else "TOPIC"
            )
        elif lines:
            lines.append("OTHER MATCHES")
        for heading, kinds in HEADINGS:
            members = [entry for entry in records if entry.kind in kinds]
            if not members:
                continue
            lines.append(f"{heading} ({len(members)})")
            previous = ""
            for entry in members:
                if entry.scope and entry.scope != previous:
                    lines.append(f"Applies to: {entry.scope}")
                lines.append(entry.line)
                previous = entry.scope
    return lines


def _warnings(notices: list[str]) -> str:
    """Report incomplete coverage even when errors alone would fill the page."""
    shown: list[str] = []
    remaining = RESPONSE_CHARS // 5
    for notice in notices:
        if len(notice) > remaining:
            omitted = len(notices) - len(shown)
            shown.append(f"Tell the user: incomplete search, {omitted} more issues.")
            break
        shown.append(notice)
        remaining -= len(notice) + 1
    return "\n".join(shown)
