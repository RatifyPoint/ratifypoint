"""One context operation for tools, terminal commands and start events."""

from datetime import date

from ..delivery import Context, path_context, start_context
from ..delivery.context import ContextResponse, start_delivery
from ..delivery.receipt import DeliveryReceipt
from ..logging import LogCollector
from ..request.context import RequestContext
from ..request.parameters import GetContextParams
from ..storage import Project
from ..storage.project import DEFAULT
from ..storage.workspace import Workspace
from .records import read_workspace


def get_context(
    ctx: RequestContext[GetContextParams], log: LogCollector
) -> ContextResponse:
    """Select the starting knowledge or the knowledge applicable to each path."""
    paths = ctx.params.paths
    log.parameters(paths=len(paths))
    if not paths:
        delivery = start_delivery(_knowledge(ctx.workspace, log))
        log.bind(records_delivered=sum(delivery.counts.values()))
        return delivery

    groups: dict[tuple[Project, bool], list[str]] = {}
    for raw in paths:
        path = (ctx.project.root / raw).resolve()
        parent = path if path.is_dir() else path.parent
        target = Project.discover(parent)
        if target.name is None and path.is_relative_to(ctx.project.root):
            target = ctx.project
        relative = path.relative_to(target.root).as_posix()
        if relative != "." and (raw.endswith("/") or path.is_dir()):
            relative += "/"
        personal = ctx.workspace.personal_scope.includes(path)
        groups.setdefault((target, personal), []).append(relative)

    blocks = []
    versions: dict[str, str] = {}
    complete = True
    has_files = False
    for (target, personal), relative_paths in groups.items():
        workspace = ctx.workspace
        if target != ctx.project or personal != workspace.personal_scope.includes(
            ctx.cwd
        ):
            workspace = Workspace.open(
                target.root / relative_paths[0], ctx.user, project=target
            )
        context = _knowledge(workspace, log)
        if target != ctx.project or "." in relative_paths:
            blocks.append(start_context(context))
        files = [path for path in relative_paths if path != "."]
        if files:
            has_files = True
            body, receipt = path_context(context, files)
            blocks.append(body)
            complete = (
                complete
                and receipt.complete
                and all(
                    versions.get(identity, digest) == digest
                    for identity, digest in receipt.records.items()
                )
            )
            versions.update(receipt.records)
    if has_files:
        blocks.append(DeliveryReceipt(versions, complete).text() + "\n")
    log.bind(path_groups=len(groups), scoped_versions=len(versions), complete=complete)
    return ContextResponse("\n".join(blocks), {})


def _knowledge(workspace: Workspace, log: LogCollector) -> Context:
    records, problems = read_workspace(workspace, log)
    embedded = workspace.project.embedded
    return Context(
        records,
        date.today().isoformat(),
        problems,
        workspace.project.scope_keys,
        tuple(workspace.stores),
        (DEFAULT, embedded.name) if embedded else (DEFAULT,),
    )
