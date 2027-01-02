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
     description, base URL exactly `https://api.machines.dev`
     (**no `/v1`** — handler paths already start with
     `/v1/apps/...`), and the access token the screen generated.
     The token stays on that screen/connector — never in chat,
     code, or GitHub.
  5. Set the test URL to the org's apps endpoint
     (`https://api.machines.dev/v1/apps?org_slug=<your-org>`)
     and click **Test connection**. It must pass.
  6. On **Access configuration**, allow the Sprite
     (**Allow all sprites**, or restrict to
     your Sprite / its name prefix).
  Connected and allowed, the agent calls the Machines API through
  the connector: read-only `fly.list_apps` is wired and verified,
  and `create_app`, `create_machine`
  (`config.image` + services + env from refs, optional
  `ip_assignments`) and `set_secrets_from_refs`
  (`{"values": {...}}`, only the returned version is kept) are
  wired and mock-tested against the official shapes. An app with
  no machine/IP is **not** reported with a public URL; the URL
  appears only after machine + IP assignment, and a health check
  still has to pass. Until the connector is connected+allowed,
  these steps return `planned_not_executed` — connecting the
  token alone does not fake a deploy.
- **Supabase** — use **Custom API** to the **Management API**,
  not the ready-made Supabase Database connector (that one only
  reaches an existing project's database; it cannot create
  projects, so it cannot put anything online). Steps: create a
  personal access token at supabase.com/dashboard → account →
  Access Tokens, with scopes `projects:write` (create),
  `projects:read` (health/keys) and `database:write`
  (migrations) — or a fine-grained token including
  `organization_projects_create`. Add connector → Custom API;
  base URL **exactly** `https://api.supabase.com/v1` (the `/v1`
  is part of the base; paths like `/projects` append to it);
  paste the token on that screen; Access configuration: allow
  this Sprite. Then the agent creates the project itself
  (`organization_slug` from `GET /organizations` `orgs[].slug`,
  `region_selection` — `organization_id`/`region`/`plan` are
  deprecated and never sent), polls health until
  `ACTIVE_HEALTHY` (bounded), fetches/creates the
  publishable/secret API keys (legacy `anon`/`service_role`
  fallback), keeps the generated db password and `DATABASE_URL`
  in the vault by reference only, applies schema+RLS via
  `POST /projects/{ref}/database/migrations`, and injects env
  by reference — you never copy a variable by hand. If keys do
  not come back, it fails loud instead of reporting `executed`.
- **Stripe** — **test** secret key from Developers → API keys
  (test mode). Live keys stay with the human: the executor
  asserts `livemode=false` on product/price/webhook and aborts
  if Stripe returns `livemode=true`. Creates product, price and
  webhook endpoint (events from the manifest, `Idempotency-Key`
  per call); the webhook signing secret goes to the vault by
  reference, and a webhook error propagates instead of being
  swallowed.
- **Sentry** — auth token from Settings → Auth Tokens with
  scopes `project:write` + `project:read`. The manifest must
  name both `org_slug` and `team_slug` (no default team). The
  agent creates the project under that team and fetches the DSN
  from the **active** client key; no DSN = loud error, never
  `executed` without `SENTRY_DSN`.
- **Resend** — the connected key must be **`full_access`** (a
  `sending_access` key cannot create domains or keys). With it,
  the agent creates the domain (optional `region`), triggers
  `POST /domains/{id}/verify` after DNS records are added, and
  mints a restricted `sending_access` API key (optionally bound
  to the domain) for the app itself, held by reference.
- **Cloudflare** — scoped API token from My Profile → API
  Tokens (Zone → DNS → Edit, your zone only). DNS creation
  validates the **full** record name and non-empty content,
  sends `proxied` only for A/AAAA/CNAME, honors `ttl`, and
  checks the response `success`/`errors` — an HTTP 200 with
  `success=false` is an error.
- **Vercel** — token from Settings → Tokens. Project creation
  accepts `teamId` (query), `framework`, `gitRepository` and
  `environmentVariables` built from vault refs; `set_env` uses
  `POST /v10/projects/{id}/env?upsert=true` and checks the
  `failed` list; `deploy` uses `POST /v13/deployments` with a
  `gitSource` and polls `readyState` to `READY` (bounded) — with
  no git source it honestly returns `planned_not_executed`.
- **Neon** — **personal** API key from Account settings → API
  keys (or an organization key + `org_id` in the manifest; a
  project-scoped key cannot create projects). Creation accepts
  `org_id`/`region_id`/`pg_version`, waits for reported
  `operations` to finish, and fails loud if no `connection_uri`
  comes back.
- **Upstash** — **Custom API**, not the ready-made Redis
  connector (that is one existing database's data plane). Create
  a Developer API key that is **not read-only** (read-only keys
  omit `rest_token`) at console.upstash.com → Developer API.
  Add connector → Custom API, base URL exactly
  `https://api.upstash.com/v2`, auth **HTTP Basic** with your
  account email as username and the Developer API key as
  password, entered only on that screen. The agent creates the
  Redis database (`database_name`/`platform`/`primary_region`/
  `plan: free`/`tls`) and holds the REST URL/token by reference;
  a slug endpoint is expanded to the full `*.upstash.io` host.
- **Railway** — Custom API, base URL exactly
  `https://backboard.railway.com` (handler path
  `/graphql/v2`). Token from Account Settings → Tokens: an
  **account** token, or a **workspace** token with `workspaceId`
  named in the manifest; a project token cannot create
  projects. Wired: `projectCreate`, `serviceCreate`,
  `variableUpsert` — all with GraphQL **variables** (never
  string interpolation), GraphQL `errors[]` surfaced sanitized.
  Deploy is **not wired yet** and returns
  `planned_not_executed`, never faked.
- **Inngest** — **partial management only.** No public
  management API creates apps, environments or keys: create the
  app once at app.inngest.com, connect its event/signing keys
  via Custom API. What the agent does: inject the keys by
  reference into the deploy target, after which the deployed
  app **syncs itself** with Inngest through its serve endpoint
  (`PUT /api/inngest`); listing apps/keys stays a dashboard
  read (Manage page). Creating an app/key is never faked.
- **Any other service** — pick **Custom API** or **Custom MCP**
  in the list and enter the base URL + key. See also
  [plugins.md](plugins.md).

## Gateway/base contract (exact)

Handler paths append verbatim to the connector base. If a
ready-made connector's gateway does not map to the exact base
below, use a Custom API connector configured with that base —
a wrong base (Supabase without `/v1`, Fly with `/v1`) breaks
every call. Payload shapes were audited against the official
source per service (2027-01-02). `executed` is reported only
when the resource exists **and** any promised key/URI/DSN was
fetched into the vault; otherwise `error` (detailed, sanitized)
or `planned_not_executed` (connector/key missing).

| Service | Connector base (exact) | Auth the human connects once | Official source |
|---|---|---|---|
| Supabase | `https://api.supabase.com/v1` | PAT, scopes projects:write/read + database:write, via Custom API | https://supabase.com/docs/reference/api/v1-create-a-project |
| Fly.io | `https://api.machines.dev` (no `/v1`) | Machines API token, read/write, generated on the Fly screen | https://fly.io/docs/machines/api/ |
| Stripe | `https://api.stripe.com/v1` | test secret key (live aborts) | https://docs.stripe.com/api |
| Cloudflare | `https://api.cloudflare.com/client/v4` | scoped token, Zone DNS Edit | https://developers.cloudflare.com/api/ |
| Sentry | `https://sentry.io/api/0` | auth token project:write + project:read; org_slug + team_slug in manifest | https://docs.sentry.io/api/ |
| Resend | `https://api.resend.com` | full_access key (agent mints sending_access) | https://resend.com/docs/api-reference |
| Vercel | `https://api.vercel.com` | account/team token; teamId in manifest for teams | https://vercel.com/docs/rest-api |
| Neon | `https://console.neon.tech/api/v2` | personal key, or org key + org_id | https://api-docs.neon.tech/reference |
| Upstash | `https://api.upstash.com/v2` | HTTP Basic email:Developer-API-key, not read-only, via Custom API | https://upstash.com/docs/devops/developer-api/redis/create_database_global |
| Railway | `https://backboard.railway.com` (`/graphql/v2`) | account token, or workspace token + workspaceId | https://docs.railway.com/reference/public-api |
| Inngest | — (no management base) | app + event/signing keys created once in dashboard | https://www.inngest.com/docs |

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
