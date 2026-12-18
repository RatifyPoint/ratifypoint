"""save_record: validate one record, ask the user, then store it."""

from datetime import date

from ..knowledge import Duplicate, duplicate_of
from ..logging import LogCollector
from ..model import form_errors
from ..model.form import Record
from ..model.scope import scopes_text, with_stored_paths
from ..presentation import errors_text
from ..presentation.window import RecordReview, card
from ..request import CommandError
from ..request.context import RequestContext, Window
from ..request.parameters import SaveRecordParams
from ..storage.files import snapshot
from ..storage.project import DEFAULT
from .checks import record_problems
from .confirmation import Publication, confirm, writing
from .identities import RecordIds
from .versions import create


def save_record(
    ctx: RequestContext[SaveRecordParams],
    log: LogCollector,
    *,
    publication: Publication | None = None,
) -> str:
    """Validate, confirm and recheck one proposal before publishing it."""
    proposal = ctx.params.record
    destination = ctx.params.store or DEFAULT
    log.parameters(record_fields=len(proposal))
    store = ctx.store(destination)
    saved, problems = snapshot(store)
    if problems:
        raise CommandError(errors_text(problems))
    log.bind(records_loaded=len(saved))
    every = {row["id"]: row for row in saved}
    resolved = RecordIds(every).proposal(proposal)
    record = with_stored_paths(
        dict(resolved),
        ctx.project.key,
        store.scope_family(ctx.project.name),
    )
    errors = form_errors(record)
    if errors:
        raise CommandError(errors_text(errors))
    duplicate = _validate(ctx, record, every)
    if duplicate is not None:
        log.result("duplicate")
        return _repeat(record, duplicate)
    log.info("Proposal validated")
    review = RecordReview(ctx.project.scope_keys, every)
    answer = confirm(
        ctx,
        log,
        Window(
            text=f"NEW {str(record['kind']).upper()}",
            options={"approve": "Save", "change": "Request changes", "cancel": "Skip"},
            title=str(record["title"]),
            details=review.contents(record),
        ),
        store,
        publication,
    )
    if answer.option == "cancel":
        log.result("skipped")
        return f"Not saved: Skip selected for {record['title']!r}.\n"
    if answer.option == "change":
        correction = confirm(
            ctx,
            log,
            Window(
                text=str(record["title"]),
                options={},
                title="Requested changes",
                details="What should the agent change before asking again?",
            ),
        )
        log.result("changes_requested")
        return f"Not saved: requested changes: {correction.text!r}. " + (
            "Use extract_archive revise, then confirm the corrected proposal.\n"
            if publication
            else "Revise the record and call save_record again for confirmation.\n"
        )
    with writing(ctx, log, answer, store, publication) as saved:
        current = {row["id"]: row for row in saved}
        current_refs = RecordIds(current)
        if current_refs.proposal(proposal) != resolved:
            raise CommandError(
                "Not saved: a referenced identity changed during approval."
            )
        duplicate = _validate(ctx, record, current)
        if duplicate is not None:
            log.result("duplicate")
            return _repeat(record, duplicate)
        stored = create(
            store,
            ctx.author,
            saved,
            record,
            ctx.client,
            "elicitation",
            provenance=publication.evidence if publication else None,
        )
        if publication:
            publication.outcome = "applied"
        log.bind(records_created=1)
        log.result("saved")
        return f"Saved as {stored['id']}.\n{card(stored)}\n"


def _validate(
    ctx: RequestContext[SaveRecordParams], record: Record, saved: dict[str, Record]
) -> Duplicate | None:
    """Check mutable facts both before the dialog and under the write lock."""
    problems = record_problems(ctx.project, record, saved)
    if problems:
        raise CommandError(errors_text(problems))
    return duplicate_of(record, saved.values(), date.today().isoformat())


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
