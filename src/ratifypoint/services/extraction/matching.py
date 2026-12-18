"""High-recall blocking, followed by explicit agent decisions on candidate pairs."""

import re
from collections import Counter, defaultdict, deque
from collections.abc import Iterator
from dataclasses import dataclass

from ...knowledge import Lifecycle, edited
from ..search import folded, ranked_records, terms
from .contracts import Claim, Entities
from .fragments import fingerprint
from .journal import Run

NEIGHBORS = 6
REFERENCE = re.compile(r"\b[^\W\d_]+[-_]?\d[\w.-]*\b", re.UNICODE)


@dataclass(frozen=True)
class Pair:
    left: str
    right: str

    @property
    def id(self) -> str:
        return "p" + fingerprint([self.left, self.right])[:16]


def candidates(labels: dict[str, str]) -> Iterator[Pair]:
    """Bound common-term fanout. Explicit decision IDs bypass ranking."""
    recent: dict[str, deque[str]] = defaultdict(lambda: deque(maxlen=NEIGHBORS))
    references: dict[str, deque[str]] = defaultdict(lambda: deque(maxlen=NEIGHBORS))
    first: dict[str, str] = {}
    previous = ""
    for key, text in labels.items():
        matches: Counter[str] = Counter()
        for word in sorted(set(terms(text))):
            matches.update(recent[word])
            recent[word].append(key)
        linked = dict.fromkeys(k for k, _ in matches.most_common(NEIGHBORS))
        if previous:
            linked[previous] = None
        for ref in sorted(set(REFERENCE.findall(folded(text)))):
            if ref in first:
                linked[first[ref]] = None
            first.setdefault(ref, key)
            linked.update(dict.fromkeys(references[ref]))
            references[ref].append(key)
        for other in linked:
            yield Pair(other, key)
        previous = key


def mentions(meaning: dict[str, Entities]) -> dict[str, dict[str, str]]:
    observations = {}
    for cid, details in meaning.items():
        for i, entity in enumerate(details.entities):
            observations[f"{cid}.{i}"] = {
                "name": entity.name,
                "kind": entity.kind,
                "claim": cid,
            }
    return observations


def identity_pairs(names: dict[str, dict[str, str]]) -> dict[str, Pair]:
    pairs = {}
    labels = {key: entry["name"] for key, entry in names.items()}
    for pair in candidates(labels):
        a, b = names[pair.left], names[pair.right]
        if a["claim"] != b["claim"] and (
            folded(a["kind"]) == folded(b["kind"])
            or folded(a["name"]) == folded(b["name"])
        ):
            pairs[pair.id] = pair
    return pairs


def claim_pairs(
    run: Run,
    claims: dict[str, Claim],
    names: dict[str, dict[str, str]],
    identities: dict[str, Pair],
) -> dict[str, Pair]:
    labels = {
        cid: claim.text + " " + " ".join(x.name for x in run.entities[cid].entities)
        for cid, claim in claims.items()
    }
    pairs = {pair.id: pair for pair in candidates(labels)}
    positions = {cid: i for i, cid in enumerate(claims)}
    for key, match in run.identity.items():
        pair = identities[key]
        if match.match in ("same", "related"):
            linked = sorted(
                (names[pair.left]["claim"], names[pair.right]["claim"]),
                key=positions.__getitem__,
            )
            connected = Pair(*linked)
            pairs[connected.id] = connected
    return pairs


def inconsistent_identities(run: Run, pairs: dict[str, Pair]) -> set[str]:
    """A chain of 'same' edges must never override a known distinction."""
    groups: dict[str, set[str]] = {}
    for key, match in run.identity.items():
        if match.match != "same":
            continue
        a, b = pairs[key].left, pairs[key].right
        group = groups.get(a, {a}) | groups.get(b, {b})
        for member in group:
            groups[member] = group
    conflicts: set[str] = set()
    for key, match in run.identity.items():
        pair = pairs[key]
        if match.match == "different" and pair.right in groups.get(pair.left, set()):
            conflicts.update(member.rsplit(".", 1)[0] for member in groups[pair.left])
    return conflicts


def record_candidates(
    claim: Claim, details: Entities, memory: Lifecycle
) -> list[dict[str, object]]:
    """Include current and historical matches, with their actual lifecycle."""
    query = " ".join([claim.text, *(e.name for e in details.entities)])
    found, _, _ = ranked_records(
        memory, query, [], ["active", "closed", "replaced", "outdated"]
    )
    ranked = sorted(found, key=lambda r: memory.states[r["id"]] != "active")
    return [
        {
            k: r[k]
            for k in (
                "id",
                "kind",
                "title",
                "statement",
                "scopes",
                "exclusions",
                "areas",
                "effective_from",
                "effective_until",
                "when",
                "key",
                "value",
            )
            if r.get(k)
        }
        | {"state": memory.states[r["id"]], "hand_edited": edited(r)}
        for r in ranked[:NEIGHBORS]
    ]
