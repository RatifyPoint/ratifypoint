"""Typed answers for the successive questions posed to the user's agent."""

from datetime import date
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StringConstraints,
    model_validator,
)

from ...knowledge import secrets_in
from ...model import FORM

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Stage = Literal[
    "discover",
    "classify",
    "status",
    "polarity",
    "entities",
    "actors",
    "time",
    "conditions",
    "identity",
    "relate",
    "reconcile",
    "scope",
    "kind",
    "operation",
    "propose",
]
Action = Literal[
    "create", "update", "retire", "answer", "unchanged", "clarify", "archive_only"
]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Selection(Contract):
    paths: list[Text] = Field(min_length=1)
    source: Text = "archive"
    goal: str = ""
    quotes: bool = False
    batch_size: int = Field(default=32, ge=1, le=32)


class Quote(Contract):
    """A literal selection. Repeated strings require a one-based occurrence."""

    block: str = Field(pattern=r"^b[1-9][0-9]*$")
    quote: str = Field(min_length=1)
    occurrence: int | None = Field(default=None, ge=1)


class Corrections(Contract):
    """Valid selections survive while the agent repairs only the invalid entries."""

    accepted: list[Quote]
    uncertain: str = ""
    errors: list[str] = Field(min_length=1)


class Claim(Contract):
    """Verbatim connector text and its absolute start in the pinned revision."""

    start: int = Field(ge=0)
    text: str = Field(min_length=1)
    section: str
    location: str

    @property
    def end(self) -> int:
        return self.start + len(self.text)


class LocatedFindings(Contract):
    file: str
    claims: list[Claim]
    uncertain: str = ""


class Utterance(Contract):
    claim: str
    start: int
    end: int
    section: str
    context_before: str
    context_after: str


class Link(Contract):
    source: str
    target: str
    relation: str
    reason: str
    other: str


class Assessment(Contract):
    claim: str
    meaning: dict[str, object]
    links: list[Link]
    incompatible_identities: bool
    withdrawn: bool
    contradiction: bool


class Mention(Contract):
    name: Text
    kind: Text


class Classification(Contract):
    act: Literal[
        "report",
        "proposal",
        "decision",
        "requirement",
        "question",
        "correction",
        "withdrawal",
        "rejection",
        "deferral",
        "recommendation",
        "risk",
        "instruction",
        "unknown",
    ]


class Status(Contract):
    status: Literal[
        "asserted",
        "proposed",
        "accepted",
        "rejected",
        "cancelled",
        "open",
        "conditional",
        "unclear",
    ]


class Polarity(Contract):
    polarity: Literal["positive", "negative", "unclear"]
    negated: Text | None = None

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if (self.polarity == "negative") != bool(self.negated):
            raise ValueError("Only negative polarity needs a negated action")
        return self


class Entities(Contract):
    entities: list[Mention]
    subject: Text | None = None
    object: Text | None = None


class Actors(Contract):
    speaker: Text | None = None
    proposed_by: Text | None = None
    responsible: Text | None = None
    decided_by: Text | None = None


class Timing(Contract):
    observed_at: Text | None = None
    scheduled_for: Text | None = None
    valid_from: Text | None = None
    valid_until: Text | None = None
    trigger: Text | None = None

    @model_validator(mode="after")
    def calendar(self) -> Self:
        for field, day in (
            ("observed_at", self.observed_at),
            ("scheduled_for", self.scheduled_for),
            ("valid_from", self.valid_from),
            ("valid_until", self.valid_until),
        ):
            if day is None:
                continue
            try:
                parsed = date.fromisoformat(day)
            except ValueError as exc:
                raise ValueError(
                    f"Invalid {field} date {day!r}. Use YYYY-MM-DD "
                    "or put relative time in trigger"
                ) from exc
            if day != parsed.isoformat():
                raise ValueError(f"Use YYYY-MM-DD for {field}, received {day!r}")
        if self.valid_from and self.valid_until and self.valid_from > self.valid_until:
            raise ValueError("valid_until precedes valid_from")
        return self


class Conditions(Contract):
    environment: Text | None = None
    conditions: list[Text] = Field(default_factory=list)
    exceptions: list[Text] = Field(default_factory=list)
    obligation: Literal["required", "forbidden", "recommended", "optional"] | None = (
        None
    )


class Identity(Contract):
    match: Literal["same", "different", "related", "unknown"]
    reason: Text


class Relation(Contract):
    relation: Literal[
        "duplicate",
        "supports",
        "contradicts",
        "clarifies",
        "corrects",
        "supersedes",
        "cancels",
        "answers",
        "reason_for",
        "exception_to",
        "depends_on",
        "unrelated",
        "unknown",
    ]
    direction: Literal["forward", "reverse"] = "forward"
    reason: Text


class Operation(Contract):
    action: Action
    reason: Text
    target: Text | None = None

    @model_validator(mode="after")
    def target_required(self) -> Self:
        if (self.action in ("update", "retire", "answer")) != (self.target is not None):
            raise ValueError("Only update, retire and answer require target")
        return self

    @property
    def needs_record(self) -> bool:
        return self.action in ("create", "answer", "update")


class Proposal(Operation):
    """A single disposition of a claim, or an independently confirmable change."""

    record: dict[str, JsonValue] | None = None
    basis: dict[Text, Annotated[list[Text], Field(min_length=1)]] = Field(
        default_factory=dict
    )
    check_paths: list[Text] = Field(default_factory=list)

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.needs_record != (self.record is not None):
            raise ValueError("Only create, answer and update require a complete record")
        if self.record is not None:
            errors = secrets_in(self.record)
            if errors:
                raise ValueError(" ".join(errors))
            if self.record.get("known_how") in ("verified", "user-stated"):
                raise ValueError("Use source-stated for an archival assertion")
            if "question_id" in self.record:
                raise ValueError("Use answer with target to answer a question")
            if set(self.basis) - self.record.keys():
                raise ValueError("basis contains a field absent from record")
            for name in (
                "statement",
                "scopes",
                "exclusions",
                "effective_from",
                "effective_until",
                "when",
                "decided_by",
                "observed_at",
                "preconditions",
                "when_to_deviate",
            ):
                if self.record.get(name) and not self.basis.get(name):
                    raise ValueError(f"Supply basis.{name} for this field")
        elif self.basis or self.check_paths:
            raise ValueError("basis and check_paths apply to records only")
        return self


class Changes(Contract):
    proposals: list[Proposal] = Field(min_length=1)

    @model_validator(mode="after")
    def dispositions(self) -> Self:
        if len(self.proposals) > 1 and any(
            p.action in ("unchanged", "clarify", "archive_only") for p in self.proposals
        ):
            raise ValueError("Use one disposition or multiple independent changes")
        return self


class Reconciliation(Contract):
    relation: Literal[
        "new", "duplicate", "extends", "contradicts", "answers", "retires", "unclear"
    ]
    target: Text | None = None
    reason: Text

    @model_validator(mode="after")
    def target_required(self) -> Self:
        if (self.relation == "new") != (
            self.target is None
        ) and self.relation != "unclear":
            raise ValueError("Specify a candidate target except for new knowledge")
        return self


class Scope(Contract):
    scopes: list[Text]
    exclusions: list[Text] = Field(default_factory=list)
    check_paths: list[Text] = Field(default_factory=list)
    basis: list[Text] = Field(min_length=1)

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.exclusions and not self.scopes:
            raise ValueError("An exclusion requires a scope")
        if set(self.scopes) & set(self.exclusions):
            raise ValueError("An exclusion cannot remove the entire selected scope")
        return self


class KindChoice(Contract):
    kinds: list[Text]

    @model_validator(mode="after")
    def supported(self) -> Self:
        if any(kind not in FORM for kind in self.kinds):
            raise ValueError(f"Choose from {list(FORM)}")
        if len(set(self.kinds)) != len(self.kinds):
            raise ValueError("List each kind only once")
        return self


class Body(Contract):
    fields: dict[Text, JsonValue]
    basis: dict[Text, Annotated[list[Text], Field(min_length=1)]]


class Bodies(Contract):
    records: list[Body] = Field(min_length=1)
