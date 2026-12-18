"""Rank user-confirmed record files independently of archive passages."""

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass

from ...knowledge import Lifecycle
from ...model.form import FORM, Record
from ...model.topics import topic_key, topics

LIMIT = 50


@dataclass(frozen=True)
class RecordMatches:
    """Exact topic membership and ranked textual matches are disjoint."""

    topic: list[Record]
    other: list[Record]
    remaining: int
    filenames: set[str]


def _ordered(
    lifecycle: Lifecycle, words: set[str], kinds: list[str], states: list[str]
) -> list[Record]:
    candidates = [
        record
        for record in lifecycle.records
        if (not kinds or record["kind"] in kinds)
        and lifecycle.states[record["id"]] in (states or ["active"])
    ]
    if words:
        return _rank(candidates, words)
    return sorted(
        candidates,
        key=lambda record: (record["created_at"], record["id"]),
        reverse=True,
    )


def ranked_records(
    lifecycle: Lifecycle, query: str, kinds: list[str], states: list[str]
) -> tuple[list[Record], int, set[str]]:
    """Return the lexical candidate pool used for matching extraction claims."""
    words = set(_words(query))
    if query.strip() and not words:
        return [], 0, set()
    found = _ordered(lifecycle, words, kinds, states)
    shown = found[:LIMIT]
    return shown, len(found) - len(shown), _exact_filename_matches(query.strip(), shown)


def topic_matches(
    lifecycle: Lifecycle, query: str, kinds: list[str], states: list[str]
) -> RecordMatches:
    """Apply a separate budget to ordinary matches only after topic selection."""
    key = topic_key(query)
    words = set(_words(query))
    found = _ordered(lifecycle, words, kinds, states)
    tagged = []
    other = []
    for record in found:
        if key and key in topics(record):
            tagged.append(record)
        elif not key or words:
            other.append(record)
    shown = other[:LIMIT]
    exact = _exact_filename_matches(query.strip(), [*tagged, *shown])
    return RecordMatches(tagged, shown, len(other) - len(shown), exact)


def _exact_filename_matches(query: str, shown: list[Record]) -> set[str]:
    """Mark literal basenames when other visible records match only query words."""
    if len(shown) < 2 or not re.fullmatch(r"[\w+-]*(?:\.[\w+-]+)+", query):
        return set()
    # A path separator can precede the basename. A sentence-ending period can
    # follow it, whereas another extension or a child path continues the name.
    basename = re.compile(
        r"(?<![\w.+-])" + re.escape(query) + r"(?![\w+/\\-]|\.[\w.+-])"
    )
    matches = {
        record["id"]
        for record in shown
        if any(basename.search(text) for text in _strings(record))
    }
    return matches if len(matches) < len(shown) else set()


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", text).casefold())


def _rank(records: list[Record], words: set[str]) -> list[Record]:
    """BM25 with k1=1.2 and b=0.75: rare matches outweigh common words and
    long records do not win merely by repeating a term."""
    if not records:
        return []
    documents = [Counter(_words(" ".join(_strings(record)))) for record in records]
    lengths = [sum(document.values()) for document in documents]
    average = sum(lengths) / len(records)
    if not average:
        return []
    frequencies = Counter(
        word for document in documents for word in words & document.keys()
    )
    weights = {
        word: math.log1p((len(records) - count + 0.5) / (count + 0.5))
        for word, count in frequencies.items()
    }
    scored = []
    for record, document, length in zip(records, documents, lengths, strict=True):
        score = sum(
            weights[word]
            * (document[word] * 2.2)
            / (document[word] + 1.2 * (0.25 + 0.75 * length / average))
            for word in sorted(words & document.keys())
        )
        if score:
            scored.append((score, record))
    scored.sort(
        key=lambda match: (match[0], match[1]["created_at"], match[1]["id"]),
        reverse=True,
    )
    return [record for _, record in scored]


def _strings(record: Record) -> Iterator[str]:
    """The text of the form fields: profile name and properties, areas and
    scopes included; service fields are not text a user searches."""
    for field in FORM[record["kind"]]:
        yield from _texts(record.get(field.name))


def _texts(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    if isinstance(value, list):
        for item in value:
            yield from _texts(item)
    if isinstance(value, dict):
        for item in value.values():
            yield from _texts(item)
