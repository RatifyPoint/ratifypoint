"""edit_record: plan one change, confirm its contents, then persist it."""

from dataclasses import dataclass, field

from ..knowledge import Lifecycle, knowledge_hash
from ..knowledge.related import incoming_links, related_snapshot
from ..logging import LogCollector
from ..model.form import MAX_RELATED, Record
from ..model.ids import short_id
from ..model.time import now
from ..presentation import errors_text
from ..presentation.window import RecordReview
from ..request import CommandError
from ..request.context import RequestContext, Window
from ..request.parameters import EditRecordParams
from ..storage import Store, write_record
from ..storage.files import snapshot as store_snapshot
from .confirmation import Publication, confirm, writing
from .identities import RecordIds
from .save import propose
from .versions import metadata_change

ACTIONS = (
    "replace",
    "delete",
    "restore",
    "confirm",
    "close",
    "not_conflict",
    "link",
    "rename_area",
)


@dataclass
class Change:
    """The exact source records and proposed contents covered by one confirmation."""

    action: str
    targets: list[Record]
    fields: dict[str, str] = field(default_factory=dict)
    related_review: dict[str, str] | None = None


def edit_record(
    ctx: RequestContext[EditRecordParams],
    log: LogCollector,
    *,
    publication: Publication | None = None,
) -> str:
    """Confirm an exact change, then compare the locked targets before writing."""
    proposal = ctx.params.edit
    destination = ctx.params.store
    log.parameters(edit_fields=len(proposal))
    ids = proposal.get("ids", [proposal.get("id")])
    if proposal.get("action") != "rename_area":
        if not isinstance(ids, list) or not ids or not isinstance(ids[0], str):
            raise CommandError("edit: supply an id from context or search.")
        owner = ids[0].partition("~")[0]
        if destination is not None and destination != owner:
            raise CommandError(
                f"Record {ids[0]} belongs to {owner}, not {destination}."
            )
        destination = owner
    if destination is None:
        raise CommandError("rename_area: specify the store whose tags should change.")
    store = ctx.store(destination)
    if proposal.get("action") == "replace":
        return propose(ctx, log, store, publication)
    records, damaged = store_snapshot(store)
    if damaged:
        raise CommandError(errors_text(damaged))
    every = {record["id"]: record for record in records}
    change = _plan(ctx, every)
    log.bind(records_loaded=len(records), targets=len(change.targets))
    log.info("Proposed change validated")
    review = RecordReview(ctx.project.scope_keys, every)
    answer = confirm(ctx, log, _window(change, review), store, publication)
    if answer.option == "cancel":
        log.result("skipped")
        return f"Not changed: Skip selected for {change.action}.\n"
    with writing(ctx, log, answer, store, publication) as records:
        current = {record["id"]: record for record in records}
        for target in change.targets:
            if current.get(target["id"]) != target:
                raise CommandError(
                    f"Not changed: {target['id']} changed "
                    "after confirmation began. "
                    "Read it again and propose a new edit.\n"
                )
        if _plan(ctx, current) != change:
            raise CommandError(
                f"Not applied: targets or related knowledge for {change.action} "
                f"in {store.name} changed during confirmation."
            )
        incoming = []
        if change.action in {"delete", "restore", "close"}:
            incoming = incoming_links(Lifecycle(records, now()), change.targets)
        message = _apply(
            ctx, change, store, records, publication.evidence if publication else None
        )
        if incoming:
            message += (
                "\nReview records citing this version or its predecessors: "
                + ", ".join(short_id(identity) for identity in incoming)
            )
        if publication:
            publication.outcome = "applied"
        log.bind(records_changed=len(change.targets))
        log.result("edited")
        return message + "\n"


def _apply(
    ctx: RequestContext[EditRecordParams],
    change: Change,
    store: Store,
    records: list[Record],
    provenance: dict[str, object] | None,
) -> str:
    fields = change.fields
    if change.action == "rename_area":
        for record in change.targets:
            areas = [
                fields["new_area"] if area == fields["area"] else area
                for area in record["areas"]
            ]
            _write(ctx, store, record, areas=list(dict.fromkeys(areas)))
        return (
            f"Renamed area {fields['area']!r} to {fields['new_area']!r} "
            f"in {len(change.targets)} records."
        )
    target = change.targets[0]
    if change.action in {"delete", "restore"}:
        deleting = change.action == "delete"
        changed = metadata_change(
            target,
            ctx.author,
            store,
            now(),
            provenance,
            state="outdated" if deleting else "active",
            replaced_by=None,
            answered_by=None,
        )
        write_record(store.records, changed)
        if deleting:
            return f"Deleted: {target['id']} is outdated and no longer delivered."
        return f"Restored: {target['id']} is delivered again."
    if change.action == "close":
        _write(ctx, store, target, answered_by=fields["answer_id"])
        return f"Closed: {target['id']} is answered by {fields['answer_id']}."
    if change.action == "not_conflict":
        marks = dict(target.get("marks") or {})
        marks["not_conflict"] = [*marks.get("not_conflict", []), fields["other_id"]]
        _write(ctx, store, target, marks=marks)
        return f"Not conflicting: {target['id']} and {fields['other_id']}."
    if change.action == "link":
        linked = {
            **target,
            "related": [*(target.get("related") or []), fields["other_id"]],
        }
        snapshot = related_snapshot(linked, Lifecycle(records, now()))
        marks = dict(target.get("marks") or {})
        marks["related_review"] = {
            **(marks.get("related_review") or {}),
            fields["other_id"]: snapshot[fields["other_id"]],
        }
        _write(ctx, store, target, related=linked["related"], marks=marks)
        return f"Linked: {target['id']} → {fields['other_id']}."
    assert change.related_review is not None
    marks = {
        **(target.get("marks") or {}),
        "checked": now(),
        "related_review": change.related_review,
    }
    _write(ctx, store, target, knowledge_hash=knowledge_hash(target), marks=marks)
    return f"Confirmed: {target['id']} is correct as it is."


def _write(
    ctx: RequestContext[EditRecordParams],
    store: Store,
    record: Record,
    **changes: object,
) -> None:
    """Audit service-field changes while preserving the record's knowledge."""
    write_record(
        store.records, metadata_change(record, ctx.author, store, now(), **changes)
    )


def _plan(ctx: RequestContext[EditRecordParams], every: dict[str, Record]) -> Change:
    proposal = RecordIds(every).proposal(ctx.params.edit)
    action = proposal.get("action")
    if not isinstance(action, str) or action not in ACTIONS:
        raise CommandError(f"edit.action: expected one of {', '.join(ACTIONS)}.\n")
    if action == "rename_area":
        if set(proposal) - {"action", "area", "new_area"}:
            raise CommandError("rename_area: use only action, area and new_area.\n")
        old, new = proposal.get("area"), proposal.get("new_area")
        if not isinstance(old, str) or not old or not isinstance(new, str) or not new:
            raise CommandError(
                "rename_area: area and new_area must be non-empty strings.\n"
            )
        targets = [
            record for record in every.values() if old in (record.get("areas") or [])
        ]
        if not targets:
            raise CommandError(f"rename_area: no record has area {old!r}.\n")
        return Change(action, targets, {"area": old, "new_area": new})
    identity = proposal.get("id")
    if not isinstance(identity, str) or identity not in every:
        raise CommandError(
            f"edit.id: expected an existing record id, got {identity!r}."
        )
    targets = [every[identity]]
    allowed = ("outdated", "replaced") if action == "restore" else ("active",)
    state = targets[0]["state"]
    if (
        action != "restore"
        and Lifecycle(every.values(), now()).states[identity] == "active"
    ):
        state = "active"
    if state not in allowed:
        raise CommandError(
            f"{action}: {identity} is {state}; expected {', '.join(allowed)}."
        )
    allowed_fields = {"id", "action"}
    if action == "close":
        allowed_fields.add("answer_id")
    if action in ("link", "not_conflict"):
        allowed_fields.add("other_id")
    unknown = set(proposal) - allowed_fields
    if unknown:
        raise CommandError(f"{action}: unknown fields: {', '.join(sorted(unknown))}.\n")
    target = targets[0]
    fields: dict[str, str] = {}
    if action == "close":
        answer = proposal.get("answer_id")
        if target["kind"] != "question":
            raise CommandError(f"close: {target['id']} is not a question.\n")
        if not isinstance(answer, str) or answer not in every:
            raise CommandError(
                f"close.answer_id: {answer!r} is not an existing record.\n"
            )
        fields["answer_id"] = answer
    if action in ("link", "not_conflict"):
        other = proposal.get("other_id")
        if not isinstance(other, str) or other not in every or other == target["id"]:
            raise CommandError(
                f"{action}.other_id: expected another existing record.\n"
            )
        if action == "link":
            links = target.get("related") or []
            if other in links or len(links) >= MAX_RELATED:
                raise CommandError(
                    f"link: {target['id']} already links to {other} "
                    f"or has {MAX_RELATED} links.\n"
                )
        fields["other_id"] = other
    review = None
    if action == "confirm":
        review = related_snapshot(target, Lifecycle(every.values(), now()))
    return Change(action, targets, fields, related_review=review)


def _window(change: Change, review: RecordReview) -> Window:
    target = change.targets[0]
    kind = target["kind"].upper()
    title = review.title(target["id"])
    fields = change.fields
    if change.action == "rename_area":
        operation = "RENAME TAG"
        title = f"{fields['area']} → {fields['new_area']}"
        details = "Affected records\n" + review.targets(change.targets)
    else:
        operation = f"{change.action.upper()} {kind}"
        details = review.contents(target)
        if change.action == "delete":
            details += (
                "\n\nAgents will stop receiving this record. History is retained."
            )
        elif change.action == "close":
            details += "\n\nAnswered by  " + review.title(fields["answer_id"])
        elif change.action == "link":
            details += "\n\nLink to  " + review.title(fields["other_id"])
        elif change.action == "not_conflict":
            operation = "DISMISS CONFLICT"
            details += "\n\nDoes not conflict with  " + review.title(fields["other_id"])
    return Window(
        text=operation,
        options={"approve": "Apply changes", "cancel": "Skip"},
        title=title,
        details=details,
    )
