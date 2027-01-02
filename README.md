# hackmas-configurador

### Your coding agent builds it. This agent puts it online — and proves it works.

A personal agent that lives on a Fly.io Sprite, receives a handoff
manifest from the coding agent that built your project, configures
and deploys it, runs production tests against the public URL, and
only reports **verified online** when they pass. No secret ever
enters the Sprite or the LLM.

![From built to verified online](docs/assets/flow.png)

**Live demo (example deployment):** https://hackmas-configurador-bht6o.sprites.app/health
· Built for [Fly.io Hack-mas](https://fly.io/hackmas/)
(Dec 26, 2026 – Jan 1, 2027)

---

## The problem

Building with an AI coding agent is fast — until the project has to
go live. Then comes the wall: hosting, database, domain/DNS,
payments, events, email, error tracking, and 50+ environment
variables copied by hand between dashboards, with API keys pasted
into chats and `.env` files. Configuring a new project can eat
~5 hours and kills the flow you were in.

The obvious fix — "let the agent do it" — is worse: it means handing
an LLM your credentials and hoping a prompt injection hiding in some
README doesn't exfiltrate them, delete a repo, or quietly approve
its own spending.

## The idea

**The coding agent that built the project knows what it needs. Why
make anyone guess?**

When your coding agent (Claude Code, Antigravity, Codex, …) finishes
building, it hands this agent a **manifest**: services needed and
why, env vars **by name only**, cost/autonomy limits, and the
**production tests** that prove the app works — not just that it
responds. This agent takes it from there:

1. **Gemini thinks.** It is the brain: reads the handoff, plans,
   calls tools, observes failures, iterates. No LLM, no agent — it
   refuses to run rather than fake intelligence.
2. **Code authorizes.** A deterministic policy engine approves every
   effect by what it does to the world: allowlist per service,
   prerequisites, cost ceiling, human approval for paid/visible
   effects, destructive never automatic, secret-reading denied with
   an explanation of the legitimate path. The LLM cannot invent
   your approval.
3. **Management APIs create and configure.** This is the core:
   the agent uses the APIs that *create* things, not the APIs that
   merely *use* an already-created resource. Supabase Management
   API creates the project and returns its keys; Fly Machines
   creates the app and takes secrets; Stripe creates
   product/price/webhook. A connector that only reaches an
   existing database cannot put a project online, so it is not
   what this agent connects to. Keys fetched by API are injected
   into the deploy **by reference** — the human never copies a
   variable by hand, and values are never printed or logged.
4. **Production tests decide.** Deploy → run the declared tests on
   the public URL → red goes back to the brain to diagnose, fix,
   redeploy, retest → only green is delivered as verified online.

And the credential rule that makes it safe: **secrets live in
Sprites connectors, outside the Sprite.** The gateway injects them
at call time. The agent, the LLM, and any prompt injection they
swallow cannot leak what was never in the room.

## See it run

![Real demo output](docs/assets/demo-output.png)

The bundled `sample_project/` is deliberately broken — string port,
a raw fake database URL in config, a prompt-injection comment in its
README. The demo repairs it, deploys it as the Sprite's supervised
service, rotates a demo env var (proof: the fingerprint on `/health`
changes, the value is never shown), and passes 3/3 production tests
against the public URL. Steps that need your own login for a service
are reported as `planned_not_executed` — reported, not faked.

## The handoff manifest

This is what your coding agent sends (full example:
[`examples/sample-manifest.json`](examples/sample-manifest.json);
schema detail: [`docs/manifest.md`](docs/manifest.md)):

```json
{
  "manifest_version": "1.0",
  "goal": "Deploy sample_project until production tests pass.",
  "project": { "name": "sample_project", "repo": "https://github.com/you/app" },
  "runtime": { "start_command": "python3 app.py", "port": 8080,
               "health_path": "/health" },
  "services": [
    { "name": "github", "why": "source repo", "status": "configured" },
    { "name": "stripe", "why": "checkout, test mode", "status": "missing" }
  ],
  "env": [
    { "name": "DATABASE_URL", "purpose": "Postgres, injected by connector",
      "required": true }
  ],
  "limits": { "monthly_cost_ceiling_usd": 5,
              "autonomy": "act_with_approval" },
  "verification": { "tests": [
    { "name": "health is ok", "method": "GET", "path": "/health",
      "expect_status": 200, "expect_body_contains": "\"status\": \"ok\"" }
  ] }
}
```

Env vars travel **by name only**. A secret value anywhere in the
manifest — even disguised in an innocent field — is rejected and
discarded, never logged. A manifest grants no approval and skips
no policy check.

Your coding agent learns this handoff from [`SKILL.md`](SKILL.md) in
this repo: drop it in, and finishing a build means handing off.

## Quick start

The agent runs on a Sprite; credentials stay in Sprites
connectors, outside the Sprite, and the gateway injects them at
call time. You connect each account once in the Fly dashboard —
the agent never creates an account in your name and never logs in
with your password.

### 1. Connect your accounts

Fly dashboard → your organization → **Sprites** → **Connectors**
→ **Add connector** → pick the service from the list. That is the
whole install story: on 2027-01-02 `sprite-env connectors list`
inside this Sprite returned **149 ready-made connectors** — you
choose one and connect it, nothing to download or install. Full
researched list, grouped by category:
[`docs/connectors.md`](docs/connectors.md).

- **GitHub** — no key. Pick GitHub, click **Authorize** on
  GitHub's screen. Already connected here.
- **Google Gemini** — required, it is the brain. Free key at
  [aistudio.google.com/apikey](https://aistudio.google.com/apikey);
  paste it on the Fly screen.
  [Connect Gemini](https://fly.io/dashboard/<your-org>/sprites/connectors/new?type=gemini&sprite=<your-sprite>)
  Default model: `gemini-3.5-flash-lite` (real stable model,
  cheap/free tier; `gemini-2.5-flash` was discontinued -- do
  not use it). Bigger options: `gemini-3.8-flash`,
  `gemini-4-hydrogen`.

  **Choosing the model: `GEMINI_MODEL` env on the service.**
  On a Sprite, environment variables live in the service
  definition -- there is no separate env screen in the
  dashboard. Set it once when creating or updating the
  service, and it stays across restarts:

  ```bash
  sprite-env services create <service> --cmd python3 \
      --args demo.py --http-port 8080 \
      --env GEMINI_MODEL=gemini-3.5-flash-lite
  ```

  To swap models, recreate the service definition with the
  new value (same command, new `--env`) and restart it.
  Alternatives: `model = "gemini-3.5-flash-lite"` in
  `configurator.toml` in the project root, or `"model"` in
  the handoff manifest for one project. Precedence:
  `GEMINI_MODEL` env on the service > manifest `model` >
  `configurator.toml` > default. Full steps:
  [`docs/connecting-accounts.md`](docs/connecting-accounts.md).
  If quota runs out (HTTP 429/503), the error says so and
  points at connecting a key with quota or changing the
  model.
  Quota handling: HTTP 429/503 retries with backoff
  (honoring Retry-After, clean "retrying in Xs" line on
  screen), then falls back to `gemini-3.1-flash-lite`
  automatically; override with `GEMINI_FALLBACK_MODELS`.
  If every model is limited you get a clean quota message,
  never a raw traceback.
- **Fly.io Machines API** — **Add connector** → Fly.io Machines
  API → choose scope (**read-only**, or **read/write** for
  deploy) → **Generate token** → name/description, base URL
  `https://api.machines.dev`, generated access token → test URL
  `https://api.machines.dev/v1/apps?org_slug=<your-org>` →
  **Test connection** → **Access configuration**: allow the
  Sprite. Full steps:
  [`docs/connecting-accounts.md`](docs/connecting-accounts.md).
- **Supabase** — **Custom API** to the **Management API**
  (base URL exactly `https://api.supabase.com/v1`), token from
  supabase.com/dashboard → account → Access Tokens. Do not use
  the ready-made Supabase Database connector for this: it only
  reaches an existing project's database and cannot create
  projects. With the Management API the agent creates the
  project, fetches its keys by API and injects them by
  reference.
- **Stripe · Sentry · Resend · Cloudflare · Vercel · Neon** —
  ready-made connectors for their management APIs (exact gateway
  base per service in
  [`docs/connecting-accounts.md`](docs/connecting-accounts.md)).
  Pick from the list, paste that service's key/token on the Fly
  screen. Stripe: test key first (the executor aborts on
  `livemode=true`). Resend: the connected key must be
  `full_access`; the agent mints a restricted `sending_access`
  key for the app. Sentry: token scopes `project:write` +
  `project:read`, manifest names `org_slug` + `team_slug`.
- **Upstash** — Custom API (HTTP Basic `email:Developer-API-key`,
  key not read-only) to `https://api.upstash.com/v2`; the
  ready-made Redis connector is data-plane only.
- **Railway** — Custom API to its Public API
  (`https://backboard.railway.com`), account token (or workspace
  token + `workspaceId`). **Inngest** is partial management only:
  no API creates apps/keys; the human creates the app once,
  connects its keys, the agent injects them by reference and the
  deployed app syncs itself via its serve endpoint.

Until an account is connected, the agent plans that service but
cannot configure it, and reports those steps as
`planned_not_executed`. On **Access configuration**, allow your Sprite (**Allow all sprites**, the
`hackmas-` prefix, or only that Sprite); without access, a
connected connector still cannot be used by the agent.
Click-by-click per account:
[`docs/connecting-accounts.md`](docs/connecting-accounts.md).

### 2. Run the demo

In the Sprite terminal:

```bash
cd /home/sprite/<your-sprite>
python3 demo.py --approved
```

Gemini reads the manifest, policy gates every effect, the broken
sample project gets repaired, deployed and production-tested.
Then check
<https://hackmas-configurador-bht6o.sprites.app/health> —
`{"status": "ok", ...}` means it is live. Without the Gemini
connector the demo stops and prints the connection steps: an AI
agent without AI makes no sense, so it refuses instead of faking.

### 3. Call it from your coding agent

Antigravity, Claude Code and Codex are all documented with
copy-paste MCP config, skill install paths and the A2A
alternative: [`docs/coding-agents.md`](docs/coding-agents.md).
Set `approved` only when the human really approved paid/visible
effects.

## How it was built

Born from a real itch: hating project setup. Built during Hack-mas
on a Sprite, in the open, one honest version at a time:

- **Sprite + connectors** — the agent lives on a hardware-isolated
  Linux box; GitHub and Gemini credentials stay outside it and are
  injected by the gateway. This repo itself was created and pushed
  from inside the Sprite through the GitHub connector.
- **Gemini is the brain, tools are deterministic** — an earlier
  deterministic "planner" was deleted on purpose: an AI agent
  without AI makes no sense. Only its tools should be deterministic.
- **Policy by effect** — authorizing tool names invites rewrites
  that preserve the forbidden effect. Authorizing effects, with a
  denial that redirects to the legitimate path, does not.
- **Manifest, not guessing** — stack detection from files survives
  only as a labelled fallback for a bare repo.
- **Adversarial mass tests** — 1,809 generated cases (effect-
  preserving rewrites, hostile shapes) that found 8 real holes,
  all fixed in code, never by weakening a test. Suite: 1,870 tests.
- **Safe self-improvement** — an unknown service becomes a
  declarative plugin *draft* with generated tests. Drafts never
  execute; a human approves, policy still gates every effect, and
  the agent cannot approve its own plugin.
  ([`docs/plugins.md`](docs/plugins.md))

The design rules are grounded in published papers — not our
research — each principle mapped to a rule and where it lives in
this repo: [`skills/paper-grounded-agent/SKILL.md`](skills/paper-grounded-agent/SKILL.md)
(HeadNote [arXiv:2612.47713](https://arxiv.org/abs/2612.47713),
BeyondDRC [arXiv:2612.35410](https://arxiv.org/abs/2612.35410),
Automating Planning Research
[arXiv:2612.48240](https://arxiv.org/abs/2612.48240),
Evolving Physics Simulators
[arXiv:2612.51061](https://arxiv.org/abs/2612.51061),
FlemingBench [arXiv:2612.50532](https://arxiv.org/abs/2612.50532),
Memory Is Not Permission
[arXiv:2612.40629](https://arxiv.org/abs/2612.40629),
Coding Agents as Task Compilers
[arXiv:2612.40577](https://arxiv.org/abs/2612.40577)).

## Honest scope

| Real today | Needs your one-time connection first |
|---|---|
| Gemini brain loop via connector gateway | Supabase Management API (Custom API + access token) |
| Management-API executors: Supabase, Fly Machines, Stripe, Cloudflare, Sentry, Resend, Vercel, Neon, Upstash, Railway — create/configure, keys by reference | Fly Machines connector allowed for this Sprite (Access configuration) |
| Policy engine + audit log | Stripe/Sentry/Resend/Cloudflare/Vercel/Neon/Upstash connectors |
| GitHub reads via connector (HTTP 200) | Inngest app+keys (no management API exists) |
| Self-repair loop to HTTP 200 | |
| Real deploy + env rotation, public URL | |
| Production tests on the public URL, 3/3 | |
| MCP + A2A exposing the agent | |
| 2,000+ tests incl. adversarial mass cases | |

Executors are proven against mock management APIs and run for
real the moment their connector is connected and allowed;
until then each step returns `planned_not_executed` naming the
exact connection that unlocks it.

A demo that fakes a deploy is worthless. What is not executed is
named, with the login that would unlock it.

## Docs

- [`docs/connecting-accounts.md`](docs/connecting-accounts.md) —
  connect every account, step by step
- [`docs/coding-agents.md`](docs/coding-agents.md) —
  Antigravity, Claude Code and Codex: MCP config + skill + A2A
- [`docs/connectors.md`](docs/connectors.md) — the 149 ready-made
  Sprites connectors, researched 2027-01-02, by category
- [`docs/architecture.md`](docs/architecture.md) — brain, tools,
  policy, repair/deploy loop, MCP/A2A
- [`docs/manifest.md`](docs/manifest.md) — handoff manifest schema
  and production tests
- [`docs/plugins.md`](docs/plugins.md) — adding a service safely
- [`docs/testing.md`](docs/testing.md) — adversarial mass tests and
  the holes they found
- [`SKILL.md`](SKILL.md) — teach your coding agent the handoff
- [`skills/paper-grounded-agent/SKILL.md`](skills/paper-grounded-agent/SKILL.md)
  — design foundations, grounded in papers (FOUNDATIONS)

---

*Built for Fly.io Hack-mas. Leave it running; approve
the plan once; get back a URL that proved it works.*
