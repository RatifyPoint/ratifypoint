"""Launch the stdio server or handle one local invocation."""

import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    """Start the MCP transport without opening a process-wide request."""
    arguments = sys.argv[1:] if argv is None else argv
    if arguments == ["mcp", "serve"]:
        import anyio

        from .api.mcp import serve

        anyio.run(serve, Path.cwd(), Path.home())
        return 0

    from .api.cli import run

    return run(arguments)
