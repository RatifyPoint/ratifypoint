# Public releases

## 2026.12.6 · 2026-12-18

- Review related knowledge in one confirmation, keep complete versions for precise historical reads, and show candidate IDs before details. Compact forms and source references reduce repeated instructions.

## 2026.12.5 · 2026-12-18

- Search approved knowledge and archive documents together by keywords and meaning. Use double quotes for literal phrases.
- Search returns up to 25 knowledge summaries and 10 archive excerpts in 5,000 characters. Results keep the applicable scope and warnings. Use the returned archive offset to continue.
- Search highlights matching fields, including procedure steps and supporting notes. Partial archive previews include the document length. Pass the document ID to `get_record` for the full text.
- New and updated records are searchable by text immediately. Vector indexing continues in the background and reuses unchanged passages.
- Agent guidance now distinguishes observations, decisions and rules from a single source and keeps revised conditions in the main statement.
- Existing stores keep record format 4. See the [upgrade and rollback notes](docs/installation.md#from-2026124).

## 2026.12.4 · 2026-12-18

- Review each proposal with its project, destination store and applicable paths. Compare edited lines directly and request a correction before saving a new record.
- Search a local archive with shorter citations, source locations and file times. Read a document in one request with continuation for long text. The index reuses unchanged passage embeddings.
- Ask an agent to [extract proposals](docs/REFERENCE.md#archive-extraction) from selected sources. This experimental workflow uses the agent's model and requires your approval for each change.
- Find topics in the startup context and see when a linked decision has changed. Existing full record IDs still work.
- **Breaking change.** The `report` command and delivery receipts are gone. Use `ratifypoint get_context path/to/file` for current guidance. Read the [upgrade and rollback notes](docs/installation.md#from-2026123) before writing to shared stores.

## 2026.12.3 · 2026-12-17

- Connect local archives, search files offline across languages and verify passages against the indexed document revision.
- Use `ratifypoint archive connect` to attach a folder. The MCP server updates its local index in the background. Use `search_records` and `get_record` for [search and passage navigation](docs/REFERENCE.md#archive).
- Installation includes the search model. Existing 2026.12.2 stores need no migration. Review [archive privacy and rollback](docs/installation.md#existing-projects) before upgrading.
- Follow the new [quick start](README.md#quick-start), [12 use cases](docs/use-cases/README.md) and guides for [teams](docs/team-setup.md), [shared standards](docs/organization.md) and [privacy](docs/privacy.md).

## 2026.12.2 · 2026-12-15

- Capture the OS username once per request and use the active project's Git name and email when available. Personal records keep only the OS username.
- Read existing 2026.12.1 records without migration. [Upgrade all clients sharing a store](docs/installation.md#existing-projects) before writing or editing records with the new author fields.

## 2026.12.1 · 2026-12-15

- **Breaking change for existing projects.** Record format 4 and portable project settings require a separate migration. [Back up your records before upgrading](docs/installation.md#existing-projects).
- Use the built-in personal store in any folder. Create, connect, update and disconnect shared stores with `ratifypoint store`.
- Retrieve the same context with `get_context` through MCP and the CLI. Startup hooks show how many entries each active store delivered.
- Confirmed writes recheck the target store, Git revision and current records before saving.
- Enable optional JSON diagnostics on stderr with `RATIFYPOINT_LOG_OUTPUT=stderr`. Logging is off by default.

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
