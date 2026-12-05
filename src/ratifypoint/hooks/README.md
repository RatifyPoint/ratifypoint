# Hooks

The start hook of Claude Code and Codex: the start context on every session or subagent start. The `ratifypoint hook session-start <client>` command passes the hook's JSON here and prints the answer.

## Inputs and outputs

| What | Input | Output |
|---|---|---|
| `session_start(stdin, client, home)` | the JSON of `SessionStart` or `SubagentStart`, client name, home folder | JSON with `additionalContext`: the start context; at `SessionStart` also `systemMessage`, one line for the user |

## Main logic

- **Context:** the same as `get_project_context()` without paths, for the project of the hook's `cwd`.
- **The user's line** (only at `SessionStart`): `RatifyPoint: <N> project records; the agent got the start context.`, or that the project is not set up and the agent knows it can set it up.
- **Long text** is given in full. Over 10,000 characters it starts with a line asking the agent to read the whole file: Claude Code saves such a text to a file and shows only its beginning. Codex hooks are set to pass any size.
- **Errors:** outside Git the hook prints nothing; any other error gives only `RatifyPoint: no start context: <error>` to the user. The agent keeps working and can call `get_project_context`.
