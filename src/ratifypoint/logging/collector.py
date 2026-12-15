"""One ordered diagnostic record for a request, including rejected requests."""

from collections.abc import Callable
from datetime import UTC, datetime
from time import perf_counter
from typing import Literal, LiteralString
from uuid import uuid4

from .output import Level, emit, threshold

Source = Literal["cli", "mcp", "hook"]


class LogCollector:
    """Collect only code-owned messages and numeric or boolean observations.

    Text belonging to the caller (including exception messages) must stay out
    of diagnostics. The pipeline is the sole owner of finalization.
    """

    def __init__(self, source: Source, client: str | None) -> None:
        self.request_id = uuid4().hex
        self.source = source
        self.client = client
        self.operation = "unknown"
        self._started_at = datetime.now(UTC)
        self._start = perf_counter()
        self._wait = 0.0
        self._threshold = threshold()
        self._severity = Level.INFO
        self._result: str = "success"
        self._params: dict[str, int | bool] = {}
        self._context: dict[str, int | bool] = {}
        self._events: list[dict[str, str]] = []

    def parameters(self, **fields: int | bool) -> None:
        """Record safe input characteristics, never raw argument values."""
        self._params.update(fields)

    def bind(self, **fields: int | bool) -> None:
        """Update the current observations about execution."""
        self._context.update(fields)

    def count(self, **fields: int) -> None:
        """Accumulate work across all project groups in a scoped request."""
        for key, count in fields.items():
            self._context[key] = self._context.get(key, 0) + count

    def debug(self, message: LiteralString | Callable[[], LiteralString]) -> None:
        """Compute optional detail only when DEBUG is enabled."""
        if self._threshold == Level.DEBUG:
            self._event(Level.DEBUG, message() if callable(message) else message)

    def info(self, message: LiteralString) -> None:
        self._event(Level.INFO, message)

    def warning(self, message: LiteralString) -> None:
        self._event(Level.WARNING, message)

    def error(self, message: LiteralString) -> None:
        self._event(Level.ERROR, message)

    def _event(self, level: Level, message: LiteralString) -> None:
        self._severity = max(self._severity, level)
        if self._threshold is not None and level >= self._threshold:
            self._events.append({"level": level.name, "message": message})

    def confirmation_wait(self, seconds: float) -> None:
        """Accumulate all user dialogs, including a requested correction."""
        self._wait += seconds

    def result(self, status: LiteralString) -> None:
        """Set a machine-readable business outcome independently of severity."""
        self._result = status

    def finish(self) -> None:
        """Send the final observation if its severity passes the output policy."""
        if self._threshold is None or self._severity < self._threshold:
            return
        elapsed = perf_counter() - self._start
        client = self.client
        if client is not None and client not in (
            "codex",
            "claude-code",
            "codex-mcp-client",
        ):
            client = "other"
        entry = {
            "request_id": self.request_id,
            "source": self.source,
            "client": client,
            "operation": self.operation,
            "started_at": self._started_at.isoformat(),
            "finished_at": datetime.now(UTC).isoformat(),
            "duration_ms": round(elapsed * 1000, 3),
            "confirmation_ms": round(self._wait * 1000, 3),
            "processing_ms": round((elapsed - self._wait) * 1000, 3),
            "params": self._params,
            "context": self._context,
            "events": self._events,
            "result": self._result,
            "level": self._severity.name,
        }
        try:
            emit(entry)
        except OSError as error:
            raise OSError(
                f"{self.operation} finished with result {self._result}. "
                "Writing request diagnostics to stderr failed."
            ) from error
