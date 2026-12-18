"""Stable identities and source ranges for an extraction run."""

import hashlib
import json

from pydantic import Field

from .contracts import Contract


def fingerprint(payload: object) -> str:
    canonical = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


class FilePlan(Contract):
    """Number of source portions and warnings for a pinned document."""

    chunks: int = Field(ge=0)
    warnings: list[str]
