"""Compare each utterance with the visible versions of approved knowledge."""

from ..contracts import Contract, Reconciliation
from ..question import Question


class Comparison(Contract):
    current: str
    records: list[dict[str, object]]


def check_target(task: Comparison, answer: Reconciliation) -> None:
    if answer.target and not any(r["id"] == answer.target for r in task.records):
        raise ValueError("Select a supplied candidate ID")


QUESTION = Question(
    Comparison,
    Reconciliation,
    "Compare the utterance to confirmed knowledge. Check version, actual scope and "
    "environment. Choose new when there is no substantive match, otherwise give "
    "the relation and exact record target. Recently approved and currently in use "
    "can describe different things. Use get_record to inspect a candidate when needed.",
)
