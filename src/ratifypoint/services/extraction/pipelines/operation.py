"""Make publication intent explicit. Only a later direct approval can write."""

from ..contracts import Assessment, Contract, Operation, Reconciliation, Scope
from ..question import Question


class Disposition(Contract):
    current: Assessment
    comparison: Reconciliation
    scope: Scope
    kinds: list[str]


def check_intent(task: Disposition, answer: Operation) -> None:
    if not answer.needs_record and answer.action != "retire":
        return
    current = task.current
    if current.contradiction or current.incompatible_identities:
        raise ValueError(
            "Conflicting identity or unresolved contradiction. Use clarify."
        )
    comparison = task.comparison
    if answer.target:
        if answer.target != comparison.target:
            raise ValueError("Use the reconciled target or clarify the match")
        if answer.action == "answer" and comparison.relation != "answers":
            raise ValueError("Answer only a question marked as resolved by this claim")
        if answer.action == "retire" and comparison.relation != "retires":
            raise ValueError("Retire only a record marked as superseded by this claim")
    status = current.meaning["status"]
    unsettled = status in ("proposed", "unclear", "rejected", "cancelled", "open")
    if answer.action == "retire":
        if unsettled:
            raise ValueError("A proposal alone cannot retire active knowledge")
        return
    kinds = task.kinds
    if not kinds or not task.scope.scopes:
        raise ValueError("Missing kind or scope. Use clarify or archive_only.")
    if answer.target and len(kinds) != 1:
        raise ValueError("One answer or replacement needs exactly one kind")
    if set(kinds) & {"decision", "rule", "adr", "procedure"}:
        if unsettled or current.withdrawn:
            raise ValueError(
                "Unsettled or withdrawn directive. Use clarify or archive_only."
            )


QUESTION = Question(
    Disposition,
    Operation,
    "Apply the requested goal here. Decide what should change. Use archive_only "
    "for non-selected material, unchanged for duplicates, clarify for unresolved "
    "conflicts or missing applicability. Keep earlier decisions separate from later "
    "withdrawals. A rejection can be a lasting decision. Use reconciled target ID "
    "for answer, update or retire, reading it first. Each action needs a reason.",
)
