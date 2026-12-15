# Storage

`Project.discover` resolves the nearest marker. A working directory without a marker has a machine-local scope. Declaring a portable name preserves access to personal scopes created in that folder.

`UserSettings` owns the XDG registration file and the personal store. The [request context](../../../docs/ARCHITECTURE.md) keeps the initial selection from `Workspace.open`. A different path group or a confirmed write can require a fresh selection. It discovers an embedded store in the current checkout and adds registered stores whose selectors match the portable project name. Personal exclusions match the resolved directory and its descendants. An explicit registration can update the path after moving a store.

`Store` owns its directory, name, record language and project selectors. All reads and writes use its lock. A single record publishes by atomic replacement. A batch has a journal in the same store and can resume after process interruption. The journal checks the destination, approved file contents and Git revision when applicable. A conflicting external edit is reported to the caller.
