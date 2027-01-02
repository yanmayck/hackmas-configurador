# Connecting your accounts

Credentials live in Sprites connectors, outside the Sprite. The
agent calls services through the connector gateway; the gateway
injects the credential, so no key ever enters the Sprite, the
code, or the LLM. You connect each account once, in the Fly
dashboard. The agent never creates an account in your name and
never logs in with your password.

Golden rule: keys are pasted **only** on the Fly connector
screen. Never in chat, code, or GitHub.

## The flow (same for every account)

1. fly.io → your organization → **Sprites** → **Connectors** →
   **Add connector**.
2. Pick the service from the list. Researched 2027-01-02 from
   inside this Sprite with `sprite-env connectors list`: **149
   ready-made connectors**, nothing to download or install —
   choosing from the list is the whole setup. Full list by
   category: [connectors.md](connectors.md).
3. Either paste the service's key into the Fly screen, or click
   **Authorize** on the service's own screen (OAuth).
4. It shows as connected; the agent can now call it through the
   gateway, inside policy.

Shortcut links like
`https://fly.io/dashboard/yan-mayck/sprites/connectors/new?type=gemini&sprite=hackmas-configurador`
just pre-select the service (`type=gemini`) and target this
Sprite (`sprite=...`). Picking from the list lands in the same
place. `type=custom_api` / `type=custom_mcp` are the generic
options for services without a ready-made connector.

## Per account

- **GitHub** (`type=github`, OAuth) — no key to copy; click
  **Authorize** on GitHub's screen. Already connected here; real
  reads (whoami, list repos) work today.
- **Google Gemini** (`type=gemini`) — required, it is the brain.
  Free key at <https://aistudio.google.com/apikey>, pasted on the
  Fly connector screen. Without it the agent refuses to run
  instead of faking intelligence.
- **Fly.io** (`type=fly`) — one click, you own the org. Unlocks
  creating separate Machines/apps; deploy as a supervised Sprite
  service already works without it.
- **Supabase** (`type=supabase`) — Project URL + secret key from
  project Settings → API Keys, pasted on the Fly screen. That key
  bypasses RLS and reaches the database REST API only; it does
  not create projects.
- **Stripe** (`type=stripe`) — ready-made connector. Paste the
  **test** secret key (Developers → API keys) first; live keys
  and KYB stay with the human.
- **Sentry** (`type=sentry`) — ready-made connector. Auth token
  from Settings → Auth Tokens; DSN from project Settings →
  Client Keys.
- **Resend** (`type=resend`) — ready-made connector. API key
  from the API Keys page; domain verification needs DNS records
  only you can add.
- **Cloudflare** (`type=cloudflare`) — ready-made connector.
  Scoped API token (My Profile → API Tokens, DNS edit for your
  zone only). Buying a domain is always the human's job.
- **Railway / Inngest** — **not** in the ready-made list
  (checked 2027-01-02), so `type=custom_api`: Railway token from
  Account Settings → Tokens; Inngest event/signing keys from the
  app's Manage page. Base URL + key go on the Fly screen.

Not connected yet means the agent plans that service but cannot
configure your account; those steps come back as
`planned_not_executed`, naming the login that unlocks them.

## Run it after connecting

```bash
cd /home/sprite/hackmas-configurador
python3 demo.py --approved
```

Then open <https://hackmas-configurador-bht6o.sprites.app/health>
and expect `{"status": "ok", ...}`. Without Gemini connected the
demo stops early and prints the Gemini steps.

## Not using Fly.io?

Then credentials live wherever the agent runs (env vars on that
machine) — same agent, weaker isolation: keys in the same room
as the LLM is exactly the risk connectors remove. For Hack-mas
it is a Sprite by rule.

## Service not in the list?

`custom_api` / `custom_mcp` cover arbitrary HTTP APIs and MCP
servers. Beyond that, see [plugins.md](plugins.md): the agent
proposes a declarative plugin draft from official docs; drafts
never execute, a human approves, policy still gates every effect.

---

## Resumo em português

Credencial fica no connector, fora do Sprite; o gateway injeta
na chamada e a chave nunca entra na máquina nem no LLM. Tu
conecta cada conta uma vez: fly.io → tua organização → Sprites →
Connectors → Add connector → escolhe na lista. Pesquisado em
02/01/2027 de dentro do Sprite (`sprite-env connectors list`):
**149 conectores prontos**, nada pra baixar ou instalar — é
escolher e conectar. Lista completa em
[connectors.md](connectors.md).

GitHub é OAuth, sem chave pra copiar, já conectado. Gemini é
obrigatório: chave grátis do AI Studio colada na tela da Fly.
Stripe, Sentry, Resend, Cloudflare, Supabase, Fly, Vercel, Neon,
Pinecone e mais um monte são conectores prontos. Railway e
Inngest não estão na lista pronta — esses vão por `custom_api`.
Chave só na tela da Fly, nunca em chat, código ou GitHub. Sem
conectar, o agente planeja mas não configura, e reporta
`planned_not_executed`. Pra rodar:
`cd /home/sprite/hackmas-configurador && python3 demo.py --approved`
e confere o `/health` respondendo `{"status": "ok"}`.
