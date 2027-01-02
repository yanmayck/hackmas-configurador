# Connecting your accounts (step by step)

**The one rule first:** the agent **never creates an account in
your name and never logs in with your password**. You log in once,
yourself, on each service's official screen, and connect it. After
that the agent acts through the Sprites connector gateway — the
credential stays outside the Sprite and outside the LLM, and the
policy engine authorizes every effect. A key is pasted **only** on
the official Fly/service screen: never in chat, never in code,
never in a repo.

Connector setup URLs follow one pattern (replace `<your-org>` and
`<sprite-name>`):

```
https://fly.io/dashboard/<your-org>/sprites/connectors/new?type=<service>&sprite=<sprite-name>
```

## GitHub — `type=github`

Open the setup URL, sign in to GitHub, authorize. No key to copy;
OAuth consent. Without it the agent cannot read/write your repos.
With it: real read-only effects today (`whoami`, `list_repos`),
executed through the gateway with no credential on the Sprite.

## Google Gemini — `type=gemini` (the brain, required)

Get a free key at <https://aistudio.google.com/apikey>, open the
setup URL, paste the key **on that Fly screen**, connect. Without
it the agent refuses to run — there is no deterministic fallback
brain and no fake intelligence, by design. Fallback if you prefer
env: `GEMINI_API_KEY` in the Sprite environment + the
`google-genai` SDK (`requirements.txt`). The connector is the
preferred path because the key never enters the machine.

## Fly.io — `type=fly`

You already own the org running this Sprite; connecting the Fly
connector is one dashboard click. Without it: deploy as a
supervised Sprite service works (real, public URL); creating
separate Machines/apps stays `planned_not_executed`.

## Supabase — `type=supabase`

Log in at supabase.com, open your project, copy the Project URL +
secret key from Settings > API Keys, paste them only on the Fly
connector screen. Warning: that key bypasses Row Level Security
and reaches the database REST API (tables/views/RPCs) only — it
does not create projects, and Auth/Storage/Realtime are excluded.
Executor: planned.

## Railway / Stripe / Inngest / Sentry / Resend / Cloudflare — `type=custom_api`

Same dance for each: log in on the service's own site, create the
credential there, connect it as a custom connector on the Fly
screen. Where each credential lives:

- **Railway:** Account Settings > Tokens (API token).
- **Stripe:** Developers > API keys — **test** secret key first;
  live keys and KYB/identity verification are yours, never the
  agent's.
- **Inngest:** your app's Manage page (event + signing keys).
  Inngest is in the catalog because it replaces running your own
  Redis for event jobs.
- **Sentry:** Settings > Auth Tokens, plus the project DSN under
  project Settings > Client Keys.
- **Resend:** API Keys page; verifying your domain needs DNS
  records only you can add.
- **Cloudflare:** My Profile > API Tokens — create a **scoped**
  token (DNS edit for your zone only). Buying a domain is always
  yours.

Without the connection the agent can plan that service's effects
and env-var names, but cannot configure your account; steps report
`planned_not_executed`, naming the login that would unlock them.
Executors for these are planned, honestly labelled in the catalog
(`tools.py: CATALOG` carries login method, official docs/setup
URLs, where to get the credential, and real-vs-planned status per
service; the `research_service` tool returns it).

## Adding a service that is not in the catalog

See [plugins.md](plugins.md): the agent researches the official
docs and proposes a declarative plugin draft with generated tests.
Drafts never execute; a human approves with green tests; policy
still gates every effect. No official docs, no invented API — the
gap is recorded and an update task is filed instead.
