"""Where a record applies: paths from the project root or .gitignore patterns."""

from pathspec import GitIgnoreSpec

STORE_WIDE = "./"
PATH_FIELDS = ("scopes", "exclusions")


def applies(scopes: list[str], exclusions: list[str], path: str) -> bool:
    """True if the path or one of its folders is in a scope and in no exclusion."""
    return _matches(scopes, path) and not _matches(exclusions, path)


def _matches(entries: list[str], path: str) -> bool:
    if STORE_WIDE in entries:
        return True
    # A plain path is from the project root; without the leading "/" .gitignore
    # would match "app/" at any depth. Patterns keep .gitignore rules.
    lines = ["/" + entry.removeprefix("./") for entry in entries]
    return GitIgnoreSpec.from_lines(lines).match_file(path)


def is_pattern(entry: str) -> bool:
    """A .gitignore pattern rather than a plain path."""
    return any(char in entry for char in "*?[")


def display_path(path: str, local_key: str) -> str:
    """Show paths in this checkout as valid project-relative form inputs."""
    prefix = f"./{local_key}/"
    if local_key and path.startswith(prefix):
        return path.removeprefix(prefix) or "."
    return path


def scopes_text(
    scopes: list[str], exclusions: list[str] | None, *, local_key: str = ""
) -> str:
    """Where a record applies, as the user and the agent read it."""
    text = ", ".join(display_path(path, local_key) for path in scopes)
    if exclusions:
        text += "; not in " + ", ".join(display_path(p, local_key) for p in exclusions)
    return text


def with_stored_paths(
    fields: dict[str, object], project_key: str, family: str | None
) -> dict[str, object]:
    """Qualify agent-supplied paths while preserving invalid inputs for validation."""
    stored = dict(fields)
    for field in PATH_FIELDS:
        entries = fields.get(field)
        if isinstance(entries, list):
            stored[field] = [
                _qualified(entry, project_key, family) for entry in entries
            ]
    return stored


def _qualified(entry: object, project_key: str, family: str | None) -> object:
    if not isinstance(entry, str) or not entry:
        return entry
    if entry == STORE_WIDE:
        return STORE_WIDE
    if entry.startswith("./"):
        path = entry[2:]
        if family and not path.startswith(family + "/"):
            path = family + "/" + path
        return "./" + path
    if entry.startswith(("/", "!", "\\")) or ":" in entry:
        return entry
    if entry == ".":
        return f"./{project_key}/"
    if is_pattern(entry) and "/" not in entry.rstrip("/"):
        entry = "**/" + entry
    return f"./{project_key}/{entry}"
