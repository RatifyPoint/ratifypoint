"""Profile properties, including the string pairs stored by RatifyPoint 1.x."""

from .json import JSONValue, json_value


def profile_properties(stored: object) -> dict[str, JSONValue]:
    """Read properties without rewriting legacy records or their fingerprints."""
    if isinstance(stored, dict):
        properties = json_value(stored, "properties")
        assert isinstance(properties, dict)
        return properties
    if not isinstance(stored, list):
        raise ValueError(
            "properties: expected a JSON object or legacy name/value pairs."
        )
    properties = {}
    for entry in stored:
        if not isinstance(entry, dict) or set(entry) != {"name", "value"}:
            raise ValueError("properties: malformed legacy name/value pair.")
        name, value = entry["name"], entry["value"]
        if not isinstance(name, str) or not isinstance(value, str):
            raise ValueError("properties: legacy names and values must be strings.")
        if name in properties:
            raise ValueError(f"properties: duplicate legacy name {name!r}.")
        properties[name] = value
    return properties
