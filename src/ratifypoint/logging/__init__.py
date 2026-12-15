"""Request diagnostics. Only the output module writes to a stream."""

from .collector import LogCollector, Source

__all__ = ["LogCollector", "Source"]
