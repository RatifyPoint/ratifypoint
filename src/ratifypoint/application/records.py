"""Read knowledge across the active stores with lifecycle and trust warnings."""

from ..delivery import record_marks
from ..knowledge import Lifecycle, broken_links
from ..logging import LogCollector
from ..model.form import Record
from ..model.json import at_pointer
from ..model.time import now
from ..presentation import errors_text, form_text, record_text, search_text
from ..presentation.archive import reading_text
from ..request import CommandError
from ..request.context import RequestContext
from ..request.parameters import (
    GetRecordFormParams,
    GetRecordParams,
    SearchRecordsParams,
)
from ..services import search
from ..storage.files import RecoveryError, snapshot
from ..storage.project import DEFAULT
from ..storage.workspace import Workspace
from .archive import record_source, visible_sources
from .identities import RecordIds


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
    archive_ids = [key for key in params.ids if search.is_archive(key)]
    if archive_ids and (params.history or params.fields is not None or params.as_of):
        raise CommandError("fields, history and as_of apply to confirmed records only.")
    sources = visible_sources(ctx.user, ctx.workspace) if archive_ids else []
    records, problems = (
        read_workspace(ctx.workspace, log)
        if len(archive_ids) < len(params.ids)
        else ([], list(ctx.workspace.problems))
    )
    by_id = {record["id"]: record for record in records}
    aliases = RecordIds(by_id)
    ids = [aliases.resolve(key) for key in params.ids]
    errors = [
        f'ids[{number}]: record "{identity}" does not exist. '
        "Fix: use an id from get_context or search_records."
        for number, identity in enumerate(ids, start=1)
        if identity not in by_id and identity not in archive_ids
    ]
    if errors:
        raise CommandError(errors_text(errors))
    try:
        lifecycle = Lifecycle(
            records,
            params.as_of or now(),
            known_at=(params.known_at or now()) if params.as_of else None,
        )
    except ValueError as error:
        raise CommandError(f"Cannot resolve record history: {error}") from error
    if params.as_of:
        selected_ids: dict[str, None] = {}
        for key in ids:
            versions = lifecycle.applicable(key)
            if not versions:
                raise CommandError(
                    f"{key}: no known applicable version at {params.as_of}."
                )
            for version in versions:
                selected_ids[version["id"]] = None
        by_id = lifecycle.by_id
        ids = list(selected_ids)
    log.bind(records_found=len(params.ids))
    if params.fields is None:
        texts = [
            record_text(
                by_id[key],
                lifecycle,
                params.details,
                params.history,
                ctx.project.local_key,
            )
            for key in ids
            if key in by_id
        ]
        if archive_ids:
            try:
                readings = search.read_many(sources, archive_ids)
            except (OSError, ValueError) as exc:
                raise CommandError(f"Cannot read archive reference: {exc}") from exc
            texts.append(reading_text(readings))
        return "\n".join(texts) + _told(problems)
    selected = []
    for identity in ids:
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
    records, problems = (
        read_workspace(ctx.workspace, log)
        if params.includes_records
        else ([], list(ctx.workspace.problems))
    )
    lifecycle = Lifecycle(records, now())
    query = search.Query(params.query.strip())
    matches = search.RecordMatches([], set(), 0)
    found = search.Results([], [])
    if params.includes_records:
        matches = search.topic_matches(
            lifecycle,
            query,
            list(params.kinds),
            list(params.states),
            (record_source(ctx.user, store) for store in ctx.workspace.stores.values()),
            problems,
        )
    if params.includes_archive:
        sources = visible_sources(ctx.user, ctx.workspace)
        found = search.search(sources, query, params.archive_offset)
    return search_text(
        lifecycle, matches, found, query.text, ctx.project.local_key, problems
    )


def get_record_form(ctx: RequestContext[GetRecordFormParams], log: LogCollector) -> str:
    """Render forms in the language of the selected destination."""
    log.parameters(kinds=len(ctx.params.kinds))
    store = ctx.store(ctx.params.store or DEFAULT)
    return form_text(list(ctx.params.kinds), store.language)


def _told(problems: list[str]) -> str:
    return "".join(f"Tell the user: {problem}\n" for problem in problems)
