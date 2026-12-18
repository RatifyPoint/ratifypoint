"""Map applicability to concrete project paths, independently of record kind."""

from collections.abc import Set

from ..contracts import Conditions, Contract, Link, Scope
from ..question import Question


class Applicability(Contract):
    claim: str
    conditions: Conditions
    links: list[Link]


def check_basis(answer: Scope, claims: Set[str]) -> None:
    if missing := set(answer.basis) - claims - {"agent"}:
        raise ValueError(f"Unknown scope references: {sorted(missing)}")


QUESTION = Question(
    Applicability,
    Scope,
    "Which project paths are covered? Use project-relative paths or patterns, "
    "exclusions for exceptions, ['.'] for this project if justified. A specification "
    "does not assign itself to a project. Use scopes:[] when unclear. "
    "Use basis:[item ID] for explicit scope or ['agent'] for suggestions. Preserve "
    "environment separately. Supply check_paths for path examples.",
)
