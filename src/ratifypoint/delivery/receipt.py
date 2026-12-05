"""Versions included in a context response, retained in the client's own log."""

import hashlib
import json
import re
from dataclasses import dataclass

from ..model.form import Record

PREFIX = "RatifyPoint delivery v1: "


def revision(record: Record) -> str:
    """Fingerprint the actual record, including in-place edits and service fields."""
    text = json.dumps(record, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


@dataclass(frozen=True)
class DeliveryReceipt:
    """Exact source versions behind the summaries; complete excludes read errors.
    A receipt proves what the response contained, never agent compliance."""

    records: dict[str, str]
    complete: bool

    def __post_init__(self) -> None:
        if any(
            not identity or re.fullmatch(r"[0-9a-f]{64}", digest) is None
            for identity, digest in self.records.items()
        ):
            raise ValueError(
                "Invalid RatifyPoint delivery receipt: "
                "expected non-empty record ids and SHA-256 versions"
            )

    def text(self) -> str:
        return PREFIX + json.dumps(
            {"records": self.records, "complete": self.complete}, separators=(",", ":")
        )

    @classmethod
    def read(cls, text: str) -> "DeliveryReceipt | None":
        """Read the response's final line; no receipt means unknown delivery.
        Invalid receipts are errors, not evidence of missing records."""
        lines = text.rstrip().splitlines()
        if not lines or not lines[-1].startswith(PREFIX):
            return None
        try:
            payload = json.loads(lines[-1][len(PREFIX) :])
        except json.JSONDecodeError as error:
            raise ValueError(
                "Invalid RatifyPoint delivery receipt: malformed JSON"
            ) from error
        if not isinstance(payload, dict) or not isinstance(
            payload.get("complete"), bool
        ):
            raise ValueError(
                "Invalid RatifyPoint delivery receipt: expected complete boolean"
            )
        versions = payload.get("records")
        if not isinstance(versions, dict) or any(
            not isinstance(identity, str) or not isinstance(digest, str)
            for identity, digest in versions.items()
        ):
            raise ValueError(
                "Invalid RatifyPoint delivery receipt: "
                "expected record ids and SHA-256 versions"
            )
        return cls(versions, payload["complete"])
