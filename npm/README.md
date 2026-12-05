# ratifypoint

> One knowledge base for a project and every AI coding agent that works on it.
>
> **Agents propose. Humans confirm. Git remembers.**

This npm package reserves the `ratifypoint` name. RatifyPoint itself is a Python
tool that keeps a project's rules, decisions, facts and other knowledge as files
in the repository and delivers them to Claude Code, Codex and other MCP clients.

Install it from PyPI:

```bash
uv tool install ratifypoint        # or: pipx install ratifypoint
ratifypoint install claude-code    # and/or: ratifypoint install codex
```

https://pypi.org/project/ratifypoint/

This package exposes no runtime behavior; `require("ratifypoint")` returns a frozen
object with the product description and installation pointer.
