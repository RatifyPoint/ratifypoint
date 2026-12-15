"""Read knowledge across the active stores with lifecycle and trust warnings."""

from datetime import date

from ..delivery import record_marks
from ..knowledge import Lifecycle, broken_links
from ..logging import LogCollector
from ..model.form import Record
from ..model.json import at_pointer
from ..presentation import errors_text, form_text, record_text, search_text
from ..request import CommandError
from ..request.context import RequestContext
from ..request.parameters import (
    GetRecordFormParams,
    GetRecordParams,
    SearchRecordsParams,
)
from ..storage.files import RecoveryError, snapshot
from ..storage.project import DEFAULT
from ..storage.workspace import Workspace


def read_workspace(
    workspace: Workspace, log: LogCollector
) -> tuple[list[Record], list[str]]:
    """Read a fresh snapshot and report damaged records alongside readable ones."""
    records: list[Record] = []
    problems = list(workspace.problems)
    for store in workspace.stores.values():
        try:
            stored, damaged = snapshot(store)
            records.extend(stored)
            problems.extend(damaged)
        except (OSError, RecoveryError) as error:
            problems.append(
                f"Cannot read store {store.name} at {store.directory}: {error}"
            )
    problems.extend(broken_links(records, records))
    log.count(records_loaded=len(records), read_problems=len(problems))
    if problems:
        log.warning("Incomplete knowledge snapshot")
    return records, problems


def get_record(
    ctx: RequestContext[GetRecordParams], log: LogCollector
) -> str | dict[str, object]:
    """Return record text or preserve JSON types in requested fields."""
    params = ctx.params
    log.parameters(
        ids=len(params.ids),
        fields=len(params.fields or ()),
        details=params.details,
        history=params.history,
    )
    records, problems = read_workspace(ctx.workspace, log)
    by_id = {record["id"]: record for record in records}
    errors = [
        f'ids[{number}]: record "{identity}" does not exist. '
        "Fix: use an id from get_context or search_records."
        for number, identity in enumerate(params.ids, start=1)
        if identity not in by_id
    ]
    if errors:
        raise CommandError(errors_text(errors))
    lifecycle = Lifecycle(records, date.today().isoformat())
    log.bind(records_found=len(params.ids))
    if params.fields is None:
        texts = [
            record_text(by_id[key], lifecycle, params.details, params.history)
            for key in params.ids
        ]
        return "\n".join(texts) + _told(problems)
    selected = []
    for identity in params.ids:
        values = {}
        for pointer in params.fields:
            try:
                values[pointer] = at_pointer(by_id[identity], pointer)
            except ValueError as error:
                errors.append(f"{identity}: {error}")
        selected.append(
            {
                "id": identity,
                "fields": values,
                "warnings": record_marks(by_id[identity], lifecycle),
            }
        )
    if errors:
        raise CommandError(errors_text(errors))
    return {"records": selected, "problems": problems}


def search_records(ctx: RequestContext[SearchRecordsParams], log: LogCollector) -> str:
    """Search current knowledge using the supplied kind and state filters."""
    params = ctx.params
    log.parameters(
        has_query=bool(params.query), kinds=len(params.kinds), states=len(params.states)
    )
    records, problems = read_workspace(ctx.workspace, log)
    lifecycle = Lifecycle(records, date.today().isoformat())
    return search_text(
        lifecycle, params.query, list(params.kinds), list(params.states)
    ) + _told(problems)


def get_record_form(ctx: RequestContext[GetRecordFormParams], log: LogCollector) -> str:
    """Render forms in the language of the selected destination."""
    log.parameters(kinds=len(ctx.params.kinds))
    store = ctx.store(ctx.params.store or DEFAULT)
    return form_text(list(ctx.params.kinds), store.language)


def _told(problems: list[str]) -> str:
    return "".join(f"Tell the user: {problem}\n" for problem in problems)
