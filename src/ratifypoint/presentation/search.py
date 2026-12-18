"""Ranked title index. Full instructions are delivered by context and direct read."""

from ..delivery import HEADINGS
from ..delivery.context import summary_marks, title_line
from ..knowledge import Lifecycle, conflicts, open_questions
from ..model.scope import scopes_text
from ..services.search import RecordMatches


def search_text(lifecycle: Lifecycle, matches: RecordMatches, query: str) -> str:
    if not matches.topic and not matches.other:
        return "No records match.\n"
    doubts = open_questions(lifecycle)
    conflicting = conflicts(lifecycle)
    lines: list[str] = []
    topic = f"TOPIC: {' '.join(query.split())} ({len(matches.topic)})"
    other = "OTHER MATCHES" if matches.topic else ""
    for label, records in ((topic, matches.topic), (other, matches.other)):
        if not records:
            continue
        if label:
            lines.append(label)
        for heading, kinds in HEADINGS:
            members = [record for record in records if record["kind"] in kinds]
            if not members:
                continue
            lines.append(f"{heading} ({len(members)})")
            previous = ""
            for record in members:
                identity = record["id"]
                marks = summary_marks(
                    record,
                    conflicting.get(identity, set()),
                    doubts.get(identity, []),
                    lifecycle,
                )
                if identity in matches.filenames:
                    marks.append(f"Exact match for `{query.strip()}`.")
                where = scopes_text(record["scopes"], record.get("exclusions"))
                if where != previous:
                    lines.append(f"Applies to: {where}")
                    previous = where
                lines.append(title_line(record, marks))
    if matches.remaining:
        lines.append(f"{matches.remaining} more match. Narrow the query.")
    return "\n".join(lines) + "\n"
