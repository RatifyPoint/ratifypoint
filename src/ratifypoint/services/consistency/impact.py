"""Find potentially affected approved knowledge. Only the agent judges meaning."""

from collections.abc import Iterable

from ...knowledge import Lifecycle
from ...knowledge.duplicates import normalize_text, same_entity
from ...knowledge.related import incoming_links
from ...model.form import Record
from ...model.scope import applies
from ...model.time import boundary
from ..search import folded, terms


def _shares_scope(a: Record, b: Record) -> bool:
    return any(
        applies(left["scopes"], left.get("exclusions") or [], path.removeprefix("./"))
        for left, right in ((a, b), (b, a))
        for path in right["scopes"]
    )


def _text(record: Record) -> str:
    return " ".join(
        [record["title"], record["statement"], *(record.get("steps") or [])]
    )


def candidates(
    lifecycle: Lifecycle,
    changes: Iterable[Record],
    targets: list[Record],
    entities: list[str],
) -> dict[str, str]:
    """Match explicit dependencies even across scopes, and subjects within scopes."""
    excluded = {record["id"] for record in targets}
    # A scheduled chain may deliver both the current and the pending version.
    # Only its latest version can accept another replacement.
    found: dict[str, str] = {}
    for key in incoming_links(lifecycle, targets):
        record = lifecycle.by_id[key]
        for successor in lifecycle.successors(record):
            record = successor
        if record["state"] == "active" and record["id"] not in excluded:
            found[record["id"]] = "cites a changed version"
    hints = {folded(entity.strip()) for entity in entities if entity.strip()}
    proposed = list(changes)
    for subject in [*targets, *proposed]:
        end = subject.get("effective_until")
        if end and boundary(end, end=True) <= lifecycle.at:
            continue
        title = normalize_text(subject["title"])
        words = set(terms(_text(subject)))
        for candidate in lifecycle.delivered:
            key = candidate["id"]
            if candidate["state"] != "active" or key in excluded or key in found:
                continue
            if not _shares_scope(subject, candidate):
                continue
            if same_entity(subject, candidate):
                found[key] = "same entity"
            elif (
                subject.get("key")
                and candidate.get("key")
                and normalize_text(subject["key"]) == normalize_text(candidate["key"])
            ):
                found[key] = "same fact key"
            elif title == normalize_text(candidate["title"]):
                found[key] = "same title"
            else:
                text = _text(candidate)
                if any(hint in folded(text) for hint in hints):
                    found[key] = "mentioned entity"
                else:
                    other = set(terms(text))
                    common = len(words & other)
                    if common >= 3 and 2 * common >= len(words | other):
                        found[key] = "similar wording"
    return found
