# Plugins: self-improvement with a brake

> **Plain words first.** The agent is an employee living in a
> small rented room at Fly.io called a **Sprite** (a small Linux
> computer). A **connector** is the doorman who holds your keys
> outside the room and makes calls with them, so the agent never
> sees a password or an **API key** (a long secret password a
> service gives a program). A **manifest** is the structured
> handoff note saying what a project needs, with **env var**
> *names* only (an env var is a named note a program reads at
> startup; the name is safe, the value is the secret). The
> **policy** is the rulebook in code authorizing every effect.
> **Deploy** means putting the project online; a **health check**
> opens its `/health` page to ask "are you alive?". **MCP** is
> how a coding agent calls a tool; **A2A** is how one agent sends
> a task to another agent. **OAuth** is just the screen where a
> service asks you to click **Authorize** instead of copying a
> key. Connecting accounts, click by click:
> [connecting-accounts.md](../docs/connecting-accounts.md).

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
