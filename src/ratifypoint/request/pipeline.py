"""Boundary from a single external call to a typed application operation."""

from asyncio import CancelledError
from collections.abc import Callable
from pathlib import Path
from types import TracebackType
from typing import TypeVar

from ..integrations import InstallError
from ..logging import LogCollector, Source
from ..logging.output import LogConfigurationError
from ..storage import SettingsError
from ..storage.author import Author
from . import CommandError, ConfirmationError
from .context import Ask, RequestContext
from .parameters import IntegrationParams, StoreSelection

EXPECTED_ERRORS = (
    CommandError,
    SettingsError,
    InstallError,
    OSError,
    LogConfigurationError,
)

P = TypeVar("P")
R = TypeVar("R")


class RequestPipeline:
    """Scope parsing, execution and response formatting to one diagnostic record."""

    def __init__(
        self,
        source: Source,
        client: str | None = None,
        observe: Callable[[RequestContext[object]], None] | None = None,
    ) -> None:
        self.observe = observe
        self.log = LogCollector(source, client)

    def __enter__(self) -> "RequestPipeline":
        return self

    def run(
        self,
        operation: Callable[[RequestContext[P], LogCollector], R],
        params: P,
        *,
        cwd: Path | None = None,
        home: Path | None = None,
        ask: Ask | None = None,
    ) -> R:
        """Capture the caller once and prepare the workspace for project operations."""
        log = self.log
        log.operation = operation.__name__
        if cwd is None:
            cwd = Path.cwd()
        if not cwd.is_absolute() or not cwd.is_dir():
            raise CommandError(f"Expected an absolute working directory, got {cwd!r}")
        cwd = cwd.resolve()
        ctx = RequestContext(
            request_id=log.request_id,
            source=log.source,
            operation=log.operation,
            client=log.client,
            cwd=cwd,
            home=home or Path.home(),
            author=Author.resolve(cwd),
            params=params,
            ask=ask,
        )
        log.debug("Parameters validated")
        if isinstance(params, StoreSelection):
            log.parameters(explicit_store=params.store is not None)
        if not isinstance(params, IntegrationParams):
            workspace = ctx.workspace
            if self.observe:
                self.observe(ctx)
            log.bind(
                project_named=workspace.project.name is not None,
                active_stores=len(workspace.stores),
                workspace_problems=len(workspace.problems),
            )
            if workspace.problems:
                log.warning("Workspace has unavailable stores")
            log.debug("Workspace resolved")
        return operation(ctx, log)

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        error: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        log = self.log
        if isinstance(error, ConfirmationError):
            log.warning("Direct confirmation failed")
            log.result(error.status)
        elif isinstance(error, (CommandError, SystemExit)):
            if isinstance(error, SystemExit) and error.code == 0:
                log.result("help")
            else:
                log.warning("Request rejected")
                log.result("rejected")
        elif isinstance(error, (KeyboardInterrupt, CancelledError)):
            log.warning("Request cancelled")
            log.result("cancelled")
        elif isinstance(error, (OSError, SettingsError, InstallError)):
            log.error("Operation failed")
            log.result("failed")
        elif error is not None:
            log.error("Unexpected exception")
            log.result("internal_error")
        try:
            log.finish()
        except OSError as output_error:
            if error is None:
                raise
            error.add_note(f"Request diagnostics could not be written: {output_error}")
