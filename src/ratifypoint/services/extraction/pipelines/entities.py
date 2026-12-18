"""Entities of each atomic utterance."""

from ..contracts import Entities, Utterance
from ..question import Question

QUESTION = Question(
    Utterance,
    Entities,
    "Extract named technologies, components, services, organizations, people "
    "and standards explicitly involved in THIS utterance. Use literal names, "
    "lowercase singular kind, no attributes, pronouns or ticket IDs. Keep "
    "explicit module paths and standard versions. Omit generic activities "
    "and common nouns. Keep homonymous names literal and use kind to "
    "distinguish them. Include "
    "subject and object only when supported. Return entities:[] if none.",
)
