"""Direct decisions and locked revalidation for record changes."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from time import perf_counter

from ..logging import LogCollector
from ..model.form import Record
from ..presentation import errors_text
from ..request import CommandError, ConfirmationError
from ..request.context import Answer, RequestContext, Window
from ..storage import Store, read_records
from ..storage.files import recover_records
from ..storage.project import directory_lock


def confirm(
    ctx: RequestContext[object],
    log: LogCollector,
    window: Window,
    store: Store | None = None,
) -> Answer:
    """Accept only an offered choice for this exact proposal and destination."""
    checkout = store.checkout() if store else None
    if store:
        window = replace(
            window, text=f"Store: {store.name} ({store.directory})\n{window.text}"
        )
    log.info("Direct confirmation requested")
    started = perf_counter()
    try:
        answer = ctx.ask(window) if ctx.ask else None
    finally:
        log.confirmation_wait(perf_counter() - started)

    if answer is None:
        status, reason = "unavailable", "the client cannot show confirmation forms"
    elif answer.option == "decline":
        status, reason = (
            "declined",
            "the client declined the request and may not have shown a window",
        )
    elif answer.option == "close":
        status, reason = "cancelled", "the client cancelled the confirmation request"
    elif answer.option == "invalid":
        status, reason = (
            "invalid_confirmation",
            f"invalid confirmation response: {answer.text}",
        )
    elif answer.option not in (window.options or ("other",)):
        status, reason = "invalid_confirmation", "invalid confirmation response"
    else:
        log.info("Direct answer received")
        return replace(answer, checkout=checkout)
    raise ConfirmationError(
        f"Not applied: {window.text.splitlines()[0].rstrip('.')}. {reason}. "
        "Direct user confirmation is required. Do not retry unless the user asks.\n",
        status,
    )


@contextmanager
def writing(
    ctx: RequestContext[object], log: LogCollector, answer: Answer, store: Store
) -> Iterator[list[Record]]:
    """Recheck the destination under lock after explicit approval."""
    if answer.option != "approve":
        raise CommandError(f"Write to {store.name} requires explicit approval.")
    with ctx.user.locked(), directory_lock(store.directory):
        current = ctx.open_workspace()
        if (
            current.stores.get(store.name) != store
            or current.project != ctx.project
            or current.author != ctx.workspace.author
            or answer.checkout != store.checkout()
        ):
            raise CommandError(
                f"Not applied: destination {store.name}, project or checkout "
                "changed during confirmation."
            )
        recover_records(store)
        records, damaged = read_records(store)
        if damaged:
            raise CommandError(errors_text(damaged))
        log.info("Confirmed destination rechecked under lock")
        yield records
