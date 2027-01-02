# Connecting your accounts

Credentials stay in Sprites connectors, outside the Sprite. The
agent calls each service through its connector; the key never
enters the Sprite, the code, or the LLM. Connect each account
once. The agent never creates an account in your name and never
logs in with your password.

Paste keys **only** on the Fly connector screen. Never in chat,
code, or GitHub.

## Steps (same for every account)

1. Open [fly.io](https://fly.io) and log in.
2. Open your organization.
3. Click **Sprites**, then **Connectors**, then **Add connector**.
4. Pick the service from the list. There are 149 ready-made
   connectors (checked 2027-01-02); nothing to download or
   install. Full list: [connectors.md](connectors.md).
5. Paste the service's key on that screen, or click
   **Authorize** on the service's own screen.
6. On **Access configuration**, choose who can use this
   connection. Allow the `hackmas-configurador` Sprite:
   **Allow all sprites** works, or restrict it with the
   `hackmas-` name prefix / select only that Sprite if the
   screen offers it. Without this access, the connector shows
   as connected but the agent cannot use it.
7. The service now shows as connected in the list. The agent
   can use it through the connector, inside policy.

## Where to get each key

- **GitHub** — no key. Pick GitHub, click **Authorize** on
  GitHub's screen. Already connected here.
- **Google Gemini** — required, it is the brain. Free key:
  [aistudio.google.com/apikey](https://aistudio.google.com/apikey).
  Paste it on the Fly screen. Direct link:
  [Connect Gemini](https://fly.io/dashboard/yan-mayck/sprites/connectors/new?type=gemini&sprite=hackmas-configurador).
  Without it the agent refuses to run.
- **Fly.io Machines API** — the flow on the real screen:
  1. **Add connector** → pick **Fly.io Machines API**. The screen
     says the connector gives your Sprite access to the official
     Machines API, with token scope options.
  2. Choose the scope: **read-only**, or **read/write** (full
     Machines API). Deploying needs **read/write**.
  3. Click **Generate token**.
  4. Fill the connection: name (e.g. `Fly.io Machines`),
     description, base URL `https://api.machines.dev`, and the
     access token the screen generated. The token stays on that
     screen/connector — never in chat, code, or GitHub.
  5. Set the test URL to the org's apps endpoint
     (`https://api.machines.dev/v1/apps?org_slug=<your-org>`)
     and click **Test connection**. It must pass.
  6. On **Access configuration**, allow the Sprite
     (**Allow all sprites**, or restrict to
     `hackmas-configurador` / the `hackmas-` prefix).
  Connected and allowed, the agent can call the Machines API
  through the connector. Read-only listing (`fly.list_apps`) is
  wired and verified; creating apps/Machines and deploying to
  them is still reported `planned_not_executed` until that
  executor is built and proven — connecting the token alone does
  not fake a deploy.
- **Supabase** — Project URL + secret key from project
  Settings → API Keys. That key bypasses RLS and reaches the
  database REST API only; it does not create projects.
- **Stripe** — test secret key from Developers → API keys.
  Live keys stay with the human.
- **Sentry** — auth token from Settings → Auth Tokens.
- **Resend** — API key from the API Keys page.
- **Cloudflare** — scoped API token from My Profile → API
  Tokens (DNS edit for your zone only).
- **Railway / Inngest** — not in the ready-made list (checked
  2027-01-02). Pick **Custom API** in the list and enter the
  base URL + token: Railway token from Account Settings →
  Tokens; Inngest keys from the app's Manage page.
- **Any other service** — pick **Custom API** or **Custom MCP**
  in the list and enter the base URL + key. See also
  [plugins.md](plugins.md).

Not connected yet: the agent plans that service but cannot
configure your account. Those steps return
`planned_not_executed`, naming the login that unlocks them.

## Run it after connecting

```bash
cd /home/sprite/hackmas-configurador
python3 demo.py --approved
```

Then open <https://hackmas-configurador-bht6o.sprites.app/health>
and expect `{"status": "ok", ...}`.
