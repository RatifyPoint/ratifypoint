"""FTS projections. Original punctuation and spelling stay in source passages."""

import re
import unicodedata
from collections.abc import Iterator

IDEOGRAPHS = re.compile(
    r"[\u3400-\u9fff\uf900-\ufaff\U00020000-\U000323af\u3040-\u30ff]+"
)
IDENTIFIER = re.compile(r"(?<![^\W_])[^\W_]+[./_:+#-][\w.+:#/-]*", re.UNICODE)
CAMEL = re.compile(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


def folded(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold().replace("i\u0307", "i")


def terms(text: str) -> Iterator[str]:
    for term in re.findall(
        r"[^\W_]+", folded(IDEOGRAPHS.sub(lambda m: " " + m[0] + " ", text))
    ):
        if IDEOGRAPHS.fullmatch(term):
            yield from term
            for i in range(len(term) - 1):
                yield term[i : i + 2]
        else:
            yield term
            if "ı" in term:
                yield term.replace("ı", "i")
    for technical in IDENTIFIER.findall(text):
        identifier = technical.rstrip(".")
        if any(c in identifier for c in "._/+:#-"):
            yield "id" + folded(identifier).encode().hex()


def projection(text: str) -> str:
    split = CAMEL.sub(" ", text)
    extra = " ".join(terms(split)) if split != text else ""
    return " ".join(terms(text)) + " " + extra
