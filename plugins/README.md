# Plugins: self-improvement with a brake

In one sentence: this folder holds proposed descriptions of new
services. Drafts in `drafts/` never run. Only a human-approved,
test-passing description may move to `approved/`.

When a service is not in the catalog, the agent may research its
official docs and **propose** a plugin. It may never run one it
invented.

- A plugin is declarative JSON data (`plugins.py` validates it),
  never generated code. Nothing here loads or executes code.
- `drafts/` -- proposed plugins. **Drafts never execute.**
- `approved/` -- only plugins a human approved after green tests.
  Approval (`approve_plugin`) is a human action and is deliberately
  not exposed as an LLM tool.
- Destructive and secret-reading effects are rejected at manifest
  validation, whatever kind is claimed. Write/paid/visible effects
  still need per-run human approval, and an approved declarative
  plugin with no wired executor reports `planned_not_executed`
  naming the login/connector the human must connect first.
- No official docs URL, no plugin: the agent records the gap and
  files an update task for the human / coding agent instead of
  inventing an API. This runtime has no general web-search tool.
