"""Resolve each pointer against the exact text shown to the agent."""

from pydantic import ValidationError

from .....knowledge import secrets_in
from ....search import Material
from ...contracts import Claim, Contract, Corrections, LocatedFindings, Quote
from .config import CHUNK_CHARS


class Findings(Contract):
    claims: list[Quote]
    uncertain: str = ""


class Reply(Contract):
    """Validate the envelope first so one malformed quote cannot discard its peers."""

    claims: list[object]
    uncertain: str = ""


def validate(
    raw: object,
    material: Material,
    start: int,
    continuation: int,
    corrections: Corrections | None,
) -> Corrections | tuple[Findings, LocatedFindings]:
    """Keep valid entries during repairs and emit each absolute span just once."""
    reply = Reply.model_validate(raw)
    if secrets_in(reply.model_dump()):
        raise ValueError("Remove secret values from the discovery answer")
    if corrections and len(reply.claims) != len(corrections.errors):
        raise ValueError(
            f"Expected {len(corrections.errors)} corrected quotes for "
            f"{material.citation.path} at {start}, got {len(reply.claims)}"
        )

    accepted = list(corrections.accepted) if corrections else []
    uncertain = reply.uncertain or (corrections.uncertain if corrections else "")
    claims: dict[tuple[int, int], Claim] = {}
    errors: list[str] = []
    for selection in accepted:
        claim = locate(material, start, continuation, selection)
        claims[claim.start, claim.end] = claim
    for number, entry in enumerate(reply.claims, 1):
        try:
            selection = Quote.model_validate(entry)
            claim = locate(material, start, continuation, selection)
        except ValidationError as exc:
            messages = [
                ".".join(map(str, e["loc"])) + ": " + e["msg"]
                for e in exc.errors(include_input=False, include_url=False)
            ]
            errors.append(f"claims[{number}]: " + ", ".join(messages))
        except ValueError as error:
            errors.append(f"claims[{number}]: {error}")
        else:
            accepted.append(selection)
            claims[claim.start, claim.end] = claim
    if errors:
        return Corrections(accepted=accepted, errors=errors, uncertain=uncertain)
    return Findings(claims=accepted, uncertain=uncertain), LocatedFindings(
        file=material.citation.path,
        claims=[claims[span] for span in sorted(claims)],
        uncertain=uncertain,
    )


def locate(
    material: Material, start: int, continuation: int, selection: Quote
) -> Claim:
    """Occurrences count starts in the displayed block, including overlaps."""
    index = int(selection.block[1:]) - 1
    if index >= len(material.block_ends):
        raise ValueError(f"Unknown block {selection.block} in {material.citation.path}")
    left = max(start, material.block_ends[index - 1] if index else 0)
    right = min(start + CHUNK_CHARS, material.block_ends[index])
    if left >= right:
        raise ValueError(f"Block {selection.block} is outside this portion")
    quote = selection.quote
    if not quote.strip():
        raise ValueError(f"Blank quote in {selection.block}")
    visible_end = start + CHUNK_CHARS * (1 + continuation)
    stop = min(visible_end, right + len(quote) - 1)
    position = left - 1
    for _ in range(selection.occurrence or 1):
        position = material.text.find(quote, position + 1, stop)
        if position < 0:
            raise ValueError(
                f"No verbatim match in {selection.block} for occurrence "
                f"{selection.occurrence or 1}"
            )
    if (
        selection.occurrence is None
        and material.text.find(quote, position + 1, stop) >= 0
    ):
        raise ValueError(f"Repeated quote in {selection.block}, specify occurrence")
    block = material.document.blocks[index]
    return Claim(
        start=position, text=quote, section=block.section, location=block.location
    )
