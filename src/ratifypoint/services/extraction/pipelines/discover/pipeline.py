"""Read one indexed source range at a time and locate verbatim statements."""

from bisect import bisect_right
from importlib.resources import files

from ....search import Material
from ...contracts import Contract
from .config import CHUNK_CHARS
from .validation import Findings, validate

__all__ = ["CHUNK_CHARS", "INSTRUCTION", "Findings", "Passage", "read", "validate"]

INSTRUCTION = files(__package__).joinpath("prompt.md").read_text(encoding="utf-8")


class SourceBlock(Contract):
    id: str
    text: str


class Passage(Contract):
    file: str
    start: int
    blocks: list[SourceBlock]
    more_after: bool


def read(material: Material, start: int, continuation: int) -> Passage:
    """Keep connector block numbers even when a slice starts inside a block."""
    end = start + CHUNK_CHARS
    blocks: list[SourceBlock] = []
    cursor = start
    for index in range(
        bisect_right(material.block_ends, start), len(material.block_ends)
    ):
        stop = min(material.block_ends[index], end)
        if stop > cursor:
            blocks.append(
                SourceBlock(id=f"b{index + 1}", text=material.text[cursor:stop])
            )
        if stop == end:
            break
        cursor = stop
    return Passage(
        file=material.citation.path,
        start=start,
        blocks=blocks,
        more_after=end + continuation * CHUNK_CHARS < len(material.text),
    )
