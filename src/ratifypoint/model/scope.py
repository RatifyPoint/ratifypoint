"""Where a record applies: paths from the project root or .gitignore patterns."""

from pathspec import GitIgnoreSpec

PROJECT = "project"
# How the whole project is written and shown; it is stored as PROJECT.
WHOLE_PROJECT = "./"
PATH_FIELDS = ("scopes", "exclusions")


def applies(scopes: list[str], exclusions: list[str], path: str) -> bool:
    """True if the path or one of its folders is in a scope and in no exclusion."""
    return _matches(scopes, path) and not _matches(exclusions, path)


def _matches(entries: list[str], path: str) -> bool:
    if PROJECT in entries:
        return True
    # A plain path is from the project root; without the leading "/" .gitignore
    # would match "app/" at any depth. Patterns keep .gitignore rules.
    lines = [entry if is_pattern(entry) else "/" + entry for entry in entries]
    return GitIgnoreSpec.from_lines(lines).match_file(path)


def is_pattern(entry: str) -> bool:
    """A .gitignore pattern rather than a plain path."""
    return any(char in entry for char in "*?[")


def shown_scope(scope: str) -> str:
    if scope == PROJECT:
        return WHOLE_PROJECT
    return scope


def scopes_text(scopes: list[str], exclusions: list[str] | None) -> str:
    """Where a record applies, as the user and the agent read it."""
    text = ", ".join(shown_scope(scope) for scope in scopes)
    if exclusions:
        text += f"; not in {', '.join(exclusions)}"
    return text


def with_stored_paths(fields: dict[str, object]) -> dict[str, object]:
    """Fields from the agent with the scope "./" stored as PROJECT; a value that
    is not a list stays for the form check to name."""
    scopes = fields.get("scopes")
    if not isinstance(scopes, list):
        return dict(fields)
    stored = [PROJECT if scope == WHOLE_PROJECT else scope for scope in scopes]
    return {**fields, "scopes": stored}
