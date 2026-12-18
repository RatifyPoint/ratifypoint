"""Resolve candidate mentions in their own claim context."""

from ..contracts import Contract, Identity, Mention
from ..question import Question


class ContextualMention(Mention):
    claim: str
    text: str


class Mentions(Contract):
    left: ContextualMention
    right: ContextualMention


QUESTION = Question(
    Mentions,
    Identity,
    "Do both mentions identify the same entity in context? Distinguish related "
    "technologies, homonyms and aliases. Return same, different, related or unknown "
    "and a short reason. Never assume transitivity.",
)
