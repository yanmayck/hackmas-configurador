# Architecture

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

How to read this page: first the brain (who thinks), then the
hands (what executes), then the rulebook (what is allowed), then
the two doors other agents use to reach this one.


Two kinds of parts, with a hard boundary between thinking and
authorizing — because an AI agent without AI makes no sense, and
only its tools should be deterministic.

![Flow](assets/flow.png)

## Brain — `agent.py`

Gemini is the agent. It receives the goal plus tool results
(manifest or stack detection, policy verdicts, health, errors),
decides the next step in JSON, calls a tool, observes, and
iterates until the project is healthy/online, blocked, or at the
step ceiling.

Credential path, in order:

1. **Sprites Google Gemini connector** — the code discovers it via
   `sprite-env connectors find gemini` and calls
   a web request to the doorman's address (the **gateway** —
   the doorman's service window) asking Gemini to answer,
   sending **no credential at all**; the doorman attaches the
   key, exactly like GitHub.
2. **Fallback:** the key in an env var (`GEMINI_API_KEY`) plus
   Google's Python library (an **SDK** is a ready-made library
   for calling a service).

With neither, `MissingLLMError` stops everything with the exact
connector setup URL. There is no keyword planner and no
deterministic fallback brain. An earlier version had one; it was
deleted on purpose.

## Tools — `tools.py`, `configurator.py`, `repair_loop.py`, `deploy.py`, `prod_tests.py`

Deterministic hands the brain calls:

- `detect_stack` — reads `requirements.txt`, `package.json`,
  `.env.example`, README, config; labelled fallback for a bare
  repo when no manifest arrives. It feeds the LLM; it is not the
  agent.
- Service catalog — GitHub, Railway, Fly.io, Stripe, Inngest,
  Sentry, Resend, Cloudflare, Supabase, Sprite deploy. Each entry
  declares effects, env-var *names*, login method, official
  docs/setup URLs, and real-vs-planned executor status.
- GitHub reads (`whoami`, `list_repos`) executed live through the
  Sprites connector gateway, no authorization header in code.
- `repair` — configure → verify → diagnose → fix → repeat: starts
  the project for real, probes health, diagnoses concrete
  problems (port as string, raw secret in config, missing DB
  reference), applies only policy-allowed fixes, stops at healthy,
  attempt ceiling, or human-needed.
- `deploy` / `deploy_and_verify` — registers the repaired project
  as the Sprite's supervised `http` service (restart-always, port
  8080), configures env, makes the URL public, rotates a demo env
  var (definition replaced + service restarted; proof is the
  SHA-256 fingerprint on `/health` changing, value never shown),
  then runs the declared production tests on the public URL.
  Note: Sprite service env is visible in the service definition
  to the org, so only demo values go there; real credentials stay
  in connectors.
- `production_tests` — safe to run again and again by default
  (**idempotent** means running it twice changes nothing extra); destructive
  barred without human approval; only `http(s)` bases without
  embedded credentials.

## Policy — `policy.py`

Deterministic code authorizing every effect the LLM requests, **by
its effect on the world**:

- an **allowlist** per service (a list of what is allowed;
  anything not on the list is denied by default);
- prerequisites, meaning steps in the right order (no
  **webhook** — a web address a service calls to notify you of
  an event — before the app is online to receive it; no secret
  reference before the app exists);
- monthly cost ceiling — negative/NaN/inf costs are denied, they
  do not slip under the ceiling;
- human approval for paid/visible effects — approval is a fact
  about the human, forced against the run's real approval flag;
  the LLM cannot invent it;
- destructive effects never auto-approved, not even with approval;
- secret-reading/printing denied, with a redirecting explanation
  of the legitimate path (reference by name, connector injects);
- every verdict and execution is written to an audit log (a
  diary file that only grows, one JSON record per line — that
  format is called JSONL), with secret values blacked out.

## Interfaces — MCP and A2A expose the agent, not loose tools

- **MCP** (`mcp_server.py`; the two programs talk through
  standard input/output, exchanging JSON messages — that style
  is called stdio JSON-RPC): `configurator_agent`
  (goal and/or manifest in, verified result out) and
  `configurator_status`.
- **A2A** (`a2a_server.py`, HTTP): Agent Card at
  `/.well-known/agent-card.json` (the Agent Card: a small
  "who I am and what I do" page), then JSON messages named
  `SendMessage`/`GetTask`
  at `/a2a` (v0.3 aliases accepted), tasks with state and
  artifacts. Manifest travels as a data part.

Without the Gemini connector, MCP returns a configuration error
and A2A tasks fail with the same instruction — never a faked plan.

References: A2A v1.0 <https://a2a-protocol.org/dev/whats-new-v1/>,
Google GenAI SDK <https://googleapis.github.io/python-genai/>.

## Why not webhooks / IaC / a generic provisioner?

(IaC, "infrastructure as code", means describing servers in
files so a tool creates them the same way every time. A generic
provisioner is a tool that creates accounts/resources for you.)

A webhook only notifies about events at a web address that must
already exist;
configuring the webhook is one of the steps this agent plans. IaC
converges state someone already declared; the gap is day one,
across services owned by different companies, starting from a
repo and a description. Generic provisioners exist — the
differentiator here is governance: a persistent personal agent
whose credentials never enter the machine or the model,
authorizing each effect in code, callable by your coding agent
over MCP/A2A, and only claiming success when production tests
pass on the public URL.
