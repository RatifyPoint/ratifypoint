"""edit_record: plan one change, confirm its contents, then persist it."""

from dataclasses import dataclass, field
from datetime import date

from ..knowledge import Lifecycle, knowledge_hash
from ..knowledge.related import incoming_links, related_snapshot
from ..logging import LogCollector
from ..model import FORM, form_errors, normalized
from ..model.form import MAX_RELATED, Record
from ..model.ids import short_id
from ..model.json import JSONValue
from ..model.profile import profile_properties
from ..model.scope import with_stored_paths
from ..presentation import errors_text
from ..presentation.window import RecordReview
from ..request import CommandError
from ..request.context import RequestContext, Window
from ..request.parameters import EditRecordParams
from ..storage import Store, write_record
from ..storage.files import snapshot as store_snapshot
from .checks import record_problems
from .confirmation import Publication, confirm, writing
from .identities import RecordIds
from .versions import create, now, retire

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
    replacement: dict[str, object] | None = None
    related_review: dict[str, str] | None = None

    @property
    def unchanged(self) -> bool:
        return (
            self.action == "replace"
            and len(self.targets) == 1
            and self.replacement is not None
            and normalized(self.replacement) == normalized(self.targets[0])
        )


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
    records, damaged = store_snapshot(store)
    if damaged:
        raise CommandError(errors_text(damaged))
    every = {record["id"]: record for record in records}
    change = _plan(ctx, every)
    log.bind(records_loaded=len(records), targets=len(change.targets))
    if change.unchanged:
        log.result("unchanged")
        return f"Unchanged: {change.targets[0]['id']}; supplied fields already match.\n"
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
        if change.action in {"replace", "delete", "restore", "close"}:
            incoming = incoming_links(
                Lifecycle(records, date.today().isoformat()), change.targets
            )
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
    if change.action == "replace":
        assert change.replacement is not None
        ids = [record["id"] for record in change.targets]
        new = create(
            store,
            ctx.author,
            records,
            change.replacement,
            ctx.client,
            "elicitation",
            change.targets,
            provenance=provenance,
        )
        return f"Replaced: {', '.join(ids)} → {new['id']}."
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
    if change.action == "delete":
        retire(
            store, ctx.author, target, "outdated", "elicitation", provenance=provenance
        )
        return f"Deleted: {target['id']} is outdated and no longer delivered."
    if change.action == "restore":
        retire(store, ctx.author, target, "active", "elicitation")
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
        snapshot = related_snapshot(
            linked, Lifecycle(records, date.today().isoformat())
        )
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
        store.records,
        {
            **record,
            **changes,
            "state_changed": {
                "by": ctx.author.as_record(store),
                "at": now(),
                "confirmation": "elicitation",
            },
        },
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
    if "ids" in proposal:
        candidates = proposal["ids"]
        if action != "replace" or "id" in proposal:
            raise CommandError(
                "edit.ids: only replace can merge records; supply ids or id.\n"
            )
        if not isinstance(candidates, list) or len(candidates) < 2:
            raise CommandError(
                "replace.ids: expected at least two distinct record ids.\n"
            )
        ids = []
        for key in candidates:
            if not isinstance(key, str):
                raise CommandError("replace.ids: expected string record ids.\n")
            ids.append(key)
        if len(set(ids)) != len(ids):
            raise CommandError("replace.ids: record ids must be distinct.\n")
    else:
        identity = proposal.get("id")
        if not isinstance(identity, str):
            raise CommandError("edit.id: expected a record id.\n")
        ids = [identity]
    missing = [key for key in ids if key not in every]
    if missing:
        raise CommandError(f"edit.id: records do not exist: {', '.join(missing)}.\n")
    targets = [every[key] for key in ids]
    for target in targets:
        allowed = ("outdated", "replaced") if action == "restore" else ("active",)
        state = target["state"]
        if action not in ("restore", "replace"):
            lifecycle = Lifecycle(every.values(), date.today().isoformat())
            if lifecycle.states[target["id"]] == "active":
                state = "active"
        if state not in allowed:
            raise CommandError(
                f"{action}: {target['id']} is {target['state']}; "
                f"expected {', '.join(allowed)}.\n"
            )
    if action == "replace":
        return _replacement(ctx, targets, every, proposal)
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
        review = related_snapshot(
            target, Lifecycle(every.values(), date.today().isoformat())
        )
    return Change(action, targets, fields, related_review=review)


def _replacement(
    ctx: RequestContext[EditRecordParams],
    targets: list[Record],
    every: dict[str, Record],
    proposal: dict[str, JSONValue],
) -> Change:
    base = targets[0]
    updates = with_stored_paths(
        {
            name: value
            for name, value in proposal.items()
            if name not in {"id", "ids", "action", "clear"}
        },
        ctx.project.key,
        ctx.store(base["id"].partition("~")[0]).scope_family(ctx.project.name),
    )
    cleared = proposal.get("clear", [])
    if not isinstance(cleared, list):
        raise CommandError("replace.clear: expected a list of field names.\n")
    clear = []
    for name in cleared:
        if not isinstance(name, str):
            raise CommandError("replace.clear: expected a list of field names.\n")
        clear.append(name)
    if not updates and not clear and len(targets) == 1:
        raise CommandError("replace: no changed fields supplied.\n")
    kind = updates.get("kind", base["kind"])
    if not isinstance(kind, str) or kind not in FORM:
        raise CommandError(f"replace.kind: unknown kind {kind!r}.\n")
    names = {"kind", *(field.name for field in FORM[kind])}
    unknown = set(clear) - (names - {"kind"})
    if unknown:
        raise CommandError(
            f"replace.clear: unknown fields: {', '.join(sorted(unknown))}.\n"
        )
    replacement = {name: value for name, value in base.items() if name in names}
    if kind == "profile" and base["kind"] == "profile":
        replacement["properties"] = profile_properties(base["properties"])
    replacement.update(updates)
    for name in clear:
        replacement.pop(name, None)
    errors = form_errors(replacement)
    if not errors:
        errors = record_problems(ctx.project, replacement, every)
    if errors:
        raise CommandError(errors_text(errors))
    return Change("replace", targets, replacement=replacement)


def _window(change: Change, review: RecordReview) -> Window:
    target = change.targets[0]
    kind = target["kind"].upper()
    title = review.title(target["id"])
    fields = change.fields
    if change.replacement is not None:
        replacement = change.replacement
        if len(change.targets) == 1:
            operation = f"EDIT {kind}"
            details = review.changes(target, replacement)
        else:
            operation = f"MERGE INTO {str(replacement['kind']).upper()}"
            title = str(replacement["title"])
            details = (
                "Replaces\n"
                + review.targets(change.targets)
                + "\n\n"
                + review.contents(replacement)
            )
        start = replacement.get("effective_from")
        if isinstance(start, str) and start > date.today().isoformat():
            details += (
                f"\n\nThe previous version remains current until {start}, "
                "unless its own validity ends earlier."
            )
    elif change.action == "rename_area":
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
