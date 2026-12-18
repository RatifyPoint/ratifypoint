"""Select the shape of prospective project knowledge before choosing a write."""

from ....model import FORM
from ..contracts import Assessment, KindChoice
from ..question import Question

QUESTION = Question(
    Assessment,
    KindChoice,
    f"Classify the useful knowledge into kinds from {list(FORM)}. Prefer one kind. "
    "An explicit rejection or deferral can itself be a decision. A suggestion is "
    "not an adopted directive. An unadopted example may have kinds:[]. "
    "Preserve independently useful questions, facts and risks.",
)
