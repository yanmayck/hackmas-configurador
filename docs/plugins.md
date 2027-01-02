# Plugins: adding a service, safely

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
> [connecting-accounts.md](connecting-accounts.md) (from the repo
> root: `docs/connecting-accounts.md`).

In one sentence: when a project needs a service this agent does
not know yet, the agent may *propose* a written description of
how to use it — a draft — but a draft never runs. You approve it
first, tests pass, and only then can it be used.


Self-improvement with a brake (`plugins.py`, `plugins/`). When a
project needs a service that is not in the catalog, the agent does
not invent an API and does not write code that runs itself.

## How it works

1. `research_service` looks the service up in the catalog's
   official docs/setup URLs. This runtime has no general
   web-search tool, and says so.
2. `propose_plugin` creates a **declarative plugin draft**
   (`plugins/drafts/`) — data, validated like a manifest, never
   generated code — plus generated tests.
3. **A draft never executes.** Not in production, not anywhere.
4. Promotion to `plugins/approved/` requires **human approval +
   green tests**. `approve_plugin` is deliberately not an LLM
   tool: the agent cannot approve its own plugin.
5. Even approved, policy gates every effect: destructive/secret
   effects are rejected at plugin-manifest validation, write/paid
   effects need per-run human approval, undeclared actions are
   denied by default, and an approved plugin with no wired
   executor reports `planned_not_executed` naming the login the
   human must connect (see
   [connecting-accounts.md](connecting-accounts.md)).
6. No official docs URL → no plugin. The gap is recorded and an
   update task is filed for the human / their coding agent
   instead of inventing an API.

## Why declarative-only

Generated code executing itself is exactly the hole the
adversarial tests were built to close (see
[testing.md](testing.md)). A plugin here is a validated
description of effects; execution still goes through the same
policy engine as everything else.
