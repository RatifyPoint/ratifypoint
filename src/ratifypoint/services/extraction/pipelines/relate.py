"""Find directed semantic links between interpreted utterances."""

from ..contracts import Contract, Relation
from ..question import Question


class Endpoint(Contract):
    id: str
    claim: str
    meaning: dict[str, object]


class PairInput(Contract):
    left: Endpoint
    right: Endpoint


QUESTION = Question(
    PairInput,
    Relation,
    "Identify the most specific relationship. Forward means left acts on right, "
    "reverse means right acts on left. Only use contradicts for unresolved conflicts "
    "in overlapping scopes. A cancelled date does not cancel technology choice. "
    "A reason points to the decision. Rejection cancels the specific proposal. "
    "Use answers for resolution of an actual question. Require direct evidence "
    "for a dependency. Shared vocabulary alone is unrelated.",
)
