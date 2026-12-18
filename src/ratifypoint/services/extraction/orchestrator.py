"""The only wiring between independent extraction contracts and a running job."""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import partial
from typing import Literal, get_args

from ...knowledge import secrets_in
from .contracts import (
    Assessment,
    Bodies,
    Changes,
    Contract,
    Corrections,
    Operation,
    Proposal,
    Reconciliation,
    Scope,
    Stage,
    Utterance,
)
from .fragments import FilePlan, fingerprint
from .journal import Run
from .pipelines import (
    actors,
    classify,
    conditions,
    entities,
    identity,
    kind,
    operation,
    polarity,
    propose,
    reconcile,
    relate,
    scope,
    status,
    time,
)
from .pipelines.discover import pipeline as discover
from .question import Answer, Input, Question
from .tasks import Work


@dataclass(frozen=True)
class Assignment:
    """Bind a pending input to the validator and destination for its exact row."""

    key: str
    prompt: Contract
    accept: Callable[[object], Contract]


@dataclass(frozen=True)
class Step:
    instruction: str
    schema: dict[str, object]
    version: str
    pending: Callable[[Work], Iterator[Assignment]]


def bind(
    question: Question[Input, Answer],
    inputs: Callable[[Work], Iterator[tuple[str, Input]]],
    commit: Callable[[Work, str, Input, Answer], None],
) -> Step:
    """Keep reply types paired with typed inputs up to the protocol boundary."""

    def accept(work: Work, key: str, task: Input, raw: object) -> Answer:
        answer = question.response.model_validate(raw)
        if secrets_in(answer.model_dump()):
            raise ValueError("Remove secret values from the answer")
        commit(work, key, task, answer)
        return answer

    def pending(work: Work) -> Iterator[Assignment]:
        for key, task in inputs(work):
            yield Assignment(key, task, partial(accept, work, key, task))

    schema = question.response.model_json_schema()
    version = fingerprint(
        [question.prompt.model_json_schema(), question.instruction, schema]
    )
    return Step(question.instruction, schema, version, pending)


def collect(
    question: Question[Input, Answer],
    inputs: Callable[[Work], Iterator[tuple[str, Input]]],
    output: Callable[[Run], dict[str, Answer]],
) -> Step:
    """A typed reply is the complete result for a one-question interpretation."""

    def store(work: Work, key: str, task: Input, answer: Answer) -> None:
        output(work.run)[key] = answer

    return bind(question, inputs, store)


def facet(
    question: Question[Utterance, Answer], output: Callable[[Run], dict[str, Answer]]
) -> Step:
    return collect(question, lambda w: w.utterances(output(w.run)), output)


def passages(work: Work) -> Iterator[Assignment]:
    run = work.run
    for file, material in work.documents.items():
        if file not in run.plans:
            run.plans[file] = FilePlan(
                chunks=len(range(0, len(material.text), discover.CHUNK_CHARS)),
                warnings=list(material.document.warnings),
            )
        prefix = fingerprint([file, run.revisions[file]])[:16]
        for index in range(run.plans[file].chunks):
            key = f"f{prefix}-{index + 1}"
            if key in run.discover:
                continue
            start = index * discover.CHUNK_CHARS
            passage = discover.read(material, start, run.continuation)
            yield Assignment(
                key, passage, partial(accept_discovery, work, key, passage)
            )


def accept_discovery(
    work: Work, key: str, passage: discover.Passage, raw: object
) -> discover.Findings:
    run = work.run
    checked = discover.validate(
        raw,
        work.documents[passage.file],
        passage.start,
        run.continuation,
        run.corrections,
    )
    if isinstance(checked, Corrections):
        run.corrections = checked
        raise ValueError(" ".join(checked.errors))
    findings, run.discover[key] = checked
    run.corrections = None
    run.continuation = 0
    return findings


def classified(work: Work) -> Iterator[tuple[str, status.StatusInput]]:
    for key, utterance in work.utterances(work.run.status):
        yield (
            key,
            status.StatusInput(
                **utterance.model_dump(), classification=work.run.classify[key]
            ),
        )


def mention_pairs(work: Work) -> Iterator[tuple[str, identity.Mentions]]:
    for key, pair in work.identities.items():
        if key in work.run.identity:
            continue
        left, right = work.names[pair.left], work.names[pair.right]
        yield (
            key,
            identity.Mentions(
                left=identity.ContextualMention(
                    **left, text=work.claims[left["claim"]].text
                ),
                right=identity.ContextualMention(
                    **right, text=work.claims[right["claim"]].text
                ),
            ),
        )


def relations(work: Work) -> Iterator[tuple[str, relate.PairInput]]:
    for key, pair in work.relations.items():
        if key not in work.run.relate:
            yield (
                key,
                relate.PairInput(
                    left=relate.Endpoint(
                        id=pair.left,
                        claim=work.claims[pair.left].text,
                        meaning=work.run.meaning(pair.left),
                    ),
                    right=relate.Endpoint(
                        id=pair.right,
                        claim=work.claims[pair.right].text,
                        meaning=work.run.meaning(pair.right),
                    ),
                ),
            )


def comparisons(work: Work) -> Iterator[tuple[str, reconcile.Comparison]]:
    for key, claim in work.claims.items():
        if key in work.run.reconcile:
            continue
        candidates = work.candidates(key)
        if candidates:
            yield key, reconcile.Comparison(current=claim.text, records=candidates)
        else:
            work.run.reconcile[key] = Reconciliation(
                relation="new", reason="No matching candidates"
            )


def compare_record(
    work: Work, key: str, task: reconcile.Comparison, answer: Reconciliation
) -> None:
    reconcile.check_target(task, answer)
    work.run.reconcile[key] = answer


def applicability(work: Work) -> Iterator[tuple[str, scope.Applicability]]:
    for key, claim in work.claims.items():
        if key not in work.run.scope:
            yield (
                key,
                scope.Applicability(
                    claim=claim.text,
                    conditions=work.run.conditions[key],
                    links=work.links[key],
                ),
            )


def apply_scope(work: Work, key: str, task: scope.Applicability, answer: Scope) -> None:
    scope.check_basis(answer, work.claims.keys())
    work.run.scope[key] = answer


def assessments(work: Work) -> Iterator[tuple[str, Assessment]]:
    for key in work.claims:
        if key not in work.run.kind:
            yield key, work.assessment(key)


def dispositions(work: Work) -> Iterator[tuple[str, operation.Disposition]]:
    for key in work.claims:
        if key not in work.run.operation:
            yield (
                key,
                operation.Disposition(
                    current=work.assessment(key),
                    comparison=work.run.reconcile[key],
                    scope=work.run.scope[key],
                    kinds=work.run.kind[key].kinds,
                ),
            )


def decide(
    work: Work, key: str, task: operation.Disposition, answer: Operation
) -> None:
    operation.check_intent(task, answer)
    if not answer.needs_record:
        change = Proposal.model_validate(answer.model_dump())
        work.check(change)
        work.run.propose[key] = Changes(proposals=[change])
    work.run.operation[key] = answer


def plans(work: Work) -> Iterator[tuple[str, propose.RecordPlan]]:
    for key in work.claims:
        if key not in work.run.propose:
            yield (
                key,
                propose.RecordPlan(
                    current=work.assessment(key),
                    operation=work.run.operation[key],
                    scope=work.run.scope[key],
                    kinds=work.run.kind[key].kinds,
                ),
            )


def assemble(work: Work, key: str, task: propose.RecordPlan, answer: Bodies) -> None:
    changes = propose.assemble(key, task, answer, work.claims.keys())
    for change in changes.proposals:
        work.check(change)
    work.run.propose[key] = changes


DISCOVERY_SCHEMA = discover.Findings.model_json_schema()
STEPS: dict[Stage, Step] = {
    "discover": Step(
        discover.INSTRUCTION,
        DISCOVERY_SCHEMA,
        fingerprint(
            [
                discover.Passage.model_json_schema(),
                discover.INSTRUCTION,
                DISCOVERY_SCHEMA,
                discover.CHUNK_CHARS,
            ]
        ),
        passages,
    ),
    "classify": facet(classify.QUESTION, lambda r: r.classify),
    "status": collect(status.QUESTION, classified, lambda r: r.status),
    "polarity": facet(polarity.QUESTION, lambda r: r.polarity),
    "entities": facet(entities.QUESTION, lambda r: r.entities),
    "actors": facet(actors.QUESTION, lambda r: r.actors),
    "time": facet(time.QUESTION, lambda r: r.time),
    "conditions": facet(conditions.QUESTION, lambda r: r.conditions),
    "identity": collect(identity.QUESTION, mention_pairs, lambda r: r.identity),
    "relate": collect(relate.QUESTION, relations, lambda r: r.relate),
    "reconcile": bind(reconcile.QUESTION, comparisons, compare_record),
    "scope": bind(scope.QUESTION, applicability, apply_scope),
    "kind": collect(kind.QUESTION, assessments, lambda r: r.kind),
    "operation": bind(operation.QUESTION, dispositions, decide),
    "propose": bind(propose.QUESTION, plans, assemble),
}
ORDER = tuple(STEPS)
if set(ORDER) != set(get_args(Stage)):
    raise RuntimeError("Extraction schedule must cover every pipeline")
NEXT: dict[Stage, Stage | Literal["review"]] = {
    name: ORDER[i + 1] if i + 1 < len(ORDER) else "review"
    for i, name in enumerate(ORDER)
}
VERSIONS = {stage: step.version for stage, step in STEPS.items()}
POLICY = fingerprint(list(VERSIONS.items()))
