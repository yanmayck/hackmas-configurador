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
   connection. Allow your Sprite:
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
  [Connect Gemini](https://fly.io/dashboard/<your-org>/sprites/connectors/new?type=gemini&sprite=<your-sprite>).
  Without it the agent refuses to run.
  Model: default is `gemini-3.5-flash-lite` — a real, stable
  model name (cheap, free tier, no shutdown date announced).
  Do not use `gemini-2.5-flash`: it was discontinued and calls
  to it are rerouted. Bigger options: `gemini-3.8-flash`, or
  `gemini-4-hydrogen`. If quota runs out (HTTP 429/503 after
  retries), the error message says to connect a key with quota
  or change `GEMINI_MODEL` on the service to a model
  with quota left. Before that error, 429/503 retries with
  backoff (honoring Retry-After, clean "retrying in Xs"
  line), then falls back to `gemini-3.1-flash-lite`
  automatically; override with `GEMINI_FALLBACK_MODELS`.
  Never a raw traceback.

  **Choosing the model: `GEMINI_MODEL` env on the service.**
  This is the main path. On a Sprite, environment variables
  live in the service definition -- there is no separate env
  screen in the dashboard, and nothing to set in the
  connectors (connectors only hold the key). You set the
  variable once, when creating or updating the service, and
  it stays there across restarts:

  ```bash
  sprite-env services create <service> --cmd python3 \
      --args demo.py --http-port 8080 \
      --env GEMINI_MODEL=gemini-3.5-flash-lite
  sprite-env services restart <service>
  ```

  `<service>` is the name of the service the agent runs as.
  To swap models later, run the same create command again
  with the new value (e.g.
  `--env GEMINI_MODEL=gemini-3.8-flash`) -- creating over an
  existing service replaces its definition, keeping the same
  public URL -- then restart the service. Keep the other
  `--env` entries your service already has in that command;
  the new definition replaces the old one whole. Check what
  is set with `sprite-env services get <service>`.

  Alternative: `configurator.toml` in the project root, next
  to `agent.py`, already ships in this repo:

  ```toml
  model = "gemini-3.5-flash-lite"
  ```

  Edit that one line to swap models. No secrets in this file:
  the key stays in the connector.

  The handoff manifest can also declare a preferred model
  for one project (`"model": "gemini-3.8-flash"` at the top
  level -- see `examples/sample-manifest.json`).

  Precedence, highest first: `GEMINI_MODEL` environment
  variable on the service, then the manifest `model`, then
  `configurator.toml`, then the built-in default
  `gemini-3.5-flash-lite`.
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
     your Sprite / its name prefix).
  Connected and allowed, the agent can call the Machines API
  through the connector. Read-only listing (`fly.list_apps`) is
  wired and verified; creating apps/Machines and deploying to
  them is still reported `planned_not_executed` until that
  executor is built and proven — connecting the token alone does
  not fake a deploy.
- **Supabase** — use **Custom API** to the **Management API**,
  not the ready-made Supabase Database connector (that one only
  reaches an existing project's database; it cannot create
  projects, so it cannot put anything online). Steps: create an
  access token at supabase.com/dashboard → account → Access
  Tokens; Add connector → Custom API; base URL
  `https://api.supabase.com`; paste the token on that screen;
  Access configuration: allow this Sprite. Then the agent
  creates the project itself, fetches its keys by API and
  injects them into the deploy by reference — you never copy a
  variable by hand.
- **Stripe** — test secret key from Developers → API keys.
  Live keys stay with the human.
- **Sentry** — auth token from Settings → Auth Tokens.
- **Resend** — API key from the API Keys page.
- **Cloudflare** — scoped API token from My Profile → API
  Tokens (DNS edit for your zone only).
- **Vercel / Neon / Upstash** — ready-made connectors. Vercel
  token from Settings → Tokens; Neon API key from Account
  settings → API keys; Upstash Developer API key from the
  console. Paste on the Fly screen, allow this Sprite.
- **Railway** — Custom API, base URL
  `https://backboard.railway.com`, token from Account Settings
  → Tokens.
- **Inngest** — no management API creates apps. Create the app
  once at app.inngest.com, connect its event/signing keys via
  Custom API; the agent injects them by reference.
- **Any other service** — pick **Custom API** or **Custom MCP**
  in the list and enter the base URL + key. See also
  [plugins.md](plugins.md).

Not connected yet: the agent plans that service but cannot
configure your account. Those steps return
`planned_not_executed`, naming the login that unlocks them.

## Run it after connecting

```bash
cd /home/sprite/<your-sprite>
python3 demo.py --approved
```

Then open <https://hackmas-configurador-bht6o.sprites.app/health>
and expect `{"status": "ok", ...}`.
