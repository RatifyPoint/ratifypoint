"""Checks of a record before it is stored, shared by save_record and edit_record."""

from ..knowledge import secrets_in
from ..model.form import Record
from ..model.scope import STORE_WIDE, is_pattern
from ..storage import Project


def record_problems(
    project: Project, record: Record, every: dict[str, Record]
) -> list[str]:
    """Secrets, the set-up, paths and links of a record valid in form."""
    problems = secrets_in(record)
    for name in ("scopes", "exclusions"):
        for number, path in enumerate(record.get(name) or [], start=1):
            if path == STORE_WIDE or is_pattern(path):
                continue
            local = project.local_path(path)
            if local is not None and not local.exists():
                problems.append(
                    f'{name}[{number}]: path "{path}" does not exist. '
                    "Fix: use an existing path or a path pattern."
                )
    return problems + link_problems(record, every)


def link_problems(record: Record, every: dict[str, Record]) -> list[str]:
    problems = []
    question = record.get("question_id")
    if question and every.get(question, {}).get("kind") != "question":
        problems.append(
            f'question_id: "{question}" is not a question. '
            "Fix: use the id of a question from search_records."
        )
    for number, other in enumerate(record.get("related") or [], start=1):
        if other not in every:
            problems.append(
                f'related[{number}]: record "{other}" does not exist. '
                "Fix: use an existing id."
            )
    return problems
