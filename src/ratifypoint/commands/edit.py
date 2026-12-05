"""edit_record: plan one change, confirm its contents, then persist it."""

import json
from dataclasses import dataclass, field
from datetime import date

from ..knowledge import Lifecycle, knowledge_hash
from ..knowledge.related import related_snapshot
from ..model import FORM, form_errors, normalized
from ..model.form import MAX_RELATED, Record
from ..model.profile import profile_properties
from ..model.scope import PATH_FIELDS, shown_scope, with_stored_paths
from ..presentation import errors_text
from ..presentation.window import card, field_label, value_text
from ..storage import write_record
from .checks import author_problems, record_problems
from .session import CommandError, Session, Window
from .versions import author, create, now, retire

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


class Editor:
    """One direct confirmation per edit, with no agent-supplied approval."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def edit(self, proposal: object) -> str:
        errors = author_problems(self.session)
        if errors:
            raise CommandError(errors_text(errors))
        records, _ = self.session.records()
        change = _plan(
            self.session, proposal, {record["id"]: record for record in records}
        )
        if change.unchanged:
            return (
                f"Unchanged: {change.targets[0]['id']}; "
                "supplied fields already match.\n"
            )
        answer = self.session.ask(_window(change))
        if answer.option == "cancel":
            return f"Not changed: Skip selected for {change.action}.\n"
        if answer.option != "approve":
            raise CommandError(f"Edit {change.action}: no approval received.\n")
        with self.session.writing(answer):
            records, _ = self.session.records()
            current = {record["id"]: record for record in records}
            for target in change.targets:
                if current.get(target["id"]) != target:
                    raise CommandError(
                        f"Not changed: {target['id']} changed "
                        "after confirmation began. "
                        "Read it again and propose a new edit.\n"
                    )
            if change.related_review is not None:
                snapshot = related_snapshot(
                    change.targets[0], Lifecycle(records, date.today().isoformat())
                )
                if snapshot != change.related_review:
                    raise CommandError(
                        "Not confirmed: related knowledge for "
                        f"{change.targets[0]['id']} "
                        "changed during confirmation. Review it and confirm again.\n"
                    )
            return self._apply(change) + "\n"

    def _apply(self, change: Change) -> str:
        project = self.session.project
        fields = change.fields
        if change.action == "replace":
            assert change.replacement is not None
            ids = [record["id"] for record in change.targets]
            new = create(
                project,
                change.replacement,
                self.session.client,
                "elicitation",
                change.targets,
            )
            return f"Replaced: {', '.join(ids)} → {new['id']}."
        if change.action == "rename_area":
            for record in change.targets:
                areas = [
                    fields["new_area"] if area == fields["area"] else area
                    for area in record["areas"]
                ]
                self._write(record, areas=list(dict.fromkeys(areas)))
            return (
                f"Renamed area {fields['area']!r} to {fields['new_area']!r} "
                f"in {len(change.targets)} records."
            )
        target = change.targets[0]
        if change.action == "delete":
            retire(project, target, "outdated", "elicitation")
            return f"Deleted: {target['id']} is outdated and no longer delivered."
        if change.action == "restore":
            retire(project, target, "active", "elicitation")
            return f"Restored: {target['id']} is delivered again."
        if change.action == "close":
            self._write(target, answered_by=fields["answer_id"])
            return f"Closed: {target['id']} is answered by {fields['answer_id']}."
        if change.action == "not_conflict":
            marks = dict(target.get("marks") or {})
            marks["not_conflict"] = [*marks.get("not_conflict", []), fields["other_id"]]
            self._write(target, marks=marks)
            return f"Not conflicting: {target['id']} and {fields['other_id']}."
        if change.action == "link":
            linked = {
                **target,
                "related": [*(target.get("related") or []), fields["other_id"]],
            }
            records, _ = self.session.records()
            snapshot = related_snapshot(
                linked, Lifecycle(records, date.today().isoformat())
            )
            marks = dict(target.get("marks") or {})
            marks["related_review"] = {
                **(marks.get("related_review") or {}),
                fields["other_id"]: snapshot[fields["other_id"]],
            }
            self._write(target, related=linked["related"], marks=marks)
            return f"Linked: {target['id']} → {fields['other_id']}."
        assert change.related_review is not None
        marks = {
            **(target.get("marks") or {}),
            "checked": now(),
            "related_review": change.related_review,
        }
        self._write(target, knowledge_hash=knowledge_hash(target), marks=marks)
        return f"Confirmed: {target['id']} is correct as it is."

    def _write(self, record: Record, **changes: object) -> None:
        """Audit service-field changes while preserving the record's knowledge."""
        write_record(
            self.session.project.records,
            {
                **record,
                **changes,
                "state_changed": {
                    "by": author(self.session.project.root),
                    "at": now(),
                    "confirmation": "elicitation",
                },
            },
        )


def _plan(session: Session, proposal: object, every: dict[str, Record]) -> Change:
    if not isinstance(proposal, dict):
        raise CommandError("edit: expected one edit object.\n")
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
        ids = proposal["ids"]
        if action != "replace" or "id" in proposal:
            raise CommandError(
                "edit.ids: only replace can merge records; supply ids or id.\n"
            )
        if (
            not isinstance(ids, list)
            or len(ids) < 2
            or not all(isinstance(key, str) for key in ids)
        ):
            raise CommandError(
                "replace.ids: expected at least two distinct record ids.\n"
            )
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
        return _replacement(session, proposal, targets, every)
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
    session: Session,
    proposal: dict[str, object],
    targets: list[Record],
    every: dict[str, Record],
) -> Change:
    base = targets[0]
    updates = with_stored_paths(
        {
            name: value
            for name, value in proposal.items()
            if name not in {"id", "ids", "action", "clear"}
        }
    )
    clear = proposal.get("clear", [])
    if not isinstance(clear, list) or not all(isinstance(name, str) for name in clear):
        raise CommandError("replace.clear: expected a list of field names.\n")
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
        errors = record_problems(session, replacement, every)
    if errors:
        raise CommandError(errors_text(errors))
    return Change("replace", targets, replacement=replacement)


def _window(change: Change) -> Window:
    identities = ", ".join(record["id"] for record in change.targets)
    if change.replacement is not None:
        before = change.targets[0]
        differences = []
        fields = dict.fromkeys(
            [
                "kind",
                *(field.name for field in FORM[before["kind"]]),
                *(field.name for field in FORM[str(change.replacement["kind"])]),
            ]
        )
        for name in fields:
            old, new = _shown(name, before), _shown(name, change.replacement)
            if old != new:
                differences.append(f"{field_label(name)}: {old} → {new}")
        details = "\n".join(differences)
        if len(change.targets) > 1:
            details += "\nMerged record:\n" + card(change.replacement)
        start = change.replacement.get("effective_from")
        if isinstance(start, str) and start > date.today().isoformat():
            details += (
                f"\nThe previous version remains current until {start}, "
                "unless its own validity ends earlier."
            )
    else:
        details = "\n\n".join(card(record) for record in change.targets)
        if change.fields:
            details += "\n" + value_text(change.fields)
        if change.action == "delete":
            details += (
                "\nIt will no longer be delivered to agents; history is retained."
            )
    return Window(
        f"{change.action}: {identities}",
        ("approve", "cancel"),
        question="Apply this change?",
        details=details,
    )


def _shown(name: str, record: Record) -> str:
    value = record.get(name)
    if value is None or value == "" or value == []:
        return "(none)"
    if name in PATH_FIELDS:
        return ", ".join(shown_scope(path) for path in value)
    if name == "properties":
        return json.dumps(value, ensure_ascii=False, indent=2)
    return value_text(value)
