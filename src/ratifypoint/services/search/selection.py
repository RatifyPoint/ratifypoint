"""Share one response budget across the ranked knowledge and evidence lists."""

from collections.abc import Callable

from .config import RESPONSE_CHARS
from .ranking import Results
from .records import RecordMatches


def fit_response(
    records: RecordMatches,
    archive: Results,
    render: Callable[[int, int], str],
) -> str:
    """Keep ranked prefixes, counting all actual headers, scopes and warnings."""
    knowledge = len(records.hits)
    evidence = len(archive.hits)
    while knowledge >= 0:
        page = render(knowledge, evidence)
        if len(page) <= RESPONSE_CHARS:
            return page
        # Reserve one result from each channel when both are present.
        if evidence <= 1:
            knowledge -= 1
        elif knowledge <= 1:
            evidence -= 1
        else:
            record = records.hits[knowledge - 1]
            hit = archive.hits[evidence - 1]
            if record.topic or record.score >= hit.score + int(hit.exact):
                evidence -= 1
            else:
                knowledge -= 1
    raise ValueError("A single archive excerpt exceeded the search page limit.")
