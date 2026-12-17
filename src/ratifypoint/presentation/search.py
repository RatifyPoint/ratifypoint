"""Format ranked record summaries with lifecycle warnings."""

from ..delivery import open_question_marks, record_marks, scoped_line
from ..knowledge import Lifecycle, open_questions
from ..model.form import Record


def search_text(
    lifecycle: Lifecycle,
    shown: list[Record],
    remaining: int,
    exact: set[str],
    query: str,
) -> str:
    if not shown:
        return "No records match.\n"
    doubts = open_questions(lifecycle)
    lines = []
    for record in shown:
        marks = record_marks(record, lifecycle)
        marks += open_question_marks(doubts.get(record["id"], []))
        if record["id"] in exact:
            marks.append(f"Exact match for `{query.strip()}`.")
        lines.append(scoped_line(record, marks))
    if remaining:
        lines.append(f"{remaining} more match. Narrow the query.")
    return "\n".join(lines) + "\n"
