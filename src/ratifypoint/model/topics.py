"""Topic names retain their spelling and punctuation across discovery and search."""

import unicodedata

from .form import Record


def topic_key(label: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", label).casefold().split())


def topics(record: Record) -> dict[str, str]:
    """Count a repeated label only once per knowledge record."""
    return {
        topic_key(label): " ".join(label.split())
        for label in record.get("areas") or []
        if label.strip()
    }
