"""Locate search evidence without synthesizing or rewriting source text."""

from .config import EXCERPT_CHARS
from .documents import BOUNDARY
from .hybrid import Query
from .lexical import folded, terms


def anchor(text: str, query: Query) -> int | None:
    """Prefer a literal phrase, then the sentence covering most query terms."""
    normalized = folded(text)
    for phrase in (query.exact, *query.phrases):
        if phrase and (position := normalized.find(phrase)) >= 0:
            return position
    best: int | None = None
    coverage = 0
    start = 0
    for end in [*(m.end() for m in BOUNDARY.finditer(normalized)), len(normalized)]:
        sentence = normalized[start:end]
        words = {
            word for word in terms(sentence) if word in query.words and word in sentence
        }
        if len(words) > coverage:
            coverage = len(words)
            best = start + min(sentence.index(word) for word in words)
        start = end
    return best


def excerpt(text: str, position: int) -> str:
    """Prefer complete sentences around the match and mark both cut edges."""
    if len(text) <= EXCERPT_CHARS:
        return text
    width = EXCERPT_CHARS - 2
    position = min(position, len(text) - 1)
    start = max(0, min(position - width // 3, len(text) - width))
    boundary = BOUNDARY.search(text, start, position) if start else None
    if boundary:
        start = min(boundary.end(), len(text) - width)
    end = start + width
    if end < len(text):
        endings = BOUNDARY.finditer(text, max(position, start + width // 2), end)
        end = max((match.end() for match in endings), default=end)
    return (
        ("…" if start else "")
        + text[start:end].strip()
        + ("…" if end < len(text) else "")
    )
