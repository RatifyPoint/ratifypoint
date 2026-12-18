# RatifyPoint architecture

The [reference](REFERENCE.md) describes the public commands, tools and record formats.

## How a request runs

A CLI invocation, an MCP call or a client hook opens one request pipeline. Its adapter interprets the incoming protocol and validates the arguments. It calls a public operation in `ratifypoint.application` with a typed `RequestContext` and the request's `LogCollector`. The adapter renders the response in the client's format.

For example, the CLI command `ratifypoint get_context`, the MCP tool `get_context` and session hooks use the same context operation. It resolves the project and applicable stores, selects records and renders context. A hook also formats a client event. A path request selects the guidance that applies to the named files and folders.

## Where to look

| Package | Responsibility |
| --- | --- |
| `api` | Parse terminal commands and hook events, expose MCP schemas, exchange forms and serialize results. |
| `request` | Hold validated parameters, working directory, workspace and confirmation state for a single call. |
| `logging` | Collect safe input summaries, events and timing. Optional JSON diagnostics go to stderr. |
| `application` | Coordinate record reads, writes, store administration, archive sessions, extraction and plugin installation. |
| [storage](../src/ratifypoint/storage/README.md) | Discover stores, read and validate files, lock writes and recover interrupted changes. |
| [model](../src/ratifypoint/model/README.md) and [knowledge](../src/ratifypoint/knowledge/README.md) | Define record fields, scopes, lifecycle, duplicates, conflicts, links and integrity. |
| [delivery](../src/ratifypoint/delivery/README.md) and [presentation](../src/ratifypoint/presentation/README.md) | Select applicable records, group results by kind and render confirmation forms. |
| [integrations](../src/ratifypoint/integrations/README.md) | Generate plugin files and register them with native clients. |

## Searching archives

Approved records and archive passages have separate local indexes and share
one search engine. It combines keyword matches and multilingual similarity.
Double quotes require literal phrases. A record can match by title, statement,
topic, procedure step or a supporting field. Search checks the current record
revision before using an indexed match. A new record can match by text while
its embedding is still being prepared.

One response fits up to 25 knowledge summaries and 10 archive excerpts in
5,000 characters, including scopes, warnings and references. The budget applies
only to search. Path-based delivery remains independent.

The MCP server watches the [archive sources](REFERENCE.md#archive) of connected stores. A single writer per folder updates a local SQLite index. Requests select sources visible to the current project and store. The search service combines text matches with multilingual vectors, then checks each selected file against its indexed SHA-256. A changed file requires a fresh search.

The model package in [packages/embeddings](../packages/embeddings/) pins the ONNX model and tokenizer by revision and SHA-256. Building it requires access to those files. The installed wheel includes both resources for offline use.

When a file changes, the indexer checks its contents and reuses vectors for unchanged passage inputs. Search results group excerpts by document. Use the document reference to read the text, or a passage reference for a shorter excerpt.

## Extracting from an archive

An explicit `extract_archive` request starts a separate workflow. The calling agent interprets the text. RatifyPoint checks the submitted evidence and tracks drafts in a local journal. Each archive proposal requires its own direct approval. See [archive extraction](REFERENCE.md#archive-extraction) for storage, privacy and restart behavior.

## Reviewing related changes

`services/consistency` finds records affected by a proposed change in one store.
It checks incoming links, overlapping scopes, matching subjects and wording.
The agent reviews each candidate and can propose exact edits to text or steps.
An open question pauses the whole set. The user sees the proposed changes together.
The store rechecks the snapshot under lock and journals the confirmed versions together.

The lifecycle resolves effective time and registration time separately.
See [historical reads](REFERENCE.md#13-service-fields) and
[the review format](REFERENCE.md#reviewing-related-changes).

## Saving a record

The pipeline captures the OS username and any Git name and email for the request's working directory in `RequestContext.author`. It keeps that identity through confirmation. The [author fields](REFERENCE.md#13-service-fields) on a new version and on a state change follow the same policy. Personal records retain only the username.

An MCP request selects a destination, validates the proposal and asks the user to confirm its contents. A decline leaves the records unchanged. After confirmation the application locks the destination, rechecks the store and current records, and verifies the Git revision when applicable. If the approved change still matches, it writes the record and any associated history. A replacement preserves its predecessor and updates the links between versions.

## Development and verification

From a repository checkout, install the locked development environment and run the static checks.

```sh
uv sync --locked --group dev
uv run ruff check .
uv run ruff format --check .
uv run mypy src scripts
uv run python -m compileall -q src scripts
git diff --check
```

### Exercise the installed application

CI runs the functional lifecycle against installed wheels on Python 3.11 through 3.14. To investigate recovery or concurrency changes locally, run the additional reliability workflow below.

The reliability workflow first runs the full functional lifecycle in real Git projects. It exercises personal, embedded and standalone stores, MCP confirmation, edits and history, both start hooks, server restart and readback. It then exercises branch changes, concurrent writers, damaged records and interrupted writes. Give it a new workspace path. It keeps the generated projects and a results file there.

```sh
uv run python scripts/reliability_run.py --executable .venv/bin/ratifypoint --workspace /tmp/ratifypoint-reliability-new
```

To run just the complete functional lifecycle against a separately installed wheel, invoke `scripts/functional_run.py --executable /path/to/ratifypoint` with the development environment’s Python. CI builds the wheel once and exercises that wheel on Python 3.11 through 3.14.

### Verify native clients

With both clients installed, authenticated and connected, the following workflow uses their configured accounts to edit files in a generated project and verifies delivery using their actual session logs. It can consume subscription usage. Supply a new workspace path for each run.

```sh
uv run python scripts/client_functional_run.py --executable .venv/bin/ratifypoint --workspace /tmp/ratifypoint-clients-new
```

To verify what a person sees, follow the [quick start](../README.md#quick-start) in a disposable Git repository. In each native client, inspect the full proposal, choose **Skip**, then ask again and choose **Yes**. Retrieve the saved rule in a fresh session and compare its ID with `ratifypoint get_context`.

### Build the release files

```sh
uv build --wheel packages/embeddings --out-dir dist/model
uv build
uv run twine check --strict dist/*.whl dist/*.tar.gz dist/model/*
uv run check-wheel-contents dist/*.whl dist/model/*.whl
```

CI installs the application and model wheels together on Python 3.11 through 3.14. A release checks the SHA-256 of the model wheel downloaded from PyPI before publishing the application. The application wheel and source archive are identical on GitHub and PyPI.
