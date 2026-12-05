"""Record model: kinds, fields, form check, ids and scopes."""

from .form import FORM, form_errors, normalized
from .ids import new_id
from .scope import applies

__all__ = ["FORM", "applies", "form_errors", "new_id", "normalized"]
