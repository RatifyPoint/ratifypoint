"""Checks of a record before it is stored, shared by save_record and edit_record."""

from ..knowledge import secrets_in
from ..model.form import Record
from ..model.scope import PROJECT, is_pattern
from .session import Session
from .versions import author

NOT_SET_UP = (
    "RatifyPoint is not set up in this project. Fix: call init_project(); it asks "
    "the user where to keep records and in which language, then save again."
)


def author_problems(session: Session) -> list[str]:
    """The author of new records and changes comes from Git."""
    if all(author(session.project.root).values()):
        return []
    return [
        "Git user.name and user.email are not set. Fix: ask the user to set them "
        "with git config."
    ]


def record_problems(
    session: Session, record: Record, every: dict[str, Record]
) -> list[str]:
    """Secrets, the set-up, paths and links of a record valid in form."""
    problems = secrets_in(record)
    if not session.project.set_up:
        problems.append(NOT_SET_UP)
    for name in ("scopes", "exclusions"):
        for number, path in enumerate(record.get(name) or [], start=1):
            if path == PROJECT or is_pattern(path):
                continue
            if not session.file(path).exists():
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
