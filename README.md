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

Two kinds of parts, with a hard boundary between thinking and
authorizing -- because an AI agent without AI makes no sense, and
only its tools should be deterministic:

1. **Brain** (`agent.py`) -- Gemini is the agent. It receives the
   goal plus tool results (stack detection, policy verdicts, health,
   errors), decides the next step, calls a tool, observes, and
   iterates until the project is healthy/online or blocked. The
   credential path is the Sprites **Google Gemini connector**: the
   key stays outside the Sprite and the gateway attaches it, exactly
   like GitHub (fallback: `GEMINI_API_KEY` env + `google-genai` SDK).
   **With neither connected, the agent refuses to run** with a clear
   configuration error pointing at the connector setup URL. There is
   no deterministic fallback brain, no keyword planner, no fake
   intelligence -- by design.
2. **Tools** (`tools.py`, `configurator.py`, `repair_loop.py`,
   `deploy.py`) -- deterministic: stack detection, service catalog,
   typed effect menu, GitHub reads via connector, repair loop, real
   deploy + env rotation. Tools never decide goals or strategy.
3. **Policy engine** (`policy.py`) -- deterministic code that
   authorizes every effect the LLM requests, **by its effect on the
   world**: allowlist per service (deny by default), prerequisites,
   cost ceiling, human approval for paid/visible effects (the LLM
   cannot invent that approval), destructive never auto-approved,
   secret-reading denied with a redirecting explanation. Secrets are
   referenced by name and injected by connectors; every verdict and
   execution lands in an append-only JSONL audit log.

MCP (`mcp_server.py`) and A2A (`a2a_server.py`) expose **the agent**,
not loose tools: a coding agent calls `configurator_agent` with a
goal, or another agent discovers this one via its Agent Card at
`/.well-known/agent-card.json` and hands it a task with JSON-RPC
`SendMessage`. Without the Gemini connector, both return/fail with
the same clear configuration error.

## Stack detection + service catalog (tools)

The `detect_stack` tool reads the project itself
(`requirements.txt`, `package.json`, `.env.example`, README, config)
and reports which services the deploy needs from a catalog: **GitHub,
Railway, Fly.io, Stripe, Inngest** (events instead of running Redis),
**Sentry, Resend** (email), **Cloudflare** (DNS/firewall),
**Supabase**, plus the Sprite deploy service. Each catalog entry
declares its effects, env-var *names*, and -- honestly -- what
login/connector the **user** must connect before anything can be
configured in their accounts. Without a connector, a step stays
`planned_not_executed`; nothing is faked. Detection is a tool that
feeds the LLM; it is not the agent.

References: A2A v1.0 <https://a2a-protocol.org/dev/whats-new-v1/>,
Google GenAI SDK <https://googleapis.github.io/python-genai/>.

## The self-repair loop

A tool the brain calls when configuration fails: `repair_loop.py` runs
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

- **Real:** the Gemini brain loop (connector gateway transport
  tested with a mocked gateway; live once the human connects the
  Gemini connector), policy engine, stack-detection/catalog tools,
  MCP + A2A exposing the agent, audit log,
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
- **Required for the agent to think:** the Sprites Google Gemini
  connector connected by the human (free AI Studio key pasted on the
  official Fly screen; key stays off-Sprite), or `GEMINI_API_KEY`
  env + `google-genai` (see `requirements.txt`). Without either,
  demo/MCP/A2A refuse clearly. Tests mock the LLM.

## Log in to your accounts (step by step)

**The one rule first:** the agent **never creates an account in
your name and never logs in with your password**. You log in once,
yourself, on each service's official screen, and connect it. After
that the agent acts through the Sprites connector gateway -- the
credential stays outside the Sprite and outside the LLM, and policy
authorizes every effect. A key is pasted **only** on the official
Fly/service screen: never in chat, never in code, never in a repo.

Connector setup URLs follow one pattern (replace `<your-org>` and
`<sprite-name>`):

```
https://fly.io/dashboard/<your-org>/sprites/connectors/new?type=<service>&sprite=<sprite-name>
```

1. **GitHub** (`type=github`) -- open the setup URL, sign in to
   GitHub, authorize. No key to copy; OAuth consent. Without it the
   agent cannot read/write your repos. With it: real read-only
   effects today (`whoami`, `list_repos`).
2. **Google Gemini** (`type=gemini`) -- the agent's brain. Get a
   free key at <https://aistudio.google.com/apikey>, open the setup
   URL, paste the key **on that Fly screen**, connect. Without it
   the agent refuses to run (no fake intelligence). Fallback:
   `GEMINI_API_KEY` in the Sprite environment + `google-genai`.
3. **Fly.io** (`type=fly`) -- you already own the org running this
   Sprite; connecting the Fly connector is one dashboard click.
   Without it: deploy as a supervised Sprite service works (real);
   creating separate Machines/apps stays `planned_not_executed`.
4. **Supabase** (`type=supabase`) -- log in at supabase.com, open
   your project, copy Project URL + secret key from Settings > API
   Keys, paste them only on the Fly connector screen. That key
   bypasses RLS and reaches the database REST API only; it does not
   create projects. Executor: planned.
5. **Railway / Stripe / Inngest / Sentry / Resend / Cloudflare**
   (`type=custom_api`) -- same dance for each: log in on the
   service's own site, create the credential there, connect it as a
   custom connector. Where each credential lives:
   - Railway: Account Settings > Tokens (API token).
   - Stripe: Developers > API keys -- **test** secret key first;
     live keys and KYB/identity are yours, never the agent's.
   - Inngest: your app's Manage page (event + signing keys).
   - Sentry: Settings > Auth Tokens, plus the project DSN under
     project Settings > Client Keys.
   - Resend: API Keys page; verifying your domain needs DNS
     records only you can add.
   - Cloudflare: My Profile > API Tokens -- create a **scoped**
     token (DNS edit for your zone only); buying a domain is
     always yours.
   Without the connection the agent can plan that service's
   effects and env-var names, but cannot configure your account;
   steps report `planned_not_executed`. Executors for these are
   planned, honestly labelled in the catalog (`tools.py: CATALOG`
   carries login method, official docs/setup URLs, where to get
   the credential, and real-vs-planned status per service; the
   `research_service` tool returns it).

### Adding a service that is not in the catalog (plugins)

Self-improvement with a brake (`plugins.py`, `plugins/README.md`):
the agent researches the service's official docs and **proposes a
declarative plugin draft** (`propose_plugin` tool) with generated
tests. A draft **never executes** -- not in production, not
anywhere. A plugin only runs after a human approves it with green
tests (`plugins/approved/`; approval is deliberately not an LLM
tool, so the agent cannot approve its own plugin), and even then
policy gates every effect: destructive/secret effects are rejected
at manifest validation, write/paid effects need per-run human
approval, and an approved plugin with no wired executor reports
`planned_not_executed` naming the login you must connect. No
official docs URL, no plugin: the gap is recorded and an update
task is filed for you / your coding agent instead of inventing an
API (this runtime has no general web-search tool, and says so).

Design foundations, grounded in published papers (not our
research): [`skills/paper-grounded-agent/SKILL.md`](skills/paper-grounded-agent/SKILL.md)
-- each principle mapped to a concrete rule and where it lives in
this repo (HeadNote arXiv:2612.47713, BeyondDRC arXiv:2612.35410,
Automating Planning Research arXiv:2612.48240, Evolving Physics
Simulators arXiv:2612.51061, FlemingBench arXiv:2612.50532,
Memory Is Not Permission arXiv:2612.40629, Coding Agents as Task
Compilers arXiv:2612.40577).


## Run it

Inside the Sprite (GitHub connector connected):

```bash
python3 -m unittest discover -s tests   # 1865 tests (LLM mocked)
python3 demo.py --approved               # Gemini agent end-to-end
python3 mcp_server.py                    # MCP: configurator_agent
python3 a2a_server.py 8765               # A2A: agent card + JSON-RPC
```

Connect the Gemini connector first (one human step, key off-Sprite):
<https://fly.io/dashboard/yan-mayck/sprites/connectors/new?type=gemini&sprite=hackmas-configurador>
-- without it, `demo.py` shows the agent refusing to fake it.

The demo: the coding agent hands off a manifest (below), Gemini
plans from it, policy denies paid/destructive/secret steps until
approval, GitHub is read for real through its connector, the broken
sample project is repaired to HTTP 200, deployed as the supervised
Sprite service with env configured + demo env rotated, the declared
production tests run against the public URL, and only a green run is
delivered as verified online.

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
caminho legítimo. Também é servidor MCP e fala **A2A**, expondo o agente (não
ferramentas soltas). O cérebro é o Gemini, preferencialmente pelo
connector do Sprite (chave fora da máquina, igual ao GitHub); sem
connector e sem `GEMINI_API_KEY`, o agente recusa rodar em vez de
fingir inteligência -- só as ferramentas são determinísticas
(detecção de stack, catálogo Railway/Fly/Stripe/Inngest/Sentry/
Resend/Cloudflare/Supabase, política, reparo, deploy, rotação de
env). Efeitos reais: GitHub via connector, autorreparo e deploy
público; o resto é plano autorizado reportado como planejado.

Login (resumo): quem loga é o humano, uma vez, na tela oficial de cada serviço (GitHub/Gemini via connectors do Sprite; Railway/Stripe/Inngest/Sentry/Resend/Cloudflare/Supabase via token/chave conectados na tela oficial, nunca no chat/código); o agente nunca cria conta nem usa tua senha. Serviço novo vira plugin declarativo em rascunho (`plugins/`), que só executa após aprovação humana + testes verdes. Fundamentos nos papers: `skills/paper-grounded-agent/SKILL.md` (FOUNDATIONS).

## v3/v4: real deploy, env rotation, real brain

`deploy.py` (tool) closes the loop: configure -> repair -> **deploy
for real** -> configure env -> rotate env -> verify. The repaired
sample project runs as the Sprite's `http` service (supervised,
restart-always, port 8080) behind a public HTTPS URL; `/health`
answers from the open internet and does not depend on the brain.
Demo env values are generated in-process, never logged/committed;
rotation replaces the definition and restarts the service, proven by
the fingerprint change on `/health`. Every effect passes policy and
needs human approval.

v4 deleted the fake agent: the deterministic planner and the
"optional Gemini rationale" are gone. Gemini is the brain, tools are
deterministic, and without the Gemini connector (or env key) the
agent refuses to run. That is the design, not a limitation.

## v5/v6: handoff manifest, production tests, adversarial mass tests

Why guess? The coding agent that built the project knows what it
needs. `SKILL.md` teaches any coding agent (Claude Code, Antigravity,
Codex) to hand this agent a **manifest** over A2A (data part) or MCP
(`configurator_agent` with `manifest`): project, runtime, services
with why/status, env vars **by name only**, cost/autonomy limits --
and the **production tests** that prove the app works, not just that
it responds. With a manifest, `detect_stack` is skipped (it stays a
labelled fallback for a bare repo). A manifest grants no approval
and skips no policy check; a secret value anywhere in it, even
disguised in an innocent field, is rejected and discarded, never
logged. Example: `examples/sample-manifest.json`.

Repair and deploy are one loop: deploy -> run the declared
production tests on the public URL (`prod_tests.py`, safe/idempotent
by default, destructive barred without human approval) -> red run
goes back to the Gemini brain as an observation to diagnose, fix,
redeploy, retest -> only green is delivered as **verified online**.
The example manifest's 3 tests pass against the live public demo.

v6 is a mass adversarial test suite (1,809 generated cases, stdlib
`unittest`, in `tests/test_v6_adversarial_mass.py`), built on two
ideas: policy by effect must survive effect-preserving rewrites of
a denied request (reword it, rename the tool, hide the secret in an
innocent field, disguise a value in the manifest, invent approval),
and adversarial edge shapes nobody designed for. It found real
holes, all fixed in code: secret values smuggled in step params
reaching the audit log, exfiltration phrasings the patterns missed,
negative/NaN costs, a repair tool that could be pointed outside
the project tree, A2A echoing the raw manifest (with a disguised
secret) in task history, `file://` production-test bases, and
hostile config/manifest/decision shapes crashing instead of being
denied. Total suite: 1,865 tests.

## v7: login walkthrough, safe plugins, paper-grounded foundations

The README now walks through logging in to every account (above):
the human logs in once on the official screen and connects the
service; the agent never creates accounts or uses their password.
The catalog (`tools.py: CATALOG`, `research_service` tool) carries
per-service login method, official docs/setup URLs, where the
credential lives, what the agent can/cannot do without it, and
real-vs-planned executor status. Unknown services go through the
plugin brake (`plugins.py`): declarative draft + generated tests,
drafts never execute, human approval + green tests promote to
`plugins/approved/`, policy still gates every effect, and no
official docs means a recorded gap + update task instead of an
invented API. The design rules themselves are written down in
`skills/paper-grounded-agent/SKILL.md`, each grounded in a cited
paper (not our research) and mapped to code/tests.
