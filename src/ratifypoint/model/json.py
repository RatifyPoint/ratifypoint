"""JSON values and field selection without losing scalar types."""

import math
import re
from typing import TypeAlias

JSONValue: TypeAlias = (
    str | int | float | bool | None | list["JSONValue"] | dict[str, "JSONValue"]
)


def json_value(value: object, path: str) -> JSONValue:
    """Validate an external value as JSON; errors identify the offending path."""
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float) and math.isfinite(value):
        return value
    if isinstance(value, list):
        return [
            json_value(child, f"{path}/{index}") for index, child in enumerate(value)
        ]
    if isinstance(value, dict):
        validated: dict[str, JSONValue] = {}
        for key, child in value.items():
            if not isinstance(key, str):
                raise ValueError(f"{path}: JSON object keys must be strings.")
            validated[key] = json_value(child, f"{path}/{key}")
        return validated
    raise ValueError(f"{path}: expected a JSON value with finite numbers.")


def at_pointer(document: object, pointer: str) -> JSONValue:
    """Read one RFC 6901 JSON Pointer, including array indexes and escaped keys."""
    if pointer == "":
        return json_value(document, pointer)
    if not pointer.startswith("/") or re.search(r"~(?![01])", pointer):
        raise ValueError(f"{pointer!r}: invalid JSON Pointer; use /field/subfield.")
    current = document
    for part in pointer[1:].split("/"):
        key = part.replace("~1", "/").replace("~0", "~")
        if isinstance(current, dict) and key in current:
            current = current[key]
        elif (
            isinstance(current, list)
            and re.fullmatch(r"0|[1-9][0-9]*", key)
            and int(key) < len(current)
        ):
            current = current[int(key)]
        else:
            raise ValueError(f"{pointer!r}: field does not exist.")
    return json_value(current, pointer)
