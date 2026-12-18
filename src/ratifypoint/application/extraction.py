"""Connect extraction to visible inputs and the existing one-change approval path."""

from datetime import date

from pydantic import ValidationError

from ..delivery.context import applies_to_paths, whole_project
from ..knowledge import Lifecycle, duplicate_of, edited, secrets_in
from ..logging import LogCollector
from ..model import FORM, form_errors
from ..model.form import Record
from ..model.json import JSONValue, json_value
from ..model.profile import profile_properties
from ..model.scope import with_stored_paths
from ..presentation.window import extraction_details
from ..request import CommandError
from ..request.context import RequestContext
from ..request.parameters import EditRecordParams, ExtractionParams, SaveRecordParams
from ..services import extraction as ex
from ..services import search
from ..storage import Store
from ..storage.files import snapshot
from ..storage.project import DEFAULT
from .archive import sources
from .checks import record_problems
from .confirmation import Publication
from .edit import edit_record
from .save import save_record

Context = RequestContext[ExtractionParams]


def extract_archive(ctx: Context, log: LogCollector) -> dict[str, object]:
    """Advance one explicit exchange. Only apply can enter the MCP approval flow."""
    try:
        command = ex.REQUEST.validate_python(ctx.params.request, strict=True)
        store = ctx.store(ctx.params.store or DEFAULT)
        location = ex.fingerprint(
            [str(store.directory), store.name, str(ctx.project.root), ctx.project.key]
        )
        with ex.journal(ctx.user.data / ".extractions" / location) as journal:
            return _execute(ctx, log, store, journal, command)
    except ValidationError as exc:
        raise CommandError("Invalid extraction: " + " ".join(ex.errors(exc))) from exc
    except ValueError as exc:
        raise CommandError(f"Extraction failed: {exc}") from exc


def _source(ctx: Context, store: Store, alias: str) -> search.Source:
    for source in sources(ctx.user, ctx.user.load(), store):
        if source.alias == alias:
            return source
    raise ValueError(f"Unknown or disconnected source {store.name}/{alias}")


def _binding(store: Store, source: search.Source) -> str:
    return ex.fingerprint([ex.POLICY, store.checkout(), source.alias, str(source.root)])


def _memory(store: Store) -> Lifecycle:
    records, problems = snapshot(store)
    if problems:
        raise ValueError("Cannot compare damaged records: " + " ".join(problems))
    return Lifecycle(records, date.today().isoformat())


def _execute(
    ctx: Context,
    log: LogCollector,
    store: Store,
    journal: ex.Journal,
    command: ex.Command,
) -> dict[str, object]:
    if not isinstance(command, ex.Start):
        if command.action == "clear":
            journal.clear(command.run)
            return {"cleared": command.run}
        run = journal.load(command.run)
        selection = run.selection
        if command.action == "status" and run.phase == "cancelled":
            return ex.summary(run)
        if command.action == "cancel":
            run.phase = "cancelled"
            journal.save(run)
            return ex.summary(run)
        if run.phase == "cancelled":
            raise ValueError(f"Run {run.id} cancelled. Clear or start again.")
    else:
        selection = ex.Selection.model_validate(command.model_dump(exclude={"action"}))
        if secrets_in(selection.model_dump()):
            raise ValueError("Remove secret values from extraction parameters")
    source = _source(ctx, store, selection.source)
    binding = _binding(store, source)
    documents = {m.citation.path: m for m in search.materials(source, selection.paths)}
    revisions = {name: m.citation.revision for name, m in documents.items()}
    memory = _memory(store)
    stamp = ex.fingerprint(memory.by_id)
    if isinstance(command, ex.Start):
        run = ex.Run(
            binding=binding, selection=selection, revisions=revisions, memory=stamp
        )
    elif run.binding != binding or run.revisions != revisions or run.memory != stamp:
        raise ValueError(
            "Policy, source, checkout or memory changed. Restart with start."
        )
    view: dict[str, object] = {
        "store": store.name,
        "source": source.alias,
        "language": store.language,
    }
    log.parameters(files=len(documents))
    if command.action == "status":
        return view | ex.summary(run)
    if isinstance(command, ex.SelectDraft):
        draft = ex.drafts(run).get(command.proposal)
        if run.phase != "review" or draft is None:
            raise ValueError("Select a current proposal from review")
        if command.action == "apply":
            return _publish(ctx, log, store, journal, run, draft, documents, memory)
        draft.revise(run)
    batch, invalid = ex.exchange(
        command,
        run,
        journal,
        documents,
        memory,
        lambda p: _validate(ctx, store, memory, p),
    )
    view.update(ex.summary(run))
    if invalid:
        view["errors"] = invalid
    if batch:
        return view | batch.describe(run)
    offset = command.offset if isinstance(command, ex.Inspect) else 0
    changes = list(ex.drafts(run).values())
    page = changes[offset : offset + selection.batch_size]
    view["proposals"] = [
        _preview(ctx, store, run, draft, memory)
        | {
            "evidence": draft.evidence(run, documents).model_dump(
                mode="json", exclude_none=True
            )
        }
        for draft in page
    ]
    if offset + len(page) < len(changes):
        view["next_offset"] = offset + len(page)
    return view


def _fields(change: ex.Proposal) -> dict[str, JSONValue]:
    record = {
        name: json_value(field, name) for name, field in (change.record or {}).items()
    }
    if change.action == "answer":
        record["question_id"] = change.target
    return record


def _qualified(ctx: Context, store: Store, change: ex.Proposal) -> dict[str, object]:
    return with_stored_paths(
        dict(_fields(change)), ctx.project.key, store.scope_family(ctx.project.name)
    )


def _validate(
    ctx: Context, store: Store, memory: Lifecycle, change: ex.Proposal
) -> None:
    if change.target:
        record = memory.by_id.get(change.target)
        if (
            not record
            or record["state"] != "active"
            or memory.states[change.target] != "active"
            or edited(record)
        ):
            raise ValueError(f"Target {change.target} is not a trusted active record")
        if change.action == "answer" and record["kind"] != "question":
            raise ValueError("answer needs an active question target")
        if change.action == "update" and change.record:
            if record["kind"] != change.record.get("kind"):
                raise ValueError("Keep the target kind for an extraction update")
            missing = [
                f.name
                for f in FORM[record["kind"]]
                if record.get(f.name)
                and f.name != "question_id"
                and not change.record.get(f.name)
            ]
            if missing:
                raise ValueError(f"Update must preserve existing fields: {missing}")
            if record["kind"] == "profile":
                original = profile_properties(record["properties"])
                updated = profile_properties(change.record.get("properties"))
                if dropped := original.keys() - updated.keys():
                    raise ValueError(
                        f"Preserve existing profile properties: {sorted(dropped)}"
                    )
    if change.record is not None:
        proposed = _qualified(ctx, store, change)
        problems = form_errors(proposed) or record_problems(
            ctx.project, proposed, memory.by_id
        )
        if problems:
            raise ValueError(" ".join(problems))


def _preview(
    ctx: Context,
    store: Store,
    run: ex.Run,
    draft: ex.Draft,
    memory: Lifecycle,
) -> dict[str, object]:
    change = draft.change
    view: dict[str, object] = {
        "id": draft.id,
        **draft.grounds(run),
        "claim": draft.claim,
        **change.model_dump(exclude_none=True),
        "outcome": run.outcomes.get(draft.id),
    }
    if change.record:
        record = _qualified(ctx, store, change)
        keys = ctx.project.scope_keys
        view["project_wide"] = whole_project(record, keys)
        view["scope_matches"] = {
            name: whole_project(record, keys) or applies_to_paths(record, [name], keys)
            for name in change.check_paths
        }
        duplicate = duplicate_of(record, memory.records, memory.today)
        if duplicate and duplicate.record["id"] != change.target:
            view["duplicate"] = duplicate.record["id"]
    return view


def _publish(
    ctx: Context,
    log: LogCollector,
    store: Store,
    journal: ex.Journal,
    run: ex.Run,
    draft: ex.Draft,
    documents: dict[str, search.Material],
    memory: Lifecycle,
) -> dict[str, object]:
    if ctx.ask is None:
        raise ValueError("Use extract_archive apply through MCP with direct approval")
    if draft.id in run.outcomes:
        raise ValueError("Proposal already handled. Review the current run.")
    change = draft.change
    _validate(ctx, store, memory, change)
    preview = _preview(ctx, store, run, draft, memory)
    if "duplicate" in preview:
        raise ValueError(f"Duplicate of {preview['duplicate']}. Revise this proposal.")

    def verify(records: list[Record]) -> None:
        if ex.fingerprint({r["id"]: r for r in records}) != run.memory:
            raise ValueError("Knowledge changed during approval")
        source = _source(ctx, store, run.selection.source)
        if _binding(store, source) != run.binding:
            raise ValueError("Archive binding changed during approval")
        search.verify_selection(source, run.selection.paths, run.revisions)
        journal.reserve(run)

    def published(records: list[Record]) -> None:
        run.memory = ex.fingerprint({r["id"]: r for r in records})
        run.outcomes[draft.id] = "applied"
        journal.save(run)

    evidence = draft.evidence(run, documents)
    publication = Publication(
        evidence.model_dump(mode="json", exclude_none=True),
        extraction_details(preview, evidence),
        verify,
        published,
    )
    fields = _fields(change)
    if change.action in ("create", "answer"):
        save = SaveRecordParams(fields, store=store.name)
        message = save_record(ctx.with_params(save), log, publication=publication)
    elif change.action in ("update", "retire"):
        edit: dict[str, JSONValue] = {"id": change.target, "action": "delete"}
        if change.action == "update":
            edit.update(fields)
            edit["action"] = "replace"
        message = edit_record(
            ctx.with_params(EditRecordParams(edit, store=store.name)),
            log,
            publication=publication,
        )
    else:
        raise ValueError(f"{change.action} is informational and cannot be applied")
    if publication.outcome != "applied":
        run.outcomes[draft.id] = publication.outcome
        journal.save(run)
    return ex.summary(run) | {"message": message, "outcome": publication.outcome}
