"""Contracts shared by application operations and their callers."""


class CommandError(Exception):
    """Expected rejection. The message can be presented to the caller."""


class ConfirmationError(CommandError):
    """A required decision was declined, cancelled, invalid or unavailable."""

    def __init__(self, message: str, status: str) -> None:
        super().__init__(message)
        self.status = status
