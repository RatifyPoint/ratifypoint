"""Timing of each atomic utterance."""

from ..contracts import Timing, Utterance
from ..question import Question

QUESTION = Question(
    Utterance,
    Timing,
    "Use observed_at for a reported observation or decision date. Use "
    "scheduled_for for a planned event. Use valid_from and valid_until only "
    "for explicit bounds on when a directive applies. A deadline or scheduled "
    "event alone is neither bound. Use YYYY-MM-DD. Preserve relative "
    "dates or activation events as literal trigger without inventing a date. "
    "Do not treat the meeting date as valid_from. Return {} if none.",
)
