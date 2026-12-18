"""Build typed pipeline inputs from the orchestrator's current snapshot."""

from collections import defaultdict
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from functools import cached_property

from ...knowledge import Lifecycle
from ..search import Material
from .contracts import Assessment, Claim, Contract, Link, Proposal, Utterance
from .journal import Run
from .matching import (
    Pair,
    claim_pairs,
    identity_pairs,
    inconsistent_identities,
    mentions,
    record_candidates,
)

CONTEXT_CHARS = 120


def source_id(claim_id: str) -> str:
    """A source anchor keeps its fragment ID followed by absolute offsets."""
    return "f" + claim_id[1:].split(".")[0]


def assertions(run: Run) -> dict[str, Claim]:
    return {
        f"c{fid[1:]}.{claim.start}.{claim.end}": claim
        for fid, findings in run.discover.items()
        for claim in findings.claims
    }


@dataclass
class Work:
    """A single scheduling pass. Never persist projections as trusted knowledge."""

    run: Run
    documents: dict[str, Material]
    memory: Lifecycle
    check: Callable[[Proposal], None]

    @cached_property
    def claims(self) -> dict[str, Claim]:
        return assertions(self.run)

    def utterances(
        self, done: Mapping[str, Contract]
    ) -> Iterator[tuple[str, Utterance]]:
        for cid, claim in self.claims.items():
            if cid in done:
                continue
            file = self.run.discover[source_id(cid)].file
            text = self.documents[file].text
            yield (
                cid,
                Utterance(
                    claim=claim.text,
                    start=claim.start,
                    end=claim.end,
                    section=claim.section,
                    context_before=text[
                        max(0, claim.start - CONTEXT_CHARS) : claim.start
                    ],
                    context_after=text[claim.end : claim.end + CONTEXT_CHARS],
                ),
            )

    @cached_property
    def names(self) -> dict[str, dict[str, str]]:
        return mentions({cid: self.run.entities[cid] for cid in self.claims})

    @cached_property
    def identities(self) -> dict[str, Pair]:
        return identity_pairs(self.names)

    @cached_property
    def relations(self) -> dict[str, Pair]:
        return claim_pairs(self.run, self.claims, self.names, self.identities)

    @cached_property
    def conflicts(self) -> set[str]:
        return inconsistent_identities(self.run, self.identities)

    @cached_property
    def links(self) -> dict[str, list[Link]]:
        links: dict[str, list[Link]] = defaultdict(list)
        for key, rel in self.run.relate.items():
            if rel.relation == "unrelated":
                continue
            pair = self.relations[key]
            a, b = pair.left, pair.right
            if rel.direction == "reverse":
                a, b = b, a
            for cid, other in ((a, b), (b, a)):
                links[cid].append(
                    Link(
                        source=a,
                        target=b,
                        relation=rel.relation,
                        reason=rel.reason,
                        other=self.claims[other].text,
                    )
                )
        return links

    def assessment(self, cid: str) -> Assessment:
        links = self.links[cid]
        return Assessment(
            claim=self.claims[cid].text,
            meaning=self.run.meaning(cid),
            links=links,
            incompatible_identities=cid in self.conflicts,
            withdrawn=any(
                link.target == cid and link.relation in ("cancels", "supersedes")
                for link in links
            ),
            contradiction=any(link.relation == "contradicts" for link in links),
        )

    def candidates(self, cid: str) -> list[dict[str, object]]:
        return record_candidates(self.claims[cid], self.run.entities[cid], self.memory)
