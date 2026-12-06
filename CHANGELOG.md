# Public releases

## 2026.12.0 · December 6, 2026

- Selecting English during setup completes the language step. Choosing Other opens a text field for the language name.
- The agent reuses current file context and record details across steps and requests them again when they are missing or outdated.
- Record forms explain how to split knowledge into independently reusable records. Requests for several record kinds show their common fields once.
- When a filename search also finds records matching only individual words, the results mark the case-sensitive exact filename matches.

## 3.0.4 · December 5, 2026

- RatifyPoint is available through `uv tool install ratifypoint` and pip. [PyPI release](https://pypi.org/project/ratifypoint/3.0.4/)
- GitHub and PyPI distribute the same verified wheel and source archive with the user guide and Apache 2.0 license. [Release files and checksums](https://github.com/RatifyPoint/ratifypoint/releases/tag/v3.0.4)

## 3.0.3 · December 1, 2026

- The first GitHub release includes the CLI and integrations for Codex and Claude Code. The installer validates the CLI and shows which executable each plugin will use. [Release files](https://github.com/RatifyPoint/ratifypoint/releases/tag/v3.0.3)
- Each client starts its MCP server and hooks using the absolute path to the installed CLI.
