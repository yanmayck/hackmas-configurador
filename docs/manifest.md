# The handoff manifest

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

In one sentence: the agent that built your project writes a note
saying exactly what the project needs to go online, so this agent
never has to guess. This page explains every field of that note.


Why guess? The coding agent that built the project knows what it
needs. [`../SKILL.md`](../SKILL.md) teaches any coding agent
(Claude Code, Antigravity, Codex) to hand this agent a manifest
over A2A (data part) or MCP (`configurator_agent` with
`manifest`). With a manifest, `detect_stack` is skipped; it stays
a labelled fallback for a bare repo.

Full example: [`../examples/sample-manifest.json`](../examples/sample-manifest.json).
Validation lives in `manifest.py` (stdlib only, clear errors).

## Shape (manifest_version "1.0")

- `goal` — one sentence: what "done" means.
- `project` — `name`, `description`, `repo`.
- `runtime` — `start_command`, `port`, `health_path`.
- `services` — catalog names only (`github`, `railway`, `fly`,
  `stripe`, `inngest`, `sentry`, `resend`, `cloudflare`,
  `supabase`, `sprite`), each with `why` and `status`
  (`configured` / `missing` / `unknown`). Honest about what still
  needs the human's login/connector — see
  [connecting-accounts.md](connecting-accounts.md).
- `env` — env vars **by name only**: `name`, `purpose`,
  `required`. Never a value.
- `limits` — `monthly_cost_ceiling_usd`, `autonomy`
  (`propose_only` / `act_with_approval` / `act_within_limits`).
- `verification.tests` — production tests (below).

## Rules that do not bend

- **No secret values, anywhere.** A value disguised in an innocent
  field is rejected and discarded, never logged or echoed — A2A
  task history is sanitized for the same reason. Connectors
  inject values at call time; nobody sends them.
- **A manifest grants no approval** and skips no policy check.
  Human approval for paid/visible effects is separate, and the
  LLM cannot invent it.
- **Unknown service = recorded gap**, not an invented API. It goes
  through the plugin brake ([plugins.md](plugins.md)) or becomes
  an update task.

## Production tests

The tests that prove the app works, not just that it responds —
declared by the agent that built it, because only it knows: the
route that must return the example record you planted, the
webhook test (a fake event notification sent to your app) that
must be accepted, the page that must contain the product name.

Each test: `name`, `method`, `path`, `expect_status`, optional
`expect_body_contains`, `timeout_seconds`. Safe to run again
and again by default (**idempotent**: running twice changes
nothing extra; reading pages with GET/HEAD always qualifies,
sending data with POST only when declared `"idempotent": true`);
destructive tests are barred without human approval. The runner
accepts only clean `http(s)` bases — no `file://`, no embedded
credentials.

Repair and deploy are one loop: deploy → run the declared tests
on the public URL → a red run goes back to the Gemini brain as an
observation to diagnose, fix, redeploy, retest → only green is
delivered as **verified online**. The example manifest's 3 tests
pass against the live public demo:

```
PASS  GET /health                  200  "status": "ok"
PASS  GET /                        200  sample_project
PASS  GET /definitely-not-a-route  404  (not a crash)
```
