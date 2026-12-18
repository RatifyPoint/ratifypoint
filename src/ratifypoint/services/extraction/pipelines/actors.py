"""Actors of each atomic utterance."""

from ..contracts import Actors, Utterance
from ..question import Question

QUESTION = Question(
    Utterance,
    Actors,
    "Who spoke, proposed, decided or is responsible? Use literal names of "
    "named people or teams only. A speaker who reports a decision did not "
    "necessarily make it. Omit unknown roles. Return {} if none.",
)
