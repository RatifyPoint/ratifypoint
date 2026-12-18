"""Polarity of each atomic utterance."""

from ..contracts import Polarity, Utterance
from ..question import Question

QUESTION = Question(
    Utterance,
    Polarity,
    "Identify explicit semantic negation and its object. Use negative with "
    "negated set to the exact negated action when denied or forbidden. A "
    "positive assertion that an option was rejected can itself be positive. "
    "Leave negated absent unless negative.",
)
