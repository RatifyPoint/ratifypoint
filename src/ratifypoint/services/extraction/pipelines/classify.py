"""Classification of each atomic utterance."""

from ..contracts import Classification, Utterance
from ..question import Question

QUESTION = Question(
    Utterance,
    Classification,
    "Identify the speech act only. A decision to reject is rejection, a "
    "decision to postpone is deferral, withdrawing a prior approval is "
    "withdrawal. A report that approval is absent is not a rejection. An "
    "explicit norm is a requirement.",
)
