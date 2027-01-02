# Plugins: adding a service, safely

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
