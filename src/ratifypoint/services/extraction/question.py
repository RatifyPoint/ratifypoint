"""A single structured model exchange within a pipeline."""

from dataclasses import dataclass
from typing import Generic, TypeVar

from .contracts import Contract

Input = TypeVar("Input", bound=Contract)
Answer = TypeVar("Answer", bound=Contract)


@dataclass(frozen=True)
class Question(Generic[Input, Answer]):
    """The input, reply and instruction form one contract independent of scheduling."""

    prompt: type[Input]
    response: type[Answer]
    instruction: str
