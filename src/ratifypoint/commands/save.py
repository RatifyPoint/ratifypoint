"""save_record: validate one record, ask the user, then store it."""

from datetime import date

from ..knowledge import Duplicate, duplicate_of
from ..model import form_errors
from ..model.form import Record
from ..model.scope import scopes_text, with_stored_paths
from ..presentation import errors_text
from ..presentation.window import card, head_lines, noun
from .checks import author_problems, record_problems
from .session import CommandError, Session, Window
from .versions import create


class Saver:
    """Save one proposal only after its MCP confirmation has been accepted."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def save(self, proposal: object) -> str:
        if not isinstance(proposal, dict):
            raise CommandError("record: expected one record object.\n")
        record = with_stored_paths(proposal)
        errors = form_errors(record)
        if errors:
            raise CommandError(errors_text(errors))
        saved, _ = self.session.records()
        errors = author_problems(self.session) + record_problems(
            self.session, record, {stored["id"]: stored for stored in saved}
        )
        if errors:
            raise CommandError(errors_text(errors))
        duplicate = duplicate_of(record, saved, date.today().isoformat())
        if duplicate is not None:
            return _repeat(record, duplicate)
        answer = self.session.ask(
            Window(
                "\n".join(head_lines(record)),
                ("approve", "cancel", "change"),
                question=f"Save this {noun(str(record['kind']))}?",
                details=card(record),
            )
        )
        if answer.option == "cancel":
            return f"Not saved: Skip selected for {record['title']!r}.\n"
        if answer.option == "change":
            correction = self.session.ask(
                Window(
                    f"Change {record['title']!r}",
                    (),
                    question="What to change?",
                    field="Requested changes",
                )
            )
            return (
                f"Not saved: requested changes: {correction.text!r}. "
                "Revise the record and call save_record again for confirmation.\n"
            )
        if answer.option != "approve":
            raise CommandError(f"Save {record['title']!r}: no approval received.\n")
        with self.session.writing(answer):
            saved, _ = self.session.records()
            problems = record_problems(
                self.session, record, {stored["id"]: stored for stored in saved}
            )
            if problems:
                raise CommandError(errors_text(problems))
            duplicate = duplicate_of(record, saved, date.today().isoformat())
            if duplicate is not None:
                return _repeat(record, duplicate)
            stored = create(
                self.session.project, record, self.session.client, "elicitation"
            )
            return f"Saved as {stored['id']}.\n{card(stored)}\n"


def _repeat(record: Record, duplicate: Duplicate) -> str:
    saved = duplicate.record
    if duplicate.kind == record["kind"] == saved["kind"] and not duplicate.news:
        return (
            f"Already recorded: {saved['id']} {saved['title']!r}, applies to "
            f"{scopes_text(saved['scopes'], saved.get('exclusions'))}.\n"
        )
    if duplicate.kind == "profile":
        return (
            f"Same entity as {saved['id']}. "
            f'Read it with get_record(ids=["{saved["id"]}"]) before '
            "proposing edit_record with action replace. Send the complete "
            "properties object, preserving unchanged properties.\n"
        )
    return (
        f"Same knowledge and scope as {saved['id']}. "
        f'Read it with get_record(ids=["{saved["id"]}"]) before '
        "proposing edit_record with action replace and "
        f"kind {duplicate.kind!r} to combine the confirmed details.\n"
    )
