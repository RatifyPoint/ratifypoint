"""Source coordinates belong to the extracted text, independent of search windows."""

import re
from collections.abc import Iterator
from dataclasses import dataclass


@dataclass(frozen=True)
class Block:
    text: str
    location: str
    section: str = ""
    kind: str = "text"


@dataclass(frozen=True)
class Document:
    blocks: list[Block]
    metadata: str = ""
    links: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class Passage:
    start: int
    text: str
    location: str
    section: str
    kind: str

    @property
    def end(self) -> int:
        return self.start + len(self.text)


WINDOW = 850
BOUNDARY = re.compile(r"[\n。！？]|(?<=[.?!])\s+")


def passages(document: Document) -> Iterator[Passage]:
    """Pack prose without losing text. Isolate code and table rows."""
    offset = 0
    pending: Passage | None = None
    for block in document.blocks:
        if (
            pending
            and block.kind == pending.kind == "text"
            and block.section == pending.section
            and len(pending.text) + len(block.text) <= WINDOW
        ):
            pending = Passage(
                pending.start,
                pending.text + block.text,
                pending.location,
                pending.section,
                pending.kind,
            )
            offset += len(block.text)
            continue
        if pending:
            yield pending
            pending = None
        cursor = 0
        while cursor < len(block.text):
            end = min(cursor + WINDOW, len(block.text))
            if end < len(block.text):
                cuts = BOUNDARY.finditer(block.text, cursor + WINDOW // 2, end)
                end = max((cut.end() for cut in cuts), default=end)
            pending = Passage(
                offset + cursor,
                block.text[cursor:end],
                block.location,
                block.section,
                block.kind,
            )
            cursor = end
            if cursor < len(block.text):
                yield pending
                pending = None
        offset += len(block.text)
    if pending:
        yield pending
