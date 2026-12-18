"""Status of each atomic utterance."""

from ..contracts import Classification, Status, Utterance
from ..question import Question


class StatusInput(Utterance):
    classification: Classification


QUESTION = Question(
    StatusInput,
    Status,
    "Give the status of this speech act as stated at that time. A confirmed "
    "decision to reject, defer or withdraw is accepted. A suggestion made "
    "here stays proposed even when rejected later. Use rejected only if "
    "this claim itself describes a rejected state. A question without an "
    "answer stays open. Use asserted for reported facts, conditional for "
    "conditional approval.",
)
