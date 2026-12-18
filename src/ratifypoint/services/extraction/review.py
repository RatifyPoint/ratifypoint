"""Construct portable evidence from real archive coordinates, never agent paths."""

import hashlib
from collections import Counter
from dataclasses import dataclass

from ...knowledge import secrets_in
from ...model.provenance import Provenance
from ..search import Material
from .contracts import Proposal
from .fragments import fingerprint
from .journal import Run
from .tasks import assertions, source_id


@dataclass(frozen=True)
class Draft:
    id: str
    claim: str
    change: Proposal

    def revise(self, run: Run) -> None:
        """Reconsider the whole claim before any of its changes are published."""
        siblings = [d.id for d in drafts(run).values() if d.claim == self.claim]
        if any(run.outcomes.get(key) == "applied" for key in siblings):
            raise ValueError("Already applied. Start a new run to edit it.")
        for key in siblings:
            run.outcomes.pop(key, None)
        run.reconsider(self.claim)

    def grounds(self, run: Run) -> dict[str, object]:
        """Show source location and interpretation only during review."""
        assertion = assertions(run)[self.claim]
        return {
            "source": run.selection.source,
            "file": run.discover[source_id(self.claim)].file,
            "location": assertion.location,
            "section": assertion.section,
            "assertion": assertion.text,
            "interpretation": run.meaning(self.claim),
        }

    def evidence(self, run: Run, documents: dict[str, Material]) -> Provenance:
        claims = assertions(run)
        refs = {c for ids in self.change.basis.values() for c in ids if c != "agent"}
        refs.add(self.claim)
        citations = {}
        for cid in sorted(refs):
            claim = claims[cid]
            file = run.discover[source_id(cid)].file
            doc = documents[file].citation
            anchor = {
                "id": doc.reference(claim.start, claim.end),
                "sha256": doc.revision,
                "text_hash": hashlib.sha256(claim.text.encode()).hexdigest(),
            }
            if run.selection.quotes:
                anchor["quote"] = claim.text[:240]
            citations[cid] = [anchor]
        origin: dict[str, object] = {
            "method": "archive/v1",
            "anchors": citations,
            "fields": self.change.basis,
            "claim": self.claim,
        }
        if secrets_in(origin):
            raise ValueError("Sensitive excerpt. Restart without quotes.")
        return Provenance.model_validate(origin)


def drafts(run: Run) -> dict[str, Draft]:
    proposals = {}
    for cid, row in run.propose.items():
        for i, change in enumerate(row.proposals):
            key = fingerprint([cid, i, change.model_dump()])[:20]
            proposals[key] = Draft(key, cid, change)
    return proposals


def summary(run: Run) -> dict[str, object]:
    actions = Counter(p.action for row in run.propose.values() for p in row.proposals)
    return {
        "run": run.id,
        "phase": run.phase,
        "files": len(run.revisions),
        "fragments_processed": len(run.discover),
        "fragments": sum(plan.chunks for plan in run.plans.values())
        if len(run.plans) == len(run.revisions)
        else None,
        "warnings": {
            file: plan.warnings for file, plan in run.plans.items() if plan.warnings
        },
        "claims": len(assertions(run)),
        "interpreted": len(run.conditions),
        "completed_rows": run.completed_rows(),
        "identities": len(run.identity),
        "pairs": len(run.relate),
        "conflicts": sum(r.relation == "contradicts" for r in run.relate.values()),
        "unresolved": [
            {"fragment": key, "reason": row.uncertain}
            for key, row in run.discover.items()
            if row.uncertain
        ],
        "actions": dict(actions),
        "outcomes": dict(Counter(run.outcomes.values())),
        "reused": run.reused,
    }
