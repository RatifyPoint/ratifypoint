# MCP adapter

Eight tools over the command layer, using the official MCP SDK and stdio.
`create_server(start, home)` builds the server; `serve(start, home)` runs it.

- Tool calls are serialized. Unknown tool names and arguments are rejected.
- Every argument has a description in `inputSchema` explaining its purpose,
  format and existing restrictions; commands retain input validation. Record
  forms come from `get_record_form`; the `edit` description lists action fields.
- `save_record(record)` and `edit_record(edit)` accept one proposal each.
- Forms include the complete record or diff in the choice description.
- Accepted replies must contain an offered choice and correctly typed text.
  Session.ask rejects unavailable, declined, cancelled or invalid replies.
- There is no chat mode, approval argument or pending confirmation state.
- `get_record(fields=...)` returns structured content and matching JSON text;
  ordinary reading keeps its text presentation.
- The handshake-era transport keeps elicitation available to supported clients.
  The client's policy must also allow the dialog; capability alone is insufficient.
