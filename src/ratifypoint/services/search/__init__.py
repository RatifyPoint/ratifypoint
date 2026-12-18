"""Public search and indexing services for the application layer."""

from .config import EXCERPT_CHARS, RESPONSE_CHARS
from .documents import Block, Document
from .hybrid import Query
from .lexical import folded, terms
from .monitor import Monitor
from .ranking import Hit, Results, search
from .reading import Reading, is_archive, read_many
from .records import RecordMatches, ranked_records, topic_matches
from .selection import fit_response
from .source import RecordSource, Source
from .structure import Material, materials, verify_selection

__all__ = [
    "EXCERPT_CHARS",
    "RESPONSE_CHARS",
    "fit_response",
    "Block",
    "Document",
    "Material",
    "materials",
    "verify_selection",
    "terms",
    "folded",
    "Monitor",
    "Source",
    "Query",
    "RecordSource",
    "ranked_records",
    "topic_matches",
    "RecordMatches",
    "Reading",
    "read_many",
    "is_archive",
    "Results",
    "Hit",
    "search",
]
