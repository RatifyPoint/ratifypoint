"""Conditions of each atomic utterance."""

from ..contracts import Conditions, Utterance
from ..question import Question

QUESTION = Question(
    Utterance,
    Conditions,
    "Extract explicit environment, qualifying conditions, exceptions and "
    "normative strength. Use literal wording for conditions and exceptions, "
    "canonical environment production, staging or test when unambiguous. Do "
    "not assume a restriction is project-wide. Return {} if none.",
)
