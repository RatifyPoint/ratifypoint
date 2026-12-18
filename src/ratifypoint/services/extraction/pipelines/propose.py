"""Form the content. RatifyPoint supplies validated routing and provenance."""

from collections.abc import Set

from ..contracts import (
    Assessment,
    Bodies,
    Changes,
    Contract,
    Operation,
    Proposal,
    Scope,
)
from ..question import Question


class RecordPlan(Contract):
    current: Assessment
    operation: Operation
    scope: Scope
    kinds: list[str]


def assemble(key: str, task: RecordPlan, answer: Bodies, claims: Set[str]) -> Changes:
    scope = task.scope
    kinds = task.kinds
    if len(answer.records) != len(kinds):
        raise ValueError(f"Provide one record per kind in order: {kinds}")
    proposals = []
    for kind, body in zip(kinds, answer.records, strict=True):
        if {"kind", "scopes", "exclusions", "question_id"} & (
            body.fields.keys() | body.basis.keys()
        ):
            raise ValueError(
                "Omit routing fields and their basis. RatifyPoint supplies them."
            )
        if key not in body.basis.get("statement", []):
            raise ValueError(f"statement must cite {key}")
        refs = {ref for ids in body.basis.values() for ref in ids}
        if unknown := refs - claims - {"agent"}:
            raise ValueError(f"Unknown claim references: {sorted(unknown)}")
        if task.current.meaning["status"] == "conditional" and kind in (
            "decision",
            "adr",
            "rule",
            "procedure",
        ):
            if not any(
                body.fields.get(field)
                for field in ("when", "preconditions", "effective_from")
            ):
                raise ValueError(
                    "An enforceable condition is required. Revise if unclear."
                )
        fields: dict[str, object] = {
            **body.fields,
            "kind": kind,
            "scopes": scope.scopes,
        }
        basis = {**body.basis, "scopes": scope.basis}
        if scope.exclusions:
            fields["exclusions"] = scope.exclusions
            basis["exclusions"] = scope.basis
        change = Proposal.model_validate(
            task.operation.model_dump()
            | {"record": fields, "basis": basis, "check_paths": scope.check_paths}
        )
        proposals.append(change)
    return Changes(proposals=proposals)


QUESTION = Question(
    RecordPlan,
    Bodies,
    "Write records:[{fields,basis}] in kinds order using get_record_form. Give "
    "title, statement, areas and all relevant fields in destination language, "
    "preserving existing properties on update. Omit kind, scopes, exclusions, "
    "question_id and their basis. RatifyPoint supplies them. For facts use "
    "source-stated. Preserve limits, temporal bounds and exceptions. Do not "
    "turn observed use into authorization or an approval into deployment. "
    "State what remains unknown when easily confused. Cite this item ID "
    "in basis.statement. Cite claim IDs for dates, decided_by, preconditions, when "
    "and when_to_deviate when provided. Mark suggested interpretation with 'agent'.",
)
