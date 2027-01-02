---
name: hackmas-configurador-handoff
description: When you finish building a project, hand it to the hackmas-configurador agent (A2A/MCP) with a structured manifest + production tests so it configures, deploys, verifies and only then reports the URL as online. Never include secret values.
---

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
> [connecting-accounts.md](docs/connecting-accounts.md).

Who this file is for: you, the coding agent that just built a
project. It tells you exactly what note to write and where to
send it so the configurator agent puts the project online and
proves it works. You never send secret values; the human
connects accounts once on Fly.io's website (see
`docs/connecting-accounts.md` in this repo).


# Hand off to hackmas-configurador

You built the project, so you know what it needs. Do not make the
configurator guess from files: send a **handoff manifest**.

## When

As soon as the project builds/runs locally and the human wants it
configured/deployed (hosting, database, payments, events, email,
error tracking, DNS — the address book that points a domain
at an app — and env vars).

## Build the manifest

Use `examples/sample-manifest.json` in this repo as the template.

Required shape (manifest_version "1.0"):

- `goal` — one sentence: what "done" means.
- `project` — `name`, `description`, `repo`.
- `runtime` — `start_command`, `port`, `health_path`.
- `services` — from the catalog only: `github`, `railway`, `fly`,
  `stripe`, `inngest`, `sentry`, `resend`, `cloudflare`, `supabase`,
  `sprite`. Each with `why` and `status`
  (`configured` / `missing` / `unknown`). Be honest about what still
  needs the human's login/connector.
- `env` — env vars **by name only**: `name` (e.g. `DATABASE_URL`),
  `purpose`, `required`. **Never a value.** A manifest containing a
  secret value anywhere (even disguised in an innocent field) is
  rejected and the value is discarded, not logged. Connectors
  inject values at call time; you never see or send them.
- `limits` — `monthly_cost_ceiling_usd`, `autonomy`
  (`propose_only` / `act_with_approval` / `act_within_limits`).
  The manifest grants **no approval** and skips **no policy check**;
  human approval is separate.
- `verification.tests` — the production tests that prove the app
  works, not just that it responds: `name`, `method`, `path`,
  `expect_status`, optional `expect_body_contains`,
  `timeout_seconds`. Safe to run again and again by default
  (idempotent: twice changes nothing extra; GET/HEAD reads
  qualify, POST only when declared `"idempotent": true`).
  Destructive tests are barred
  without human approval. Pick checks only you would know: the
  route that must return the example record you planted, the
webhook test (a fake event notification) that
  must be accepted, the page that must contain the product name.

## Call the agent

A2A (agent-to-agent): discover the Agent Card at
`/.well-known/agent-card.json` (its "who I am" page), then a
JSON message named `SendMessage` to `/a2a`
with the manifest as a data part:

```json
{"jsonrpc": "2.0", "id": 1, "method": "SendMessage",
 "params": {"message": {"role": "ROLE_USER", "parts": [
   {"text": "Configure and deploy this project until the production tests pass."},
   {"data": {"manifest": { "...": "your manifest" }},
    "mediaType": "application/json"}]}}}
```

MCP (agent-to-tools): call `configurator_agent` with
`{"manifest": {...}, "approved": false}`. Set `approved` only when
the human actually approved paid/visible effects — never invent it.

## Report back

The configurator deploys, runs your production tests against the
public URL, and only delivers "verified online" on a green run; a
red run goes back to its brain to diagnose, fix, redeploy and
retest. Report to the human: the verified URL + production-test
results, and honestly what remains `planned_not_executed` pending
their login/connector per service. If it refuses because the
Gemini connector is not connected, relay that one human step
(connect it on the official Fly screen; key never goes in chat).
