"""Approve and publish a complete change to one knowledge store."""

from ..knowledge import Duplicate, duplicate_of
from ..knowledge.duplicates import matching_record
from ..logging import LogCollector
from ..model import normalized
from ..model.form import Record
from ..model.ids import short_id
from ..model.scope import scopes_text
from ..model.time import boundary, now
from ..presentation import errors_text
from ..presentation.window import RecordReview, card
from ..request import CommandError
from ..request.context import RequestContext, Window
from ..request.parameters import EditRecordParams, SaveRecordParams
from ..storage import Store
from ..storage.files import snapshot
from ..storage.project import DEFAULT
from .confirmation import Publication, confirm, writing
from .revisions import Proposal, plan
from .versions import publish


def save_record(
    ctx: RequestContext[SaveRecordParams],
    log: LogCollector,
    *,
    publication: Publication | None = None,
) -> str:
    """Validate new knowledge and any accompanying review in its destination."""
    log.parameters(record_fields=len(ctx.params.record))
    return propose(ctx, log, ctx.store(ctx.params.store or DEFAULT), publication)


def propose(
    ctx: RequestContext[SaveRecordParams | EditRecordParams],
    log: LogCollector,
    store: Store,
    publication: Publication | None,
) -> str:
    """Ask for missing decisions first. Only a complete plan can reach the user."""
    records, damaged = snapshot(store)
    if damaged:
        raise CommandError(errors_text(damaged))
    log.bind(records_loaded=len(records))
    fields = (
        ctx.params.edit
        if isinstance(ctx.params, EditRecordParams)
        else ctx.params.record
    )
    editing = isinstance(ctx.params, EditRecordParams)
    request = plan(
        ctx, store, records, fields, editing=editing, extraction=publication is not None
    )
    primary = request.revisions[0]
    if len(primary.targets) == 1 and normalized(primary.contents) == normalized(
        primary.targets[0]
    ):
        if len(request.revisions) > 1:
            raise CommandError(
                "Primary proposal is unchanged. Submit the affected record as primary."
            )
        log.result("unchanged")
        return (
            f"Unchanged: {primary.targets[0]['id']}; supplied fields already match.\n"
        )
    if request.held:
        return "Not saved. Resolve these questions with the user first:\n" + "\n".join(
            f"[{short_id(key)}] {question}" for key, question in request.held.items()
        )
    if duplicate := _duplicate(request, records):
        log.result("duplicate")
        return duplicate
    every = {record["id"]: record for record in records}
    review = RecordReview(ctx.project.scope_keys, every)
    if request.pending:
        return review.candidates(request.pending, ctx.project.local_key)
    window = _window(review, request)
    answer = confirm(ctx, log, window, store, publication)
    if answer.option == "cancel":
        log.result("skipped")
        return f"Not saved: Skip selected for {primary.contents['title']}.\n"
    if answer.option == "change":
        correction = confirm(
            ctx,
            log,
            Window(
                text="Requested changes",
                options={},
                title="What should the agent change before asking again?",
            ),
        )
        log.result("changes_requested")
        return f"Not saved. Requested changes: {correction.text!r}. " + (
            "Use extract_archive revise, then confirm the corrected proposal.\n"
            if publication
            else "Revise the proposal and request confirmation again.\n"
        )
    with writing(ctx, log, answer, store, publication) as current:
        checked = plan(
            ctx,
            store,
            current,
            fields,
            editing=editing,
            extraction=publication is not None,
        )
        if checked != request:
            raise CommandError(
                "Records changed during confirmation. Read and review again."
            )
        if duplicate := _duplicate(checked, current):
            log.result("duplicate")
            return duplicate
        stored = publish(
            store,
            ctx.author,
            current,
            checked.revisions,
            ctx.client,
            publication.evidence if publication else None,
        )
        if publication:
            publication.outcome = "applied"
    log.bind(records_created=len(stored))
    log.result("edited" if editing else "saved")
    lines = []
    for revision, saved in zip(request.revisions, stored, strict=True):
        if revision.targets:
            ids = ", ".join(record["id"] for record in revision.targets)
            lines.append(f"Replaced: {ids} → {saved['id']}.")
        else:
            lines.append(f"Saved as {saved['id']}.")
            if len(stored) == 1:
                lines.append(card(saved, ctx.project.local_key))
    if request.kept:
        lines.append("Kept: " + ", ".join(short_id(r["id"]) for r in request.kept))
    return "\n".join(lines) + "\n"


def _window(review: RecordReview, request: Proposal) -> Window:
    panels: list[tuple[str, str, str]] = []
    for revision in request.revisions:
        body, targets = revision.contents, revision.targets
        title = body["title"]
        if not targets:
            operation = f"NEW {body['kind'].upper()}"
            details = review.contents(body)
        elif len(targets) == 1:
            operation = f"EDIT {targets[0]['kind'].upper()}"
            title = review.title(targets[0]["id"])
            details = review.changes(targets[0], body)
        else:
            operation = f"MERGE INTO {body['kind'].upper()}"
            details = (
                "Replaces\n" + review.targets(targets) + "\n\n" + review.contents(body)
            )
        start = body.get("effective_from")
        if targets and start and boundary(start) > now():
            details += (
                f"\n\nThe previous version remains current until {start}, "
                "unless its own validity ends earlier."
            )
        panels.append((operation, title, details))
    if len(panels) == 1:
        operation, title, details = panels[0]
        if request.revisions[0].targets:
            options = {"approve": "Apply changes", "cancel": "Skip"}
        else:
            options = {"approve": "Save", "change": "Request changes", "cancel": "Skip"}
    else:
        operation = "UPDATE KNOWLEDGE"
        title = f"{len(panels)} changes together"
        details = "\n\n".join(
            f"{index}. {action} · {name}\n{body}"
            for index, (action, name, body) in enumerate(panels, 1)
        )
        options = {
            "approve": "Apply all",
            "change": "Request changes",
            "cancel": "Skip",
        }
    if request.kept:
        details += "\n\nUnchanged after review\n" + review.targets(request.kept)
    return Window(text=operation, title=title, details=details, options=options)


def _duplicate(request: Proposal, records: list[Record]) -> str | None:
    reviewed: list[Record] = []
    replaced = {r["id"] for change in request.revisions for r in change.targets}
    active = [record for record in records if record["id"] not in replaced]
    stamp = now()
    for revision in request.revisions:
        record = revision.contents
        if not revision.targets:
            duplicate = duplicate_of(record, active, stamp)
            if duplicate:
                message = _repeat(record, duplicate)
                if len(request.revisions) > 1:
                    return "No changes saved. " + message
                return message
        if matching_record(record, reviewed):
            raise CommandError(f"Duplicate proposal in batch: {record['title']}.")
        reviewed.append(record)
    return None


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
