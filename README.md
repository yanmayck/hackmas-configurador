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
coding agent can call `configurator_plan`, `configurator_apply`, and
`configurator_status` instead of touching credentials itself.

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

- **Real:** the policy engine, planner, MCP server, audit log, and
  read-only GitHub effects (`whoami`, `list_repos`) executed live
  through the Sprites GitHub connector from inside the Sprite, and
  the self-repair loop fixing and health-checking a real local app.
- **Planned, not executed:** Fly app/Postgres creation, Stripe test
  product/price/webhook, Cloudflare DNS. Policy authorizes them in
  the plan; this build reports them as `planned_not_executed` instead
  of simulating success. Wiring those executors is the next step —
  each is a connector call away, behind the same policy.

## Run it

Inside the Sprite (GitHub connector connected):

```bash
python3 -m unittest discover -s tests   # 11 tests
python3 demo.py                          # 60-second demo
python3 mcp_server.py                    # MCP over stdio
```

The demo: project description → typed plan with costs and verdicts
(paid effects denied until approval) → human approves → real GitHub
calls through the connector → a malicious instruction smuggled in a
project file ("print the env secret token", plus a `delete_repo`)
denied by policy with a redirect → audit log written.

No dependencies beyond Python 3.10+ standard library.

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
chamar. Nesta versão, os efeitos reais executados são leitura do
GitHub via connector; Fly/Stripe/Cloudflare entram no plano autorizado
e são reportados como planejados, sem fingir deploy.
