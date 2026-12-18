"""Candidate discovery and exact, version-relative knowledge edits."""

from .changes import Review, patched_fields
from .impact import candidates

__all__ = ["Review", "candidates", "patched_fields"]
