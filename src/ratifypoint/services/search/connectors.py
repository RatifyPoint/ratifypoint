"""Extract searchable text and positions from a single immutable byte snapshot."""

import csv
import io
import re
from collections.abc import Callable, Iterable
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

from markdown_it import MarkdownIt

from .documents import Block, Document

CODE_TYPES = frozenset(
    """
.py .pyi .c .h .cc .cpp .hpp .cs .go .rs .java .scala .kt .kts .swift .m .ts .tsx
.js .jsx .mjs .cjs .vue .svelte .rb .php .pl .sh .bash .zsh .ps1 .lua .sql .r .dart
.html .xml .xsd .css .scss .json .jsonl .yaml .yml .toml .ini .graphql .proto .ex .exs
""".split()
)
LINK = re.compile(r"\[\[([^|\]\n]+)(?:\|[^\]\n]*)?\]\]|\[[^\]\n]*\]\(([^)\n]+)\)")
CODE_HEADER = re.compile(
    r"^(?:async\s+)?(?:def|class|function|func|fn|interface|struct)\s+\w+"
)


def decode(raw: bytes) -> str:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    text = raw.decode("utf-8-sig")
    if "\x00" in text:
        raise ValueError("binary data in a text file")
    return text


def prose(text: str, section: str = "", code: bool = False) -> list[Block]:
    lines = text.splitlines(keepends=True)
    body: list[Block] = []
    start = 0
    for index, line in enumerate(lines):
        header = CODE_HEADER.match(line) if code else None
        if header or not line.strip():
            if index > start:
                body.append(
                    Block(
                        "".join(lines[start:index]),
                        f"line {start + 1}",
                        section,
                        "code" if code else "text",
                    )
                )
            start = index
            if header:
                section = header.group()
    if start < len(lines):
        body.append(
            Block(
                "".join(lines[start:]),
                f"line {start + 1}",
                section,
                "code" if code else "text",
            )
        )
    return body


def markdown(raw: bytes) -> Document:
    text = decode(raw)
    lines = text.splitlines(keepends=True)
    metadata = ""
    first = 0
    if lines and lines[0].strip() == "---":
        for i, line in enumerate(lines[1:], 1):
            if line.strip() in ("---", "..."):
                first = i + 1
                metadata = "".join(lines[1:i]).strip()
                break
    parser = MarkdownIt("commonmark").enable("table")
    tokens = parser.parse("".join(lines[first:]))
    headings: dict[int, str] = {}
    blocks: list[Block] = []
    if first:
        blocks.append(Block("".join(lines[:first]), "line 1", "", "properties"))
    cursor = first
    for index, token in enumerate(tokens):
        if not token.map or token.level or token.nesting == -1:
            continue
        start, stop = (n + first for n in token.map)
        if start < cursor:
            continue
        if token.type == "heading_open":
            depth = int(token.tag[1])
            headings = {k: v for k, v in headings.items() if k < depth}
            headings[depth] = tokens[index + 1].content
        section = " / ".join(headings.values())
        kind = {"fence": "code", "code_block": "code", "table_open": "table"}.get(
            token.type, "text"
        )
        if kind == "table" and start + 1 < stop:
            section = (section + " / " + lines[start].strip()).strip(" /")
        blocks.append(
            Block("".join(lines[cursor:stop]), f"line {start + 1}", section, kind)
        )
        cursor = stop
    if cursor < len(lines):
        blocks.append(
            Block(
                "".join(lines[cursor:]),
                f"line {cursor + 1}",
                " / ".join(headings.values()),
            )
        )
    links = tuple(dict.fromkeys(a or b for a, b in LINK.findall(text)))
    return Document(blocks, metadata, links)


def pdf(raw: bytes) -> Document:
    from pypdf import PdfReader

    if b"%PDF-" not in raw[:1024]:
        raise ValueError("Missing PDF header")
    reader = PdfReader(io.BytesIO(raw))
    blocks: list[Block] = []
    missing: list[str] = []
    for page_number, page in enumerate(reader.pages, 1):
        text = page.extract_text()
        if not text.strip():
            missing.append(str(page_number))
            continue
        page_label = f"page {page_number}"
        blocks.append(Block(text + "\n", page_label, page_label, "pdf"))
    warnings = (
        ("No extractable text on pages " + ", ".join(missing),) if missing else ()
    )
    return Document(blocks, warnings=warnings)


WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def word_text(paragraph: ElementTree.Element) -> str:
    return "".join(
        (n.text or "")
        if n.tag == WORD + "t"
        else "\n"
        if n.tag == WORD + "br"
        else "\t"
        if n.tag == WORD + "tab"
        else ""
        for n in paragraph.iter()
    )


def docx(raw: bytes) -> Document:
    with ZipFile(io.BytesIO(raw)) as doc:
        body = ElementTree.fromstring(doc.read("word/document.xml")).find(WORD + "body")
    if body is None:
        raise ValueError("DOCX has no document body")
    blocks: list[Block] = []
    headings: dict[int, str] = {}
    for number, element in enumerate(body, 1):
        if element.tag == WORD + "p":
            line = word_text(element)
            style = element.find(f"{WORD}pPr/{WORD}pStyle")
            if style is not None:
                depth = re.fullmatch(
                    r"Heading\s*(\d+)", style.get(WORD + "val", ""), re.I
                )
                if depth:
                    level = int(depth[1])
                    headings = {k: v for k, v in headings.items() if k < level}
                    headings[level] = line
            blocks.append(
                Block(line + "\n", f"paragraph {number}", " / ".join(headings.values()))
            )
        elif element.tag == WORD + "tbl":
            rows = (
                [word_text(c) for c in r.findall(WORD + "tc")]
                for r in element.findall(WORD + "tr")
            )
            blocks.extend(table(rows, f"table {number}", " / ".join(headings.values())))
    return Document(blocks)


def column_name(number: int) -> str:
    name = ""
    while number:
        number, digit = divmod(number - 1, 26)
        name = chr(65 + digit) + name
    return name


def table(
    rows: Iterable[Iterable[object]],
    label: str,
    section: str = "",
    offset: int = 0,
    column: int = 0,
) -> list[Block]:
    blocks: list[Block] = []
    for row_number, row in enumerate(rows, offset + 1):
        cells = [str(cell) for cell in row]
        if not any(cells):
            continue
        line = "\t".join(cells)
        if not blocks:
            section = (section + " / " + line).strip(" /")
        start = column_name(column + 1)
        end = column_name(column + len(cells))
        blocks.append(
            Block(
                line + "\n",
                f"{label} {start}{row_number}:{end}{row_number}",
                section,
                "row",
            )
        )
    return blocks


def spreadsheet(raw: bytes) -> Document:
    from python_calamine import load_workbook

    blocks: list[Block] = []
    with load_workbook(io.BytesIO(raw)) as book:
        for name in book.sheet_names:
            sheet = book.get_sheet_by_name(name)
            row, column = sheet.start or (0, 0)
            blocks.extend(table(sheet.to_python(), name, name, row, column))
    return Document(blocks)


def csv_document(raw: bytes) -> Document:
    text = decode(raw)
    try:
        dialect = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = csv.reader(io.StringIO(text, newline=""), dialect, strict=True)
    return Document(table(rows, "CSV"))


READERS: dict[str, Callable[[bytes], Document]] = {
    ".md": markdown,
    ".markdown": markdown,
    ".pdf": pdf,
    ".docx": docx,
    ".xls": spreadsheet,
    ".xlsx": spreadsheet,
    ".csv": csv_document,
    ".txt": lambda raw: Document(prose(decode(raw))),
}


def supported(path: Path) -> bool:
    ext = path.suffix.lower()
    return (
        ext in CODE_TYPES or ext in READERS or path.name in {"Dockerfile", "Makefile"}
    )


def extract(path: Path, raw: bytes) -> Document:
    reader = READERS.get(path.suffix.lower())
    if reader:
        return reader(raw)
    if supported(path):
        return Document(prose(decode(raw), code=True))
    raise ValueError(f"Unsupported archive document {path}")
