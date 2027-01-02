# hackmas-configurador

### Your coding agent builds it. This agent puts it online — and proves it works.

A personal agent that lives on a Fly.io Sprite, receives a handoff
manifest from the coding agent that built your project, configures
and deploys it, runs production tests against the public URL, and
only reports **verified online** when they pass. No secret ever
enters the Sprite or the LLM.

![From built to verified online](docs/assets/flow.png)

**Live demo:** https://hackmas-configurador-bht6o.sprites.app/health
· Built for [Fly.io Hack-mas](https://fly.io/hackmas/)
(Dec 26, 2026 – Jan 1, 2027)

> **Resumo (PT-BR):** agente pessoal num Sprite da Fly.io que recebe
> o manifesto do agente de código que construiu teu projeto,
> configura e faz deploy, roda testes de produção na URL pública e
> só entrega "verificado online" quando passa. Nenhum segredo entra
> no Sprite nem no LLM: as credenciais ficam nos connectors, fora
> da máquina, e um motor de política em código autoriza cada efeito.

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
3. **Tools execute.** Deterministic hands: repair loop, deploy, env
   rotation, GitHub through its connector, production-test runner.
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

### 1. Connect your accounts (once, you log in — never the agent)

The agent **never creates an account in your name and never logs in
with your password**. You log in once on each official screen and
connect the service; after that it acts through the connector
gateway, with policy authorizing every effect. Keys are pasted
**only** on the official Fly/service screen — never in chat, code,
or a repo.

| Service | How you connect it | Status |
|---|---|---|
| GitHub | Sprites connector (`type=github`), OAuth | ✅ real reads today |
| Google Gemini | Sprites connector (`type=gemini`), free AI Studio key on the Fly screen | 🧠 the brain; required |
| Fly.io | Sprites connector (`type=fly`), one click | deploy on Sprite ✅, Machines planned |
| Supabase | Sprites connector (`type=supabase`) | planned executor |
| Railway · Stripe · Inngest · Sentry · Resend · Cloudflare | custom connector (`type=custom_api`) with your token/test key | planned executors |

Step-by-step for every account, where each credential lives, and
what the agent can/cannot do without it:
**[`docs/connecting-accounts.md`](docs/connecting-accounts.md)**.

### 2. Run the demo

Inside the Sprite, with the Gemini connector connected:

```bash
python3 demo.py --approved        # end-to-end: manifest -> verified online
python3 -m unittest discover -s tests   # 1,865 tests, LLM mocked
```

Without the Gemini connector (or `GEMINI_API_KEY` env), the demo
shows the agent refusing to fake it — that refusal is the design.

### 3. Call it from your agents

```bash
python3 mcp_server.py        # MCP: configurator_agent (manifest in, result out)
python3 a2a_server.py 8765   # A2A: Agent Card + JSON-RPC SendMessage
```

- **MCP** — your coding agent calls `configurator_agent` with
  `{"manifest": {...}, "approved": false}`. Set `approved` only when
  the human actually approved paid/visible effects.
- **A2A** — another agent discovers the Agent Card at
  `/.well-known/agent-card.json` and sends a task with the manifest
  as a data part. Agent to agent: the builder passes the baton to
  the one who puts it online.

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
  all fixed in code, never by weakening a test. Suite: 1,865 tests.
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

| Real today | Planned, reported as `planned_not_executed` |
|---|---|
| Gemini brain loop via connector gateway | Railway / Fly Machine app creation |
| Policy engine + audit log | Stripe product/price/webhook (test mode) |
| GitHub reads via connector (HTTP 200, key off-Sprite) | Inngest · Sentry · Resend setup |
| Self-repair loop to HTTP 200 | Cloudflare DNS · Supabase provisioning |
| Real deploy + env rotation, public URL | Each needs your login/connector first |
| Production tests on the public URL, 3/3 | |
| MCP + A2A exposing the agent | |
| 1,865 tests incl. 1,809 adversarial cases | |

A demo that fakes a deploy is worthless. What is not executed is
named, with the login that would unlock it.

## Docs

- [`docs/connecting-accounts.md`](docs/connecting-accounts.md) —
  log in to every account, step by step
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

*Built by Yan Mayck for Fly.io Hack-mas. Leave it running; approve
the plan once; get back a URL that proved it works.*
