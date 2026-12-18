"""Query interpretation, candidate selection and fusion shared by both indexes."""

import json
import math
import re
import sqlite3
from collections import Counter
from dataclasses import dataclass
from functools import cached_property
from typing import TYPE_CHECKING

from .config import MIN_RELEVANCE
from .lexical import folded, terms

if TYPE_CHECKING:
    from .vectors import Vector

QUOTED = re.compile(r'"([^"]+)"')


@dataclass(frozen=True)
class Query:
    """One lazy query embedding per request, shared across all visible stores."""

    text: str

    @cached_property
    def phrases(self) -> tuple[str, ...]:
        return tuple(folded(p) for p in QUOTED.findall(self.text))

    @cached_property
    def exact(self) -> str:
        return folded(self.text.strip('"'))

    def matches_exactly(self, *fields: str) -> bool:
        """Preserve punctuation and never manufacture a phrase across fields."""
        return bool(self.exact) and any(self.exact in folded(text) for text in fields)

    @cached_property
    def words(self) -> set[str]:
        return set(terms(self.text))

    @cached_property
    def expression(self) -> str:
        return " OR ".join(f'"{word}"' for word in sorted(self.words))

    @cached_property
    def vector(self) -> "Vector":
        from .vectors import encoder

        return encoder().encode([self.text], query=True).reshape(-1)


def lexical(db: sqlite3.Connection, query: Query, limit: int) -> dict[int, float]:
    """Verify literal phrases before limiting the candidate set."""
    if not query.expression:
        return {}
    if query.phrases:

        def contains(path: str, metadata: str, section: str, body: str) -> bool:
            fields = [folded(field) for field in (path, metadata, section, body)]
            return all(any(p in field for field in fields) for p in query.phrases)

        db.create_function("contains_phrases", 4, contains, deterministic=True)
        rows = db.execute(
            """SELECT terms.rowid, -bm25(terms,1,1.6,2,0.6) AS score
               FROM terms JOIN spans ON terms.rowid=spans.id JOIN files USING(path)
               WHERE terms MATCH ? AND
                  contains_phrases(path,metadata,spans.section,spans.body)
               ORDER BY score DESC,terms.rowid LIMIT ?""",
            (query.expression, limit),
        )
    else:
        rows = db.execute(
            """SELECT rowid,-bm25(terms,1,1.6,2,0.6) AS score FROM terms
               WHERE terms MATCH ? ORDER BY score DESC,rowid LIMIT ?""",
            (query.expression, limit),
        )
    return dict(rows)


def semantic(
    db: sqlite3.Connection,
    query: Query,
    minimum: float,
    limit: int,
    eligible: set[int] | None,
) -> dict[int, float]:
    """Both sides are unit vectors. Apply the cosine floor before ranking."""
    if query.phrases or not query.words:
        return {}
    rows = db.execute(
        "SELECT spans.id,embedding FROM spans JOIN vectors USING(input_hash) "
        "WHERE embedding IS NOT NULL ORDER BY spans.id"
    )
    scores: dict[int, float] = {}
    while batch := rows.fetchmany(2048):
        if eligible is not None:
            batch = [row for row in batch if row[0] in eligible]
            if not batch:
                continue
        import numpy as np

        matrix = np.frombuffer(b"".join(r[1] for r in batch), dtype=np.float32).reshape(
            len(batch), -1
        )
        similarities = np.einsum("ij,j->i", matrix, query.vector)
        above = np.flatnonzero(similarities >= minimum)
        if len(above) > limit:
            above = above[np.argsort(-similarities[above], kind="stable")[:limit]]
        for i in above:
            scores[batch[i][0]] = float(similarities[i])
    return dict(sorted(scores.items(), key=lambda pair: -pair[1])[:limit])


def scores(
    db: sqlite3.Connection,
    query: Query,
    minimum: float,
    limit: int,
    source: str,
    warnings: list[str],
    *,
    eligible: set[int] | None = None,
) -> dict[int, tuple[float, bool]]:
    """Map passage IDs to a hybrid score and whether the text itself matched."""
    keywords = lexical(db, query, limit if eligible is None else -1)
    if eligible is not None:
        keywords = {row: score for row, score in keywords.items() if row in eligible}
    try:
        dense = semantic(db, query, minimum, limit, eligible)
    except Exception as exc:
        warnings.append(f"{source}: semantic search unavailable ({type(exc).__name__})")
        dense = {}

    text = _text_scores(db, keywords, query)
    combined: dict[int, tuple[float, bool]] = {}
    for row in text.keys() | dense.keys():
        lexical_score = text.get(row, 0.0)
        similarity = dense.get(row, 0.0)
        # A supporting channel can break ties. Neither channel is normalized
        # against its best candidate, which may itself be irrelevant.
        score = max(lexical_score, similarity) + 0.10 * min(lexical_score, similarity)
        if query.phrases or score >= MIN_RELEVANCE:
            combined[row] = score, row in text
    return combined


def _text_scores(
    db: sqlite3.Connection, keywords: dict[int, float], query: Query
) -> dict[int, float]:
    """Measure coverage in the same Unicode and identifier projection as FTS."""
    if not keywords:
        return {}
    rows = db.execute(
        "SELECT rowid,body,section,title,properties FROM terms "
        "WHERE rowid IN (SELECT value FROM json_each(?))",
        (json.dumps(list(keywords)),),
    )
    frequencies: Counter[str] = Counter()
    occurrences: dict[int, list[list[tuple[int, str]]]] = {}
    query_tokens = " " + " ".join(terms(query.text)) + " "
    complete_titles: set[int] = set()
    for row, body, section, title, properties in rows:
        # A question may contain a complete multi-word title even when the
        # fresh index has too few records for BM25 to distinguish rare words.
        title = title.strip()
        if " " in title and f" {title} " in query_tokens:
            complete_titles.add(row)
        occurrences[row] = [
            [(i, word) for i, word in enumerate(field.split()) if word in query.words]
            for field in (body, section, title, properties)
        ]
        frequencies.update({word for field in occurrences[row] for _, word in field})

    # Estimate rarity within eligible candidates. Missing terms cost one unit
    # of coverage, without the rarity bonus of a distinctive term we did find.
    weights = {
        word: 1 + math.log((len(keywords) + 1) / (count + 1))
        for word, count in frequencies.items()
    }
    total = math.fsum(weights.get(word, 1.0) for word in query.words)
    scores: dict[int, float] = {}
    for row, fields in occurrences.items():
        matched: set[str] = set()
        closest = 0.0
        for positions in fields:
            window: dict[str, int] = {}
            for index, word in positions:
                matched.add(word)
                window = {w: i for w, i in window.items() if index - i < 24}
                window[word] = index
                closest = max(closest, math.fsum(weights[w] for w in window))
        bm25 = keywords[row]
        coverage = (
            0.55 * math.fsum(weights[w] for w in matched) + 0.25 * closest
        ) / total
        if row in complete_titles:
            coverage = max(coverage, MIN_RELEVANCE)
        scores[row] = coverage + 0.20 * bm25 / (bm25 + 3)
    return scores
