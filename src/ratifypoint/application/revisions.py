"""Materialize complete revisions from confirmed-store proposals."""

from dataclasses import dataclass

from pydantic import ValidationError

from ..knowledge import Lifecycle
from ..model import FORM, form_errors, normalized
from ..model.form import Record
from ..model.json import JSONValue
from ..model.profile import profile_properties
from ..model.scope import with_stored_paths
from ..model.time import boundary, now
from ..presentation import errors_text
from ..request import CommandError
from ..request.context import RequestContext
from ..services.consistency import Review, candidates, patched_fields
from ..storage import Store
from .checks import record_problems
from .identities import RecordIds
from .versions import Revision


@dataclass(frozen=True)
class Proposal:
    """All revisions and the candidate decisions covered by one approval."""

    revisions: list[Revision]
    kept: list[Record]
    pending: dict[str, str]
    held: dict[str, str]


def _validate(
    ctx: RequestContext[object], record: Record, every: dict[str, Record]
) -> None:
    errors = form_errors(record)
    if not errors:
        errors = record_problems(ctx.project, record, every)
    if errors:
        raise CommandError(errors_text(errors))


def _active(every: dict[str, Record], identity: str) -> Record:
    if identity not in every:
        raise CommandError(f"edit.id: record does not exist in this store: {identity}.")
    record = every[identity]
    if record["state"] != "active":
        raise CommandError(
            f"replace: {identity} is {record['state']}; expected active."
        )
    return record


def _targets(proposal: dict[str, JSONValue], every: dict[str, Record]) -> list[Record]:
    if "ids" not in proposal:
        identity = proposal.get("id")
        if not isinstance(identity, str):
            raise CommandError("edit.id: expected a record id.")
        return [_active(every, identity)]
    ids = proposal["ids"]
    if "id" in proposal or not isinstance(ids, list) or len(ids) < 2:
        raise CommandError("replace.ids: supply at least two IDs instead of id.")
    targets = []
    for key in ids:
        if not isinstance(key, str):
            raise CommandError("replace.ids: expected string record ids.")
        targets.append(_active(every, key))
    if len(set(ids)) != len(ids):
        raise CommandError("replace.ids: record ids must be distinct.")
    return targets


def _replacement(
    ctx: RequestContext[object],
    targets: list[Record],
    every: dict[str, Record],
    proposal: dict[str, JSONValue],
) -> Record:
    base = targets[0]
    updates = with_stored_paths(
        {
            name: value
            for name, value in proposal.items()
            if name not in {"id", "ids", "action", "clear", "patches"}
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
    if "patches" in proposal:
        if len(targets) != 1:
            raise CommandError("patches require exactly one source version.")
        try:
            patched = patched_fields(base, proposal["patches"])
        except ValidationError as error:
            raise CommandError(
                f"Invalid patches: {error.errors(include_input=False)[0]['msg']}. "
                "Use field/old/new or step/op/text."
            ) from error
        except ValueError as error:
            raise CommandError(f"Cannot patch {base['id']}: {error}") from error
        if patched.keys() & updates.keys():
            raise CommandError("replace: cannot patch and replace the same field.")
        updates.update(patched)
    if updates.keys() & set(clear):
        raise CommandError("replace: cannot change and clear the same field.")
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
    _validate(ctx, replacement, every)
    # An existing effective start belongs to the predecessor. Inheriting it
    # would backdate a new edit and erase the intervening effective history.
    start = base.get("effective_from")
    if (
        start
        and boundary(start) <= now()
        and "effective_from" not in updates
        and normalized(replacement) != normalized(base)
    ):
        replacement.pop("effective_from", None)
    return replacement


def plan(
    ctx: RequestContext[object],
    store: Store,
    records: list[Record],
    fields: dict[str, JSONValue],
    *,
    editing: bool,
    extraction: bool,
) -> Proposal:
    """Resolve all identities against one snapshot before any user interaction."""
    every = {record["id"]: record for record in records}
    aliases = RecordIds(every)
    proposal = aliases.proposal(fields)
    raw = proposal.pop("review", {})
    if extraction and raw:
        raise CommandError("Archive publication cannot include additional changes.")
    try:
        review = Review.model_validate(raw)
    except ValidationError as exc:
        issue = exc.errors(include_input=False)[0]
        raise CommandError(f"review {issue['loc']}: {issue['msg']}") from exc

    targets = _targets(proposal, every) if editing else []
    assigned = {r["id"] for r in targets}

    def assign(reference: str) -> Record:
        key = aliases.resolve(reference)
        if key in assigned:
            raise CommandError(
                f"Review {key} only once. Use exactly one action per version."
            )
        assigned.add(key)
        return _active(every, key)

    kept = [assign(key) for key in review.keep]
    held = {assign(key)["id"]: question for key, question in review.hold.items()}
    primary_targets = targets + [assign(key) for key in review.replace]

    def new_record(fields: dict[str, JSONValue]) -> Record:
        body = with_stored_paths(
            dict(fields), ctx.project.key, store.scope_family(ctx.project.name)
        )
        _validate(ctx, body, every)
        return body

    body = (
        _replacement(ctx, targets, every, proposal) if editing else new_record(proposal)
    )
    revisions = [Revision(body, tuple(primary_targets))]
    for key, update in review.edit.items():
        target = assign(key)
        if not update or {"id", "ids", "action", "review"} & update.keys():
            raise CommandError(
                f"review.edit[{key}]: supply changed fields or patches only."
            )
        revised = _replacement(ctx, [target], every, aliases.proposal(update))
        if normalized(revised) == normalized(target):
            raise CommandError(f"review.edit[{key}] is unchanged. Use keep.")
        revisions.append(Revision(revised, (target,)))
    for addition in review.add:
        revisions.append(Revision(new_record(aliases.proposal(addition))))

    if extraction:
        return Proposal(revisions, kept, {}, {})
    memory = Lifecycle(records, now())
    affected = candidates(
        memory,
        (r.contents for r in revisions),
        [target for r in revisions for target in r.targets],
        review.entities,
    )
    pending = {key: reason for key, reason in affected.items() if key not in assigned}
    return Proposal(revisions, kept, pending, held)
