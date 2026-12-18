"""Public search and indexing services for the application layer."""

from .documents import Block, Document
from .lexical import folded, terms
from .monitor import Monitor
from .ranking import Hit, Results, search
from .reading import Reading, is_archive, read_many
from .records import RecordMatches, ranked_records, topic_matches
from .source import Source
from .structure import Material, materials, verify_selection

__all__ = [
    "Block",
    "Document",
    "Material",
    "materials",
    "verify_selection",
    "terms",
    "folded",
    "Monitor",
    "Source",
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
