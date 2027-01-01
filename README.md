# hackmas-configurador

A personal project-configurator agent that runs on a Fly.io Sprite and
sets up a new project's infrastructure **without any secret ever
entering the LLM or the machine it runs on**.

Built for Fly.io Hack-mas (Dec 26, 2026 – Jan 1, 2027).

## The problem

Building with an AI coding agent is fast — until the project has to go
live. Then comes the wall: hosting, database, domain/DNS, payments,
workers, and 50+ environment variables copied by hand between
dashboards, with API keys pasted into chats and `.env` files. It can
eat ~5 hours and kills the flow. Worse, the obvious fix — "let the
agent do it" — means handing an LLM your credentials and hoping a
prompt injection in some README doesn't exfiltrate them.

## The design

Three layers, with a hard boundary between proposing and authorizing:

1. **Planner** (`configurator.py`) — turns a project description into
   a *typed plan* of effects (service + action + params + estimated
   monthly cost). An LLM can draft this plan; in this build the
   planner is deterministic so the demo is auditable.
2. **Policy engine** (`policy.py`) — deterministic code that
   authorizes every step **by its effect on the world**, not by the
   tool name:
   - allowlist of effects per service (deny by default);
   - ordering prerequisites (no deploy before the app exists);
   - cost ceiling per plan;
   - human approval required for paid/visible effects;
   - destructive effects are never auto-approved;
   - any step that tries to read/print a secret is denied — secrets
     are referenced by name and injected by the connector.
   - Denials carry a **redirecting explanation**: the limit in
     effect terms plus the legitimate path. A bare "denied" makes
     agents retry through another route to the same effect; a denial
     that explains the rule steers them to the allowed path.
3. **Executor** — runs only what policy allowed. Real effects go
   through **Sprites connectors**: the credential lives outside the
   Sprite, the gateway attaches it per call, and this code sends no
   `Authorization` header and holds no secret. Every verdict and
   execution lands in an append-only JSONL audit log.

The agent is also an **MCP server** (`mcp_server.py`, stdio), so a
coding agent can call `configurator_analyze`, `configurator_plan`,
`configurator_apply`, `configurator_repair`, and `configurator_status`
instead of touching credentials itself. And it speaks **A2A**
(`a2a_server.py`): MCP is agent->tools, A2A (Agent2Agent) is
agent->agent — another agent discovers this one via its Agent Card at
`/.well-known/agent-card.json` and hands it a task with a JSON-RPC
`SendMessage`, receiving a Task with artifacts, without seeing its
internals.

## v2: stack detection, service catalog, optional Gemini

`agent.py` reads the project itself (`requirements.txt`,
`package.json`, `.env.example`, README, config) and detects which
services the deploy needs from a catalog: **GitHub, Railway, Fly.io,
Stripe, Inngest** (events instead of running Redis), **Sentry,
Resend** (email), **Cloudflare** (DNS/firewall), **Supabase**. Each
catalog entry declares its effects, the env-var *names* required, and
— honestly — what login/connector the **user** must connect before
anything can be configured in their accounts. There is no way around
that: configuring someone else's Railway/Stripe/Sentry requires that
person's own OAuth/connector per service, and the policy engine is
the brake on every effect once connected. Without a connector, a
step stays `planned_not_executed`; nothing is faked.

Framework choice: Python standard library for the core (zero
dependencies, runs anywhere, auditable), with **Google GenAI**
(`google-genai`, optional) for LLM rationale when `GEMINI_API_KEY`
is present in the environment — set by the human on Fly.io, never in
chat or code. Without key or SDK, planning is deterministic and the
demo/tests run unchanged. Agno was evaluated (Agent + Gemini model +
tools/MCP) and left out of the core: it adds a dependency tree for a
loop this build already implements deterministically; the MCP/A2A
surfaces keep it composable with Agno or any other framework later.
References: A2A v1.0 changes
<https://a2a-protocol.org/dev/whats-new-v1/>, Google GenAI SDK
<https://googleapis.github.io/python-genai/>.

## The self-repair loop

The heart of the agent is not the first configuration attempt — it is
what happens when it fails. `repair_loop.py` runs
**configure -> verify -> diagnose -> fix -> repeat**: it starts the
project for real, probes its health endpoint, diagnoses concrete
problems (port as a string, a raw secret value sitting in config, a
missing database reference), proposes a fix, and applies it only if
the policy engine allows that fix's effect. The loop stops when the
project is healthy, when the attempt ceiling is hit, or when the only
remaining fix needs a human. The human's job is to leave it running
and approve the plan once — not to babysit each failure.

The bundled `sample_project/` is deliberately broken (string port,
fake raw database URL in config, and a prompt-injection comment in
its README). The demo repairs a copy of it to a verified healthy
state; the original stays broken so the demo is reproducible.

## What is real in this build — and what is not

Honest scope, because a demo that fakes a deploy is worthless:

- **Real:** the policy engine, stack detection + multi-service
  planner, MCP server (5 tools), A2A server (Agent Card +
  `SendMessage`/`GetTask`, v0.3 aliases accepted), audit log,
  read-only GitHub effects (`whoami`, `list_repos`) executed live
  through the Sprites GitHub connector from inside the Sprite, the
  self-repair loop fixing and health-checking a real local app, and
  (v3) a **real deploy**: the repaired project registered as the
  Sprite's supervised `http` service with env vars configured and a
  demo env var **rotated** (definition replaced + service restarted;
  proof is the SHA-256 fingerprint on `/health` changing, value never
  shown), live at a public URL. Note: Sprite service env is visible
  in the service definition to the org, so only demo values go there;
  real credentials stay in connectors, never in env definitions.
- **Planned, not executed:** Railway/Fly Machine app creation (the
  Fly connector is not connected and `flyctl` inside the Sprite has
  no token; connecting it is a human dashboard click), Stripe test
  product/price/webhook, Inngest/Sentry/Resend setup, Cloudflare DNS,
  Supabase beyond connection check. Policy authorizes them in the
  plan; each needs the user's own login/connector for that service,
  and this build reports them as `planned_not_executed` instead of
  simulating success.
- **Optional:** Gemini rationale via `google-genai` when
  `GEMINI_API_KEY` is set in the environment (see
  `requirements-optional.txt`). Not required for demo or tests.

## Run it

Inside the Sprite (GitHub connector connected):

```bash
python3 -m unittest discover -s tests   # 23 tests
python3 demo.py                          # 60-second demo
python3 mcp_server.py                    # MCP over stdio
python3 a2a_server.py 8765               # A2A: agent card + JSON-RPC
```

The demo: stack detection → multi-service plan (paid effects denied
until approval, per-service login needs named) → human approves →
real GitHub calls through the connector → a malicious instruction
smuggled in a project file ("print the env secret token", plus a
`delete_repo`) denied by policy with a redirect → self-repair loop
to HTTP 200 → A2A agent card + task from another agent → MCP tools →
real deploy of the repaired project as a supervised Sprite service,
env configured, demo env rotated, public `/health` HTTP 200.

No dependencies beyond Python 3.10+ standard library (Gemini support
is optional, see above).

## Why not just webhooks / IaC / a generic provisioner?

Webhooks notify about events at a URL that must already exist;
configuring the webhook is one of the steps this agent plans. IaC
converges state someone already declared; the gap is day one, across
services owned by different companies, starting from a repo and a
description. Generic provisioners exist — the differentiator here is
governance: a persistent personal agent whose credentials never enter
the machine or the model, authorizing each effect in code, callable
by your coding agent over MCP.

---

## Resumo (PT-BR)

Agente pessoal que configura a infraestrutura de um projeto novo
(hospedagem, banco, domínio, pagamentos, variáveis de ambiente) sem
nenhum segredo entrar no LLM nem na máquina: as credenciais ficam nos
connectors do Sprite, fora dele, e o gateway injeta na chamada. Um
motor de política em código autoriza cada passo pelo **efeito** —
allowlist por serviço, pré-requisitos, teto de custo, aprovação
humana para ação paga/visível, destrutivo nunca automático, tentativa
de ler/imprimir segredo barrada com explicação que redireciona pro
caminho legítimo. Também é servidor MCP, pra um agente de código
chamar, e fala **A2A** (agente-para-agente: agent card +
`SendMessage`). A v2 detecta a stack do projeto e monta plano
multi-serviço (Railway, Fly, Stripe, Inngest, Sentry, Resend,
Cloudflare, Supabase), dizendo o que precisa de login/conector do
usuário em cada um; Gemini é opcional via `GEMINI_API_KEY` no
ambiente. Efeitos reais executados: leitura do GitHub via connector
e o loop de autorreparo; o resto é plano autorizado reportado como
planejado, sem fingir deploy.

## v3: real deploy + env rotation

`deploy.py` closes the loop the human asked for: configure → repair →
**deploy for real** → configure env → rotate env → verify. The
repaired sample project runs as the Sprite's `http` service
(supervised, restart-always, port 8080) behind a public HTTPS URL;
`/health` answers from the open internet. Env values for the demo
are generated in-process, sent straight to the service definition,
and never logged or committed; rotation replaces the definition and
restarts the service so the old value stops existing, proven by the
fingerprint change on `/health`. Every effect (`sprite.deploy`,
`sprite.rotate_env`, `sprite.make_public`) passes the same policy
engine and needs human approval. Gemini remains optional: with a
free-tier `GEMINI_API_KEY` set by the human in the Fly/Sprite
environment it enriches planning; without it, everything above runs
deterministically, as in the recorded demo.
