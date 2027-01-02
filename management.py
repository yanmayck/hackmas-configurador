"""Management-API executors: create/configure, not just use.

Thesis (owner, 2027-01-02): putting a project online needs the APIs
that CREATE and CONFIGURE -- Supabase Management API creates the
project and returns its keys, Fly Machines creates the app, Stripe
creates product/price/webhook. A connector that only uses an
already-created resource (e.g. Fly's ready-made Supabase *database*
connector) cannot put anything online.

Every executor here talks through a Sprites connector gateway: the
management token/key lives in the connector, outside the Sprite;
this code sends no credential. Values returned by an API (project
keys, DSNs, webhook secrets) go into an in-process vault and are
only ever exposed as env-var REFERENCES with a SHA-256 fingerprint
-- never printed, logged, audited or returned to the LLM.

Gateway contract (audited against each service's official docs,
2027-01-02): each spec's ``gateway_base_url`` is the EXACT base the
connector must map to; handler paths are appended to it verbatim.
If a ready-made connector's gateway does not map to that base, use
a Custom API connector configured with that exact base instead --
a wrong base (e.g. Supabase without ``/v1``, Fly with ``/v1``)
breaks every call. ``official_source`` is the official doc page
the payload shapes were checked against.

If the management connector is not connected/allowed for this
Sprite, the result is planned_not_executed naming the exact human
step (connect once on the official screen). Nothing is faked:
``executed`` is only returned when the resource was created AND,
where the action promises a key/URI/DSN, that value was actually
fetched into the vault. Missing keys fail loud as ``error``.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets as _secrets
import shutil
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

# service -> management API truth. gateway_base_url is the exact
# connector base; handler paths append to it verbatim.
MANAGEMENT: dict[str, dict] = {
    "supabase": {
        "api": "Supabase Management API",
        "gateway_base_url": "https://api.supabase.com/v1",
        "connector_query": "api.supabase.com",
        "connector_kind": "custom_api (NOT the ready-made Supabase "
                          "Database connector: that only reaches an "
                          "existing project's database and cannot "
                          "create projects)",
        "human_once": "supabase.com/dashboard > account > Access "
                      "Tokens > create a personal access token "
                      "(PAT) with scopes projects:write (create "
                      "project), projects:read (health/keys) and "
                      "database:write (migrations) -- or a "
                      "fine-grained token including "
                      "organization_projects_create; Fly > "
                      "Sprites > Connectors > Add connector > "
                      "Custom API, base URL exactly "
                      "https://api.supabase.com/v1 (the /v1 is "
                      "part of the base; handler paths like "
                      "/projects append to it), paste the token "
                      "on that screen, Access configuration: "
                      "Allow all sprites (or this Sprite)",
        "creates": ["organization lookup (slug)", "project "
                    "(organization_slug + region_selection)",
                    "project API keys fetched/created by API "
                    "(publishable/secret, legacy anon/"
                    "service_role fallback)", "database "
                    "migration (schema + RLS)"],
        "env_refs": ["SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY",
                     "SUPABASE_SECRET_KEY", "SUPABASE_ANON_KEY",
                     "SUPABASE_SERVICE_ROLE_KEY",
                     "SUPABASE_DB_PASSWORD", "DATABASE_URL"],
        "docs_url": "https://supabase.com/docs/reference/api",
        "official_source":
            "https://supabase.com/docs/reference/api/"
            "v1-create-a-project",
    },
    "fly": {
        "api": "Fly.io Machines API",
        "gateway_base_url": "https://api.machines.dev",
        "connector_query": "api.machines.dev",
        "connector_kind": "Fly.io Machines API connector",
        "human_once": "Add connector > Fly.io Machines API > scope "
                      "read/write > Generate token > name, base "
                      "URL exactly https://api.machines.dev "
                      "(NO /v1 in the base: handler paths already "
                      "start with /v1/apps/...), generated token "
                      "on the Fly screen > Test connection > "
                      "Access configuration: Allow all sprites "
                      "(or this Sprite)",
        "creates": ["app", "machine (config.image + services + "
                    "env from refs)", "app secrets from env refs "
                    "({\"values\": {...}})", "IP assignment "
                    "(optional, only then is a public URL "
                    "reported)"],
        "env_refs": ["DATABASE_URL", "PORT"],
        "docs_url": "https://fly.io/docs/machines/api/",
        "official_source": "https://fly.io/docs/machines/api/",
    },
    "stripe": {
        "api": "Stripe API (test mode)",
        "gateway_base_url": "https://api.stripe.com/v1",
        "connector_query": "stripe",
        "connector_kind": "ready-made Stripe connector (gateway "
                          "must map to https://api.stripe.com/v1; "
                          "otherwise Custom API with that base)",
        "human_once": "dashboard.stripe.com > Developers > API "
                      "keys (TEST mode) > paste the test secret "
                      "key (sk_test_...) on the Fly Stripe "
                      "connector screen > Access configuration: "
                      "allow this Sprite. Live keys stay with "
                      "the human: the executor aborts if any "
                      "created object reports livemode=true",
        "creates": ["product (test)", "price (test)", "webhook "
                    "endpoint (test, secret fetched by API)"],
        "env_refs": ["STRIPE_SECRET_KEY", "STRIPE_WEBHOOK_SECRET",
                     "STRIPE_PRICE_ID"],
        "docs_url": "https://docs.stripe.com/api",
        "official_source": "https://docs.stripe.com/api",
    },
    "cloudflare": {
        "api": "Cloudflare API",
        "gateway_base_url": "https://api.cloudflare.com/client/v4",
        "connector_query": "cloudflare",
        "connector_kind": "ready-made Cloudflare connector "
                          "(gateway must map to "
                          "https://api.cloudflare.com/client/v4; "
                          "otherwise Custom API with that base)",
        "human_once": "dash.cloudflare.com > My Profile > API "
                      "Tokens > scoped token (Zone > DNS > Edit, "
                      "only your zone) > paste on the Fly "
                      "Cloudflare connector screen > allow this "
                      "Sprite",
        "creates": ["DNS record (full record name + content "
                    "validated; proxied only for A/AAAA/CNAME)"],
        "env_refs": [],
        "docs_url": "https://developers.cloudflare.com/api/",
        "official_source": "https://developers.cloudflare.com/api/",
    },
    "sentry": {
        "api": "Sentry API",
        "gateway_base_url": "https://sentry.io/api/0",
        "connector_query": "sentry",
        "connector_kind": "ready-made Sentry connector (gateway "
                          "must map to https://sentry.io/api/0; "
                          "otherwise Custom API with that base)",
        "human_once": "sentry.io > Settings > Auth Tokens > "
                      "create token with scopes project:write "
                      "(create project) + project:read (fetch "
                      "DSN keys) > paste on the Fly Sentry "
                      "connector screen > allow this Sprite. "
                      "The manifest must name org_slug AND "
                      "team_slug (the team the project is "
                      "created under); there is no default team",
        "creates": ["project (under org_slug/team_slug)", "DSN "
                    "fetched by API (active key only)"],
        "env_refs": ["SENTRY_DSN"],
        "docs_url": "https://docs.sentry.io/api/",
        "official_source": "https://docs.sentry.io/api/",
    },
    "resend": {
        "api": "Resend API",
        "gateway_base_url": "https://api.resend.com",
        "connector_query": "resend",
        "connector_kind": "ready-made Resend connector (gateway "
                          "must map to https://api.resend.com; "
                          "otherwise Custom API with that base)",
        "human_once": "resend.com > API Keys > create a "
                      "FULL_ACCESS key (a sending_access key "
                      "cannot create domains or other keys, so "
                      "management needs full_access) > paste on "
                      "the Fly Resend connector screen > allow "
                      "this Sprite. The agent then creates a "
                      "restricted sending_access key for the app "
                      "itself; domain DNS records stay a "
                      "separate, policy-gated DNS effect",
        "creates": ["domain", "domain verification trigger",
                    "restricted sending_access API key (fetched "
                    "by API into the vault)"],
        "env_refs": ["RESEND_API_KEY"],
        "docs_url": "https://resend.com/docs/api-reference",
        "official_source": "https://resend.com/docs/api-reference",
    },
    "vercel": {
        "api": "Vercel API",
        "gateway_base_url": "https://api.vercel.com",
        "connector_query": "vercel",
        "connector_kind": "ready-made Vercel connector (gateway "
                          "must map to https://api.vercel.com; "
                          "handler paths carry their own version: "
                          "/v11/projects, /v10/.../env, "
                          "/v13/deployments)",
        "human_once": "vercel.com > Settings > Tokens > create "
                      "token (scope: your account/team) > paste "
                      "on the Fly Vercel connector screen > "
                      "allow this Sprite. For a team, the "
                      "manifest must also name teamId",
        "creates": ["project (framework/gitRepository/"
                    "environmentVariables from refs, teamId)",
                    "env vars from refs (upsert)", "deployment "
                    "from gitSource (polled to READY)"],
        "env_refs": ["DATABASE_URL"],
        "docs_url": "https://vercel.com/docs/rest-api",
        "official_source": "https://vercel.com/docs/rest-api",
    },
    "neon": {
        "api": "Neon API",
        "gateway_base_url": "https://console.neon.tech/api/v2",
        "connector_query": "neon",
        "connector_kind": "ready-made Neon connector (gateway "
                          "must map to "
                          "https://console.neon.tech/api/v2; "
                          "otherwise Custom API with that base)",
        "human_once": "console.neon.tech > Account settings > "
                      "API keys > create a PERSONAL API key (or "
                      "an organization API key if the project "
                      "goes into an org, naming org_id): a "
                      "project-scoped key cannot create "
                      "projects. Paste on the Fly Neon "
                      "connector screen > allow this Sprite",
        "creates": ["project (org_id/region_id/pg_version)",
                    "connection URI fetched by API"],
        "env_refs": ["DATABASE_URL"],
        "docs_url": "https://api-docs.neon.tech/reference",
        "official_source": "https://api-docs.neon.tech/reference",
    },
    "upstash": {
        "api": "Upstash Developer API",
        "gateway_base_url": "https://api.upstash.com/v2",
        "connector_query": "api.upstash.com",
        "connector_kind": "custom_api with HTTP Basic auth "
                          "(account email as username, Developer "
                          "API key as password) -- the ready-made "
                          "Upstash Redis connector is the data "
                          "plane of one existing database and "
                          "cannot create databases",
        "human_once": "console.upstash.com > Developer API > "
                      "create an API key that is NOT read-only "
                      "(a read-only key omits rest_token and "
                      "cannot create) > Fly > Connectors > Add "
                      "connector > Custom API, base URL exactly "
                      "https://api.upstash.com/v2, auth HTTP "
                      "Basic with your account email as username "
                      "and the Developer API key as password, "
                      "entered only on that screen > Access "
                      "configuration: allow this Sprite",
        "creates": ["Redis database (database_name/platform/"
                    "primary_region/plan free/tls)", "REST "
                    "URL/token fetched by API"],
        "env_refs": ["UPSTASH_REDIS_REST_URL",
                     "UPSTASH_REDIS_REST_TOKEN"],
        "docs_url": "https://upstash.com/docs/devops/developer-api",
        "official_source":
            "https://upstash.com/docs/devops/developer-api/"
            "redis/create_database_global",
    },
    "railway": {
        "api": "Railway Public API (GraphQL)",
        "gateway_base_url": "https://backboard.railway.com",
        "connector_query": "backboard.railway.com",
        "connector_kind": "custom_api (no ready-made Railway "
                          "connector in the Fly list); handler "
                          "path is /graphql/v2 on that base",
        "human_once": "railway.com > Account Settings > Tokens > "
                      "create an ACCOUNT token (full management) "
                      "or a WORKSPACE token (scoped to one "
                      "workspace; the manifest must then name "
                      "workspaceId) -- a project token cannot "
                      "create projects. Fly > Connectors > Add "
                      "connector > Custom API, base URL exactly "
                      "https://backboard.railway.com, paste "
                      "token on that screen > allow this Sprite",
        "creates": ["project (workspaceId)", "service", "env "
                    "vars from refs (variableUpsert)"],
        "not_wired": ["deploy (no executor yet: reported "
                      "planned_not_executed, never faked)"],
        "env_refs": ["DATABASE_URL", "PORT"],
        "docs_url": "https://docs.railway.com/reference/public-api",
        "official_source":
            "https://docs.railway.com/reference/public-api",
    },
    "inngest": {
        "api": "Inngest (partial management only)",
        "gateway_base_url": "",
        "connector_query": "inngest",
        "connector_kind": "custom_api for event/signing keys",
        "human_once": "app.inngest.com > create the app and its "
                      "environment once > Manage > keys > "
                      "connect the event/signing keys via "
                      "Custom API > allow this Sprite",
        "creates": [],
        "partial_management": [
            "app sync: the deployed app syncs itself with "
            "Inngest through its serve endpoint (PUT "
            "/api/inngest) once INNGEST_SIGNING_KEY is "
            "injected -- the agent wires that env by reference",
            "env injection of INNGEST_EVENT_KEY / "
            "INNGEST_SIGNING_KEY by reference into the deploy "
            "target's secret store",
            "listing keys/apps is a dashboard read (Manage "
            "page); there is no management API the agent can "
            "call to create an app, an environment or a key",
        ],
        "env_refs": ["INNGEST_EVENT_KEY", "INNGEST_SIGNING_KEY"],
        "docs_url": "https://www.inngest.com/docs",
        "official_source": "https://www.inngest.com/docs",
        "honest_limit": "Inngest management is partial: no "
                        "public management API creates apps, "
                        "environments or keys -- the human "
                        "creates those once in the dashboard. "
                        "What the agent does: inject the "
                        "connected keys by reference so the "
                        "deployed app syncs itself via its "
                        "serve endpoint. Creating an app/key is "
                        "never faked.",
    },
}

# In-process vault: env name -> value fetched from a management API.
# Values never leave this process except into a deploy target's
# secret store through its own management API.
_VAULT: dict[str, str] = {}


def fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()[:12]


def vault_put(name: str, value: str) -> dict:
    _VAULT[name] = value
    return {"ref": name, "fingerprint": fingerprint(value),
            "present": True}


def vault_refs() -> list[dict]:
    return [{"ref": k, "fingerprint": fingerprint(v),
             "present": True} for k, v in sorted(_VAULT.items())]


def connector_state(query: str) -> dict:
    """Connected+allowed for THIS Sprite, or the exact missing step."""
    if not shutil.which("sprite-env"):
        return {"connected": False,
                "reason": "sprite-env not found (not in a Sprite)"}
    try:
        out = subprocess.run(["sprite-env", "connectors", "find",
                              query], capture_output=True, text=True,
                             timeout=30, check=True)
        data = json.loads(out.stdout)
    except Exception as exc:
        return {"connected": False, "reason": f"{type(exc).__name__}"}
    connector = data.get("connector") or {}
    gateway = connector.get("gateway_base_url")
    if data.get("match") == "connected" and gateway:
        return {"connected": True, "gateway": gateway.rstrip("/"),
                "provider": connector.get("provider")}
    return {"connected": False, "match": data.get("match"),
            "reason": "connector exists but is not connected/"
                      "allowed for this Sprite -- connect it and "
                      "in Access configuration choose Allow all "
                      "sprites (or allow hackmas-configurador)"}


def management_status() -> dict:
    out = {}
    for service, spec in MANAGEMENT.items():
        state = connector_state(spec["connector_query"]) \
            if spec["connector_query"] else {"connected": False}
        out[service] = {
            "management_api": spec["api"],
            "gateway_base_url": spec["gateway_base_url"],
            "official_source": spec["official_source"],
            "creates": spec["creates"],
            "connector": spec["connector_kind"],
            "connected_for_this_sprite": state["connected"],
            "human_once": spec["human_once"],
            "env_refs": spec["env_refs"],
        }
        for extra in ("honest_limit", "partial_management",
                      "not_wired"):
            if extra in spec:
                out[service][extra] = spec[extra]
    return out


class ManagementClient:
    """HTTP through a connector gateway. Sends no credential.
    Injectable transport for tests (mock management APIs faithful
    to the official payload shapes). Transport signature:
    (method, path, payload, form=bool, headers=dict) ->
    (status, json)."""

    def __init__(self, service: str, transport=None):
        self.service = service
        self.spec = MANAGEMENT[service]
        self.transport = transport
        self.gateway = None
        if transport is None:
            state = connector_state(self.spec["connector_query"])
            if not state["connected"]:
                raise ConnectionError(state.get("reason", "not "
                                        "connected"))
            self.gateway = state["gateway"]

    def call(self, method: str, path: str, payload=None,
             form: bool = False, headers: dict | None = None):
        headers = dict(headers or {})
        if self.transport is not None:
            return self.transport(method, path, payload, form=form,
                                  headers=headers)
        url = self.gateway + path
        if form:
            data = urllib.parse.urlencode(payload or {},
                                           doseq=True).encode()
            ctype = "application/x-www-form-urlencoded"
        else:
            data = json.dumps(payload).encode() \
                if payload is not None else None
            ctype = "application/json"
        req = urllib.request.Request(
            url, data=data, method=method,
            headers={"Content-Type": ctype,
                     "User-Agent": "hackmas-configurador",
                     **headers})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                body = resp.read().decode()
                return resp.status, json.loads(body) if body else {}
        except urllib.error.HTTPError as exc:
            body = exc.read().decode()
            try:
                return exc.code, json.loads(body)
            except json.JSONDecodeError:
                return exc.code, {"error": body[:200]}


def _planned(service: str, action: str, reason: str) -> dict:
    spec = MANAGEMENT[service]
    out = {"service": service, "action": action,
           "status": "planned_not_executed", "reason": reason,
           "management_api": spec["api"],
           "gateway_base_url": spec["gateway_base_url"],
           "human_once": spec["human_once"]}
    if "partial_management" in spec:
        out["partial_management"] = spec["partial_management"]
    return out


def provision(service: str, action: str, params: dict | None = None,
              transport=None) -> dict:
    """Create/configure via the service's management API.

    Returns ids/URLs and env REFERENCES (fingerprints). Secret
    values fetched from the API go to the vault only. ``executed``
    means the resource exists AND any promised key/URI/DSN is in
    the vault; otherwise the status is ``error`` (fail loud) or
    ``planned_not_executed`` (connector/key missing)."""
    params = params or {}
    if service not in MANAGEMENT:
        return {"service": service, "action": action,
                "status": "error",
                "error": f"unknown service {service!r}"}
    spec = MANAGEMENT[service]
    if not spec["creates"]:
        return _planned(service, action,
                        spec.get("honest_limit",
                                 "no management API to create"))
    try:
        client = ManagementClient(service, transport=transport)
    except ConnectionError as exc:
        return _planned(service, action, str(exc))
    name = str(params.get("name") or "hackmas-app")
    try:
        handler = _HANDLERS[(service, action)]
    except KeyError:
        return _planned(service, action,
                        f"no executor wired for {service}.{action} "
                        "yet; management API is "
                        + spec["api"])
    try:
        status, result = handler(client, name, params)
    except Exception as exc:  # never leak a traceback/payload
        status, result = "error", {
            "step": f"{service}.{action}",
            "error": _sanitize(f"{type(exc).__name__}: {exc}")}
    return {"service": service, "action": action, "status": status,
            "management_api": spec["api"],
            "gateway_base_url": spec["gateway_base_url"], **result}


# --- shared helpers -------------------------------------------------

def _q(value) -> str:
    """Quote one URL path/query segment."""
    return urllib.parse.quote(str(value), safe="")


_SECRET_LIKE = [
    re.compile(r"\b(sk|rk|whsec|sb_secret|sb_publishable|ghp|"
               r"github_pat)_[A-Za-z0-9_\-]{6,}"),
    re.compile(r"\bBearer\s+\S+", re.I),
    re.compile(r"://[^/\s:@]+:[^/\s:@]+@"),
    re.compile(r"\b[A-Za-z0-9_\-]{40,}\b"),
]


def _sanitize(text) -> str:
    out = str(text)
    for pat in _SECRET_LIKE:
        out = pat.sub("<redacted>", out)
    return out[:400]


def _error_detail(data) -> str:
    """Detailed but sanitized provider error: message/code/param,
    never a secret value, never the raw payload."""
    if isinstance(data, dict):
        err = data.get("error")
        if isinstance(err, dict):  # Stripe shape
            bits = [str(err.get(k)) for k in
                    ("type", "code", "param", "message")
                    if err.get(k)]
            if bits:
                return _sanitize(" ".join(bits))
        errors = data.get("errors")
        if isinstance(errors, list) and errors:
            bits = []
            for e in errors[:3]:
                if isinstance(e, dict):
                    bits.append(" ".join(
                        str(e[k]) for k in ("code", "message",
                                            "detail")
                        if e.get(k)))
                else:
                    bits.append(str(e))
            return _sanitize("; ".join(b for b in bits if b))
        for key in ("message", "error_description", "detail",
                    "error"):
            if isinstance(data.get(key), str) and data[key]:
                return _sanitize(data[key])
    if isinstance(data, str) and data:
        return _sanitize(data)
    return "no error detail in provider response"


def _err(status, step, data=None, **extra) -> tuple:
    out = {"http": status, "step": step,
           "error": _error_detail(data)}
    out.update(extra)
    return "error", out


def _poll_params(params, default_attempts):
    attempts = int(params.get("_poll_attempts", default_attempts))
    interval = float(params.get("_poll_interval_s", 5))
    return max(1, attempts), max(0.0, interval)


def _sleep(interval):
    if interval > 0:
        time.sleep(interval)


# --- per-service create/configure handlers -------------------------
# Each returns (status, public_result). Secret values -> vault only.
# Paths append verbatim to the spec's gateway_base_url.

def _generated_password() -> str:
    return _secrets.token_urlsafe(24)


def _supabase_region_selection(params) -> dict:
    sel = params.get("region_selection")
    if isinstance(sel, dict) and sel.get("type") and sel.get("code"):
        return {"type": sel["type"], "code": sel["code"]}
    code = str(params.get("region") or "sa-east-1")
    if code in ("americas", "emea", "apac"):
        return {"type": "smartGroup", "code": code}
    return {"type": "specific", "code": code}


def _supabase_healthy(client, ref) -> bool:
    status, health = client.call("GET", f"/projects/{_q(ref)}/health")
    if status < 300:
        if isinstance(health, list) and health:
            return all(isinstance(h, dict)
                       and h.get("status") == "ACTIVE_HEALTHY"
                       for h in health)
        if isinstance(health, dict):
            if health.get("status") == "ACTIVE_HEALTHY":
                return True
            services = health.get("services")
            if isinstance(services, list) and services:
                return all(isinstance(s, dict)
                           and s.get("status") == "ACTIVE_HEALTHY"
                           for s in services)
        return False
    # Fallback: project status itself.
    status, project = client.call("GET", f"/projects/{_q(ref)}")
    return status < 300 and isinstance(project, dict) \
        and project.get("status") == "ACTIVE_HEALTHY"


def _supabase_parse_keys(keys) -> dict:
    """type publishable/secret preferred; legacy anon/service_role
    by name as fallback. Returns {kind: value}."""
    found = {}
    if not isinstance(keys, list):
        return found
    for key in keys:
        if not isinstance(key, dict) or not key.get("api_key"):
            continue
        kind = {"publishable": "publishable", "secret": "secret",
                "anon": "publishable",
                "service_role": "secret"}.get(
                    key.get("type") or key.get("name"))
        # New-style type wins over a legacy entry seen earlier.
        if kind and (kind not in found
                     or key.get("type") in ("publishable", "secret")):
            found[kind] = key["api_key"]
    return found


def _supabase_create_project(client, name, params):
    org_slug = params.get("organization_slug")
    if not org_slug:
        status, orgs = client.call("GET", "/organizations")
        if status >= 300 or not isinstance(orgs, list) or not orgs:
            return _err(status, "list organizations (need "
                        "orgs[].slug for organization_slug)", orgs)
        wanted = params.get("organization_id")
        match = next((o for o in orgs if isinstance(o, dict)
                      and (not wanted or o.get("id") == wanted)),
                     None)
        org_slug = (match or {}).get("slug")
        if not org_slug:
            return "error", {
                "step": "organization_slug",
                "error": "no organization with a slug returned "
                         "by GET /organizations; "
                         "organization_slug is required by "
                         "POST /projects (organization_id is "
                         "deprecated)"}
    db_pass = params.get("_db_pass") or _generated_password()
    status, project = client.call("POST", "/projects", {
        "name": name,
        "organization_slug": org_slug,
        "db_pass": db_pass,
        "region_selection": _supabase_region_selection(params)})
    if status >= 300 or not isinstance(project, dict):
        return _err(status, "create project", project)
    ref = project.get("ref") or project.get("id")
    if not ref:
        return "error", {"http": status, "step": "create project",
                         "error": "response carried no project ref"}
    # db_pass + connection string live only in the vault; the
    # string is assembled here and never returned/logged.
    refs = [vault_put("SUPABASE_URL", f"https://{ref}.supabase.co"),
            vault_put("SUPABASE_DB_PASSWORD", db_pass),
            vault_put("DATABASE_URL",
                      "postgresql://postgres:"
                      + urllib.parse.quote(db_pass, safe="")
                      + f"@db.{ref}.supabase.co:5432/postgres")]
    attempts, interval = _poll_params(params, 30)
    healthy = False
    for attempt in range(attempts):
        if _supabase_healthy(client, ref):
            healthy = True
            break
        if attempt < attempts - 1:
            _sleep(interval)
    if not healthy:
        return "error", {
            "step": "poll project health",
            "project_ref": ref, "env_refs": refs,
            "error": f"project {ref} not ACTIVE_HEALTHY after "
                     f"{attempts} health polls; not reporting "
                     "executed -- retry/check the dashboard"}
    kstatus, keys = client.call(
        "GET", f"/projects/{_q(ref)}/api-keys?reveal=true")
    found = _supabase_parse_keys(keys) if kstatus < 300 else {}
    for kind in ("publishable", "secret"):
        if kind not in found:
            # Enable the new-style key, then re-read revealed.
            pstatus, created = client.call(
                "POST", f"/projects/{_q(ref)}/api-keys",
                {"type": kind})
            if pstatus < 300 and isinstance(created, dict) \
                    and created.get("api_key"):
                found[kind] = created["api_key"]
    if len(found) < 2:
        kstatus, keys = client.call(
            "GET", f"/projects/{_q(ref)}/api-keys?reveal=true")
        if kstatus < 300:
            found = {**_supabase_parse_keys(keys), **found}
    if len(found) < 2:
        missing = [k for k in ("publishable", "secret")
                   if k not in found]
        return "error", {
            "http": kstatus, "step": "fetch project API keys",
            "project_ref": ref, "env_refs": refs,
            "error": "project created and healthy but API keys "
                     f"missing ({', '.join(missing)}) even after "
                     "POST api-keys; failing loud instead of "
                     "reporting executed without keys"}
    refs += [vault_put("SUPABASE_PUBLISHABLE_KEY",
                       found["publishable"]),
             vault_put("SUPABASE_ANON_KEY", found["publishable"]),
             vault_put("SUPABASE_SECRET_KEY", found["secret"]),
             vault_put("SUPABASE_SERVICE_ROLE_KEY", found["secret"])]
    return "executed", {
        "project_ref": ref, "organization_slug": org_slug,
        "project_status": "ACTIVE_HEALTHY", "env_refs": refs,
        "note": "keys fetched by Management API (publishable/"
                "secret, aliased to legacy anon/service_role "
                "env names), db password and DATABASE_URL held "
                "as vault references; values never printed"}


def _supabase_apply_migration(client, name, params):
    ref = params.get("project_ref") or params.get("ref")
    if not ref:
        return "error", {"step": "project_ref required (from "
                                 "create_project result/manifest)"}
    sql = params.get("sql") or params.get("query")
    if not sql:
        parts = [params.get("schema_sql"), params.get("rls_sql")]
        sql = "\n".join(p for p in parts if p)
    if not sql or not str(sql).strip():
        return "error", {"step": "sql required (schema + RLS in "
                                 "one migration, or schema_sql/"
                                 "rls_sql)"}
    migration_name = str(params.get("migration_name")
                         or params.get("name") or name)
    status, data = client.call(
        "POST", f"/projects/{_q(ref)}/database/migrations",
        {"name": migration_name, "query": str(sql)})
    if status >= 300:
        return _err(status, "apply migration", data,
                    project_ref=ref, migration=migration_name)
    return "executed", {"project_ref": ref,
                        "migration": migration_name,
                        "note": "schema+RLS applied via Management "
                                "API migration endpoint"}


def _fly_create_app(client, name, params):
    org = params.get("org_slug")
    if not org:
        return "error", {"step": "org_slug required (your Fly "
                                 "org, from the manifest)"}
    status, app = client.call("POST", "/v1/apps",
                              {"app_name": name, "org_slug": org})
    if status >= 300:
        return _err(status, "create app", app)
    app_name = (app or {}).get("name", name) \
        if isinstance(app, dict) else name
    # An app with no machine and no IP is not online: no URL is
    # fabricated here. create_machine (+ ip_assignments) is what
    # makes it reachable.
    return "executed", {
        "app": app_name, "org_slug": org, "online": False,
        "note": "app created; not online yet -- no machine/IP, "
                "so no public URL is reported. Next: "
                "fly.create_machine"}


def _fly_set_secrets_from_refs(client, name, params):
    app = params.get("app") or params.get("app_name") or name
    values = {ref: _VAULT[ref] for ref in params.get("refs", [])
              if ref in _VAULT}
    missing = [r for r in params.get("refs", []) if r not in _VAULT]
    if not values:
        return "error", {"step": "no env refs in vault to inject",
                         "missing_refs": missing}
    status, data = client.call(
        "POST", f"/v1/apps/{_q(app)}/secrets",
        {"values": values})
    if status >= 300:
        return _err(status, "set app secrets", data)
    version = None
    if isinstance(data, dict):
        version = data.get("version")
        if not version and isinstance(data.get("secrets"), list) \
                and data["secrets"]:
            version = data["secrets"][0].get("version")
    return "executed", {
        "app": app, "http": status, "secret_version": version,
        "injected_refs": [{"ref": k, "fingerprint": fingerprint(v)}
                          for k, v in values.items()],
        "missing_refs": missing,
        "note": "only the secrets version is kept; values went "
                "vault -> Fly, never returned"}


def _fly_create_machine(client, name, params):
    app = params.get("app") or params.get("app_name") or name
    image = params.get("image")
    if not image:
        return "error", {"step": "image required (config.image, "
                                 "e.g. registry.fly.io/<app>:<tag> "
                                 "or a public image)"}
    env = {}
    for ref in params.get("env_refs", []):
        if ref not in _VAULT:
            return "error", {"step": f"env ref {ref} not in vault; "
                                     "provision its service first"}
        env[ref] = _VAULT[ref]
    for key, value in (params.get("env") or {}).items():
        env[str(key)] = str(value)
    services = params.get("services")
    if not services:
        port = int(params.get("internal_port")
                   or params.get("port") or 8080)
        services = [{
            "protocol": "tcp", "internal_port": port,
            "ports": [{"port": 443, "handlers": ["tls", "http"]},
                      {"port": 80, "handlers": ["http"]}]}]
    config = {"image": image, "env": env, "services": services}
    if params.get("guest"):
        config["guest"] = params["guest"]
    elif params.get("cpus") or params.get("memory_mb"):
        config["guest"] = {
            "cpu_kind": params.get("cpu_kind", "shared"),
            "cpus": int(params.get("cpus", 1)),
            "memory_mb": int(params.get("memory_mb", 256))}
    if params.get("restart"):
        config["restart"] = params["restart"]
    payload = {"config": config}
    if params.get("machine_name"):
        payload["name"] = params["machine_name"]
    if params.get("region"):
        payload["region"] = params["region"]
    status, machine = client.call(
        "POST", f"/v1/apps/{_q(app)}/machines", payload)
    if status >= 300 or not isinstance(machine, dict) \
            or not machine.get("id"):
        return _err(status, "create machine", machine)
    out = {"app": app, "machine_id": machine["id"],
           "state": machine.get("state"),
           "region": machine.get("region"),
           "private_ip": machine.get("private_ip"),
           "online": False,
           "note": "machine created; public URL only reported "
                   "after an IP assignment"}
    ip_types = params.get("ip_assignments")
    if ip_types is None and params.get("allocate_ip"):
        ip_types = ["shared_v4"]
    if ip_types:
        ips = []
        for ip_type in ip_types:
            istatus, ip = client.call(
                "POST", f"/v1/apps/{_q(app)}/ip_assignments",
                {"type": ip_type})
            if istatus >= 300:
                return _err(istatus, "allocate IP assignment", ip,
                            app=app, machine_id=machine["id"])
            ips.append({"type": ip_type,
                        "ip": (ip or {}).get("ip")
                        if isinstance(ip, dict) else None})
        out["ip_assignments"] = ips
        out["online"] = True
        out["url"] = f"https://{app}.fly.dev"
        out["note"] = ("machine + IP assignment created; verify "
                       "with a health check before calling it "
                       "online")
    return "executed", out


def _stripe_create(client, name, params):
    base_key = str(params.get("idempotency_key")
                   or uuid.uuid4().hex)

    def headers(step):
        return {"Idempotency-Key": f"{base_key}-{step}"}

    def live(obj):
        return isinstance(obj, dict) and obj.get("livemode") is True

    status, product = client.call(
        "POST", "/products", {"name": name}, form=True,
        headers=headers("product"))
    if status >= 300 or not isinstance(product, dict) \
            or not product.get("id"):
        return _err(status, "create product", product)
    if live(product):
        return "error", {"step": "create product",
                         "error": "Stripe returned livemode=true; "
                                  "aborting -- this executor is "
                                  "test-mode only, live keys "
                                  "stay with the human"}
    status, price = client.call("POST", "/prices", {
        "product": product["id"],
        "unit_amount": int(params.get("unit_amount", 1000)),
        "currency": params.get("currency", "brl")}, form=True,
        headers=headers("price"))
    if status >= 300 or not isinstance(price, dict) \
            or not price.get("id"):
        return _err(status, "create price", price,
                    product_id=product["id"])
    if live(price):
        return "error", {"step": "create price",
                         "product_id": product["id"],
                         "error": "Stripe returned livemode=true; "
                                  "aborting (test mode only)"}
    refs = [vault_put("STRIPE_PRICE_ID", price["id"])]
    out = {"product_id": product["id"], "price_id": price["id"],
           "livemode": False, "env_refs": refs}
    if params.get("webhook_url"):
        events = params.get("events") \
            or params.get("enabled_events") \
            or ["checkout.session.completed"]
        if isinstance(events, str):
            events = [events]
        status, hook = client.call("POST", "/webhook_endpoints", {
            "url": params["webhook_url"],
            "enabled_events[]": list(events)}, form=True,
            headers=headers("webhook"))
        if status >= 300 or not isinstance(hook, dict):
            return _err(status, "create webhook endpoint", hook,
                        product_id=product["id"],
                        price_id=price["id"], env_refs=refs)
        if live(hook):
            return "error", {"step": "create webhook endpoint",
                             "product_id": product["id"],
                             "price_id": price["id"],
                             "error": "Stripe returned "
                                      "livemode=true; aborting "
                                      "(test mode only)"}
        if not hook.get("secret"):
            return "error", {"step": "create webhook endpoint",
                             "product_id": product["id"],
                             "price_id": price["id"],
                             "error": "webhook created but no "
                                      "signing secret returned; "
                                      "failing loud"}
        out["env_refs"].append(
            vault_put("STRIPE_WEBHOOK_SECRET", hook["secret"]))
        out["webhook_id"] = hook.get("id")
        out["webhook_events"] = list(events)
    return "executed", out


_HOSTNAME = re.compile(
    r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+"
    r"[a-z]{2,}$", re.I)
_IPV4 = re.compile(r"^(\d{1,3}\.){3}\d{1,3}$")


def _cloudflare_dns(client, name, params):
    zone = params.get("zone_id")
    if not zone:
        return "error", {"step": "zone_id required (from manifest)"}
    record_name = str(params.get("record_name")
                      or params.get("name") or name)
    content = params.get("record_content") \
        or params.get("content") or params.get("target")
    rtype = str(params.get("type", "CNAME")).upper()
    if not _HOSTNAME.match(record_name):
        return "error", {
            "step": "record_name",
            "error": f"record_name must be the FULL hostname "
                     f"(e.g. app.example.com), got "
                     f"{record_name!r}"}
    if not content or not str(content).strip():
        return "error", {"step": "record_content",
                         "error": "record content/target is "
                                  "required and must be non-empty"}
    content = str(content).strip()
    if rtype == "A" and not _IPV4.match(content):
        return "error", {"step": "record_content",
                         "error": "A record content must be an "
                                  "IPv4 address"}
    if rtype == "AAAA" and ":" not in content:
        return "error", {"step": "record_content",
                         "error": "AAAA record content must be "
                                  "an IPv6 address"}
    if rtype == "CNAME" and not _HOSTNAME.match(content):
        return "error", {"step": "record_content",
                         "error": "CNAME content must be a full "
                                  "hostname"}
    payload = {"type": rtype, "name": record_name,
               "content": content,
               "ttl": int(params.get("ttl", 1))}
    if rtype in ("A", "AAAA", "CNAME"):
        payload["proxied"] = bool(params.get("proxied", True))
        if payload["proxied"]:
            payload["ttl"] = 1  # Cloudflare: proxied => ttl auto
    status, rec = client.call(
        "POST", f"/zones/{_q(zone)}/dns_records", payload)
    if status >= 300 or not isinstance(rec, dict) \
            or rec.get("success") is not True:
        return _err(status, "create DNS record", rec)
    result = rec.get("result") or {}
    if not result.get("id"):
        return "error", {"http": status,
                         "step": "create DNS record",
                         "error": "success=true but no record id "
                                  "returned; failing loud"}
    return "executed", {"http": status, "record_id": result["id"],
                        "record_name": record_name, "type": rtype,
                        "proxied": payload.get("proxied", False),
                        "ttl": payload["ttl"]}


def _sentry_create_project(client, name, params):
    org = params.get("org_slug")
    team = params.get("team_slug")
    if not org or not team:
        return "error", {
            "step": "org_slug and team_slug are both required "
                    "(from the manifest; there is no default "
                    "team -- the project is created under "
                    "/teams/{org_slug}/{team_slug}/projects/)"}
    status, project = client.call(
        "POST", f"/teams/{_q(org)}/{_q(team)}/projects/",
        {"name": name, "platform": params.get("platform", "python")})
    if status >= 300 or not isinstance(project, dict):
        return _err(status, "create project", project)
    slug = project.get("slug")
    if not slug:
        return "error", {"http": status, "step": "create project",
                         "error": "response carried no project slug"}
    kstatus, keys = client.call(
        "GET", f"/projects/{_q(org)}/{_q(slug)}/keys/")
    dsn = None
    if kstatus < 300 and isinstance(keys, list):
        for key in keys:
            if isinstance(key, dict) and key.get("isActive"):
                dsn = (key.get("dsn") or {}).get("public")
                if dsn:
                    break
    if not dsn:
        return _err(kstatus, "fetch DSN (active client key)", keys,
                    project=slug,
                    error="project created but no ACTIVE client "
                          "key with a public DSN returned; "
                          "failing loud instead of executed "
                          "without SENTRY_DSN")
    return "executed", {"project": slug, "org_slug": org,
                        "team_slug": team,
                        "env_refs": [vault_put("SENTRY_DSN", dsn)]}


def _resend_create_domain(client, name, params):
    payload = {"name": str(params.get("domain") or name)}
    if params.get("region"):
        payload["region"] = params["region"]
    status, domain = client.call("POST", "/domains", payload)
    if status >= 300 or not isinstance(domain, dict):
        return _err(status, "create domain", domain)
    if not domain.get("id"):
        return "error", {"http": status, "step": "create domain",
                         "error": "response carried no domain id"}
    return "executed", {
        "domain_id": domain["id"],
        "domain": payload["name"],
        "region": domain.get("region", payload.get("region")),
        "status_field": domain.get("status"),
        "dns_records_to_add": domain.get("records", []),
        "note": "DNS records are public values; adding them at "
                "the registrar/Cloudflare is a DNS effect, "
                "policy-gated separately; then resend."
                "verify_domain"}


def _resend_verify_domain(client, name, params):
    domain_id = params.get("domain_id")
    if not domain_id:
        return "error", {"step": "domain_id required (from "
                                 "create_domain result)"}
    status, data = client.call(
        "POST", f"/domains/{_q(domain_id)}/verify", {})
    if status >= 300:
        return _err(status, "verify domain", data,
                    domain_id=domain_id)
    return "executed", {
        "domain_id": domain_id,
        "status_field": (data or {}).get("status")
        if isinstance(data, dict) else None,
        "note": "verification triggered; Resend checks DNS "
                "asynchronously -- status_field may still be "
                "pending until records propagate"}


def _resend_create_api_key(client, name, params):
    permission = str(params.get("permission", "sending_access"))
    if permission not in ("sending_access", "full_access"):
        return "error", {"step": "permission must be "
                                 "sending_access (default, "
                                 "restricted) or full_access"}
    payload = {"name": str(params.get("key_name") or name),
               "permission": permission}
    if params.get("domain_id"):
        payload["domain_id"] = params["domain_id"]
    status, data = client.call("POST", "/api-keys", payload)
    if status >= 300 or not isinstance(data, dict):
        return _err(status, "create API key", data)
    if not data.get("token"):
        return "error", {"http": status, "step": "create API key",
                         "error": "key created but no token "
                                  "returned; failing loud"}
    return "executed", {
        "api_key_id": data.get("id"), "permission": permission,
        "domain_id": payload.get("domain_id"),
        "env_refs": [vault_put("RESEND_API_KEY", data["token"])],
        "note": "restricted key fetched by API into the vault; "
                "the connected management key stays full_access "
                "in the connector"}


def _vercel_team_query(params) -> str:
    team = params.get("team_id") or params.get("teamId")
    return f"?teamId={_q(team)}" if team else ""


def _vercel_env_entries(params):
    """environmentVariables from vault refs only. Returns
    (entries, missing_ref)."""
    entries = []
    target = params.get("target") or ["production", "preview",
                                       "development"]
    refs = list(params.get("env_refs") or params.get("refs") or [])
    if params.get("ref"):
        refs.append(params["ref"])
    for item in params.get("environment_variables") or []:
        if isinstance(item, dict) and item.get("ref"):
            refs.append(item["ref"])
    for ref in refs:
        if ref not in _VAULT:
            return None, ref
        entries.append({"key": ref, "value": _VAULT[ref],
                        "type": "encrypted", "target": target})
    return entries, None


def _vercel_create_project(client, name, params):
    payload = {"name": name}
    if params.get("framework"):
        payload["framework"] = params["framework"]
    git_repo = params.get("git_repository") \
        or params.get("gitRepository")
    if not git_repo and params.get("repo"):
        git_repo = {"type": params.get("git_type", "github"),
                    "repo": params["repo"]}
    if git_repo:
        payload["gitRepository"] = git_repo
    entries, missing = _vercel_env_entries(params)
    if missing:
        return "error", {"step": f"env ref {missing} not in "
                                 "vault; provision its service "
                                 "first"}
    if entries:
        payload["environmentVariables"] = entries
    status, project = client.call(
        "POST", "/v11/projects" + _vercel_team_query(params),
        payload)
    if status >= 300 or not isinstance(project, dict):
        return _err(status, "create project", project)
    if not project.get("id"):
        return "error", {"http": status, "step": "create project",
                         "error": "response carried no project id"}
    return "executed", {
        "project_id": project["id"],
        "project": project.get("name", name),
        "framework": payload.get("framework"),
        "env_refs": [{"ref": e["key"],
                      "fingerprint": fingerprint(e["value"])}
                     for e in entries]}


def _vercel_set_env(client, name, params):
    project_id = params.get("project_id") or params.get("project") \
        or name
    entries, missing = _vercel_env_entries(params)
    if missing:
        return "error", {"step": f"env ref {missing} not in vault"}
    if not entries:
        return "error", {"step": "env_refs required (refs already "
                                 "in the vault; values never come "
                                 "through params)"}
    team = params.get("team_id") or params.get("teamId")
    path = f"/v10/projects/{_q(project_id)}/env?upsert=true"
    if team:
        path += f"&teamId={_q(team)}"
    status, data = client.call("POST", path, entries)
    if status >= 300:
        return _err(status, "set env vars (upsert)", data,
                    project_id=project_id)
    failed = (data or {}).get("failed") \
        if isinstance(data, dict) else None
    if failed:
        names = [str(f.get("key") or f.get("error", {}).get("key")
                     or "?") if isinstance(f, dict) else "?"
                 for f in failed]
        return "error", {
            "http": status, "step": "set env vars (upsert)",
            "project_id": project_id,
            "error": "Vercel reported failed env vars: "
                     + ", ".join(names)
                     + " (" + _sanitize(
                         _error_detail({"errors": failed})) + ")"}
    return "executed", {
        "project_id": project_id,
        "env_refs": [{"ref": e["key"],
                      "fingerprint": fingerprint(e["value"])}
                     for e in entries],
        "note": "values went vault -> Vercel encrypted env; "
                "only refs/fingerprints returned"}


def _vercel_deploy(client, name, params):
    project_id = params.get("project_id") or params.get("project")
    git_source = params.get("git_source") \
        or params.get("gitSource")
    if not git_source and (params.get("repo_id")
                           or params.get("repoId")):
        git_source = {"type": params.get("git_type", "github"),
                      "repoId": params.get("repo_id")
                      or params.get("repoId"),
                      "ref": params.get("ref", "main")}
    if not git_source:
        return "planned_not_executed", {
            "reason": "no gitSource (repoId + ref) in the "
                      "manifest and no file-upload source wired; "
                      "a deployment without a source is not "
                      "faked. Name git_source "
                      "{type, repoId, ref} to deploy",
            "human_once": MANAGEMENT["vercel"]["human_once"]}
    payload = {"name": name, "gitSource": git_source}
    if project_id:
        payload["project"] = project_id
    if params.get("target"):
        payload["target"] = params["target"]
    status, deployment = client.call(
        "POST", "/v13/deployments" + _vercel_team_query(params),
        payload)
    if status >= 300 or not isinstance(deployment, dict):
        return _err(status, "create deployment", deployment)
    dep_id = deployment.get("id")
    if not dep_id:
        return "error", {"http": status,
                         "step": "create deployment",
                         "error": "response carried no deployment id"}
    attempts, interval = _poll_params(params, 60)
    state = deployment.get("readyState")
    url = deployment.get("url")
    for attempt in range(attempts):
        if state == "READY":
            break
        if state in ("ERROR", "CANCELED"):
            return "error", {
                "step": "poll deployment readyState",
                "deployment_id": dep_id, "ready_state": state,
                "error": f"deployment ended {state}; check "
                         "Vercel build logs"}
        if attempt < attempts - 1:
            _sleep(interval)
        status, data = client.call(
            "GET", f"/v13/deployments/{_q(dep_id)}"
            + _vercel_team_query(params))
        if status >= 300 or not isinstance(data, dict):
            return _err(status, "poll deployment readyState",
                        data, deployment_id=dep_id)
        state = data.get("readyState")
        url = data.get("url") or url
    if state != "READY":
        return "error", {
            "step": "poll deployment readyState",
            "deployment_id": dep_id, "ready_state": state,
            "error": f"deployment not READY after {attempts} "
                     "polls; not reporting executed/online"}
    return "executed", {
        "deployment_id": dep_id, "ready_state": state,
        "url": f"https://{url}" if url
        and not str(url).startswith("http") else url,
        "note": "READY per Vercel; run production tests before "
                "calling it verified online"}


def _neon_create_project(client, name, params):
    project = {"name": name}
    if params.get("org_id"):
        project["org_id"] = params["org_id"]
    region = params.get("region_id") or params.get("region")
    if region:
        project["region_id"] = region
    if params.get("pg_version"):
        project["pg_version"] = int(params["pg_version"])
    status, data = client.call("POST", "/projects",
                               {"project": project})
    if status >= 300 or not isinstance(data, dict):
        return _err(status, "create project", data)
    project_id = (data.get("project") or {}).get("id")
    if not project_id:
        return "error", {"http": status, "step": "create project",
                         "error": "response carried no project id"}
    # Wait for async operations when Neon reports them.
    attempts, interval = _poll_params(params, 30)
    for op in data.get("operations") or []:
        if not isinstance(op, dict) or not op.get("id"):
            continue
        op_status = op.get("status")
        for attempt in range(attempts):
            if op_status in ("finished", "skipped"):
                break
            if op_status in ("failed", "error", "cancelled",
                             "canceled"):
                return "error", {
                    "step": "wait Neon operation",
                    "project_id": project_id,
                    "operation_id": op["id"],
                    "error": f"operation {op.get('action')} "
                             f"ended {op_status}"}
            if attempt < attempts - 1:
                _sleep(interval)
            ostatus, odata = client.call(
                "GET", f"/projects/{_q(project_id)}/operations/"
                       f"{_q(op['id'])}")
            if ostatus >= 300 or not isinstance(odata, dict):
                return _err(ostatus, "wait Neon operation", odata,
                            project_id=project_id)
            op_status = (odata.get("operation") or odata) \
                .get("status")
        if op_status not in ("finished", "skipped"):
            return "error", {
                "step": "wait Neon operation",
                "project_id": project_id, "operation_id": op["id"],
                "error": f"operation not finished after "
                         f"{attempts} polls (status "
                         f"{op_status}); not reporting executed"}
    uri = None
    for entry in data.get("connection_uris") or []:
        if isinstance(entry, dict) and entry.get("connection_uri"):
            uri = entry["connection_uri"]
            break
    if not uri:
        return "error", {
            "http": status, "step": "fetch connection URI",
            "project_id": project_id,
            "error": "project created but no connection_uri in "
                     "the response; failing loud instead of "
                     "executed without DATABASE_URL (check the "
                     "key type: project-scoped/read-only keys "
                     "omit credentials)"}
    return "executed", {
        "project_id": project_id,
        "org_id": project.get("org_id"),
        "region_id": (data.get("project") or {}).get("region_id",
                                                     region),
        "env_refs": [vault_put("DATABASE_URL", uri)]}


def _upstash_create_redis(client, name, params):
    payload = {
        "database_name": str(params.get("database_name") or name),
        "platform": params.get("platform", "aws"),
        "primary_region": params.get("primary_region")
        or params.get("region") or "sa-east-1",
        "plan": params.get("plan", "free"),
        "tls": bool(params.get("tls", True)),
    }
    if params.get("read_regions"):
        payload["read_regions"] = params["read_regions"]
    if params.get("eviction") is not None:
        payload["eviction"] = bool(params["eviction"])
    status, data = client.call("POST", "/redis/database", payload)
    if status >= 300 or not isinstance(data, dict):
        return _err(status, "create redis database", data)
    database_id = data.get("database_id")
    if not database_id:
        return "error", {"http": status,
                         "step": "create redis database",
                         "error": "response carried no database_id"}
    if not data.get("rest_token") or not data.get("endpoint"):
        gstatus, fetched = client.call(
            "GET", f"/redis/database/{_q(database_id)}")
        if gstatus < 300 and isinstance(fetched, dict):
            data = {**fetched, **{k: v for k, v in data.items()
                                  if v}}
    endpoint = str(data.get("endpoint") or "")
    if endpoint and "." not in endpoint:
        endpoint = f"{endpoint}.upstash.io"  # slug -> full host
    if not endpoint or not data.get("rest_token"):
        return "error", {
            "http": status, "step": "fetch REST endpoint/token",
            "database_id": database_id,
            "error": "database created but endpoint/rest_token "
                     "missing (a read-only Developer API key "
                     "omits rest_token); failing loud instead "
                     "of executed without UPSTASH_REDIS_REST_*"}
    refs = [vault_put("UPSTASH_REDIS_REST_URL",
                      f"https://{endpoint}"),
            vault_put("UPSTASH_REDIS_REST_TOKEN",
                      data["rest_token"])]
    return "executed", {"database_id": database_id,
                        "database_name": payload["database_name"],
                        "primary_region": payload["primary_region"],
                        "plan": payload["plan"], "env_refs": refs}


def _railway_graphql(client, query, variables, step):
    """GraphQL with variables (never string interpolation of
    names/values into the query). Returns (data_dict, error_tuple)
    -- exactly one is not None. GraphQL errors[] fail loud even
    on HTTP 200."""
    status, data = client.call(
        "POST", "/graphql/v2",
        {"query": query, "variables": variables})
    if status >= 300 or not isinstance(data, dict):
        return None, _err(status, step, data)
    if data.get("errors"):
        return None, _err(status, step, data)
    return data.get("data") or {}, None


def _railway_create_project(client, name, params):
    project_input = {"name": name}
    workspace = params.get("workspace_id") \
        or params.get("workspaceId")
    if workspace:
        project_input["workspaceId"] = workspace
    data, error = _railway_graphql(
        client,
        "mutation($input: ProjectCreateInput!) "
        "{ projectCreate(input: $input) { id name } }",
        {"input": project_input}, "projectCreate")
    if error:
        return error
    project = data.get("projectCreate") or {}
    if not project.get("id"):
        return "error", {"step": "projectCreate",
                         "error": "response carried no project id"}
    return "executed", {"project_id": project["id"],
                        "project": project.get("name", name),
                        "workspace_id": workspace}


def _railway_create_service(client, name, params):
    project_id = params.get("project_id")
    if not project_id:
        return "error", {"step": "project_id required (from "
                                 "create_project result)"}
    service_input = {"projectId": project_id,
                     "name": str(params.get("service_name")
                                 or name)}
    if params.get("source_repo") or params.get("repo"):
        service_input["source"] = {
            "repo": params.get("source_repo") or params["repo"]}
    data, error = _railway_graphql(
        client,
        "mutation($input: ServiceCreateInput!) "
        "{ serviceCreate(input: $input) { id name } }",
        {"input": service_input}, "serviceCreate")
    if error:
        return error
    service = data.get("serviceCreate") or {}
    if not service.get("id"):
        return "error", {"step": "serviceCreate",
                         "error": "response carried no service id"}
    return "executed", {"project_id": project_id,
                        "service_id": service["id"],
                        "service": service.get("name",
                                               service_input["name"])}


def _railway_set_env_ref(client, name, params):
    project_id = params.get("project_id")
    ref = params.get("ref") or params.get("name")
    if not project_id or not ref:
        return "error", {"step": "project_id and ref required"}
    if ref not in _VAULT:
        return "error", {"step": f"env ref {ref} not in vault; "
                                 "provision its service first"}
    var_input = {"projectId": project_id, "name": ref,
                 "value": _VAULT[ref]}
    if params.get("environment_id"):
        var_input["environmentId"] = params["environment_id"]
    if params.get("service_id"):
        var_input["serviceId"] = params["service_id"]
    data, error = _railway_graphql(
        client,
        "mutation($input: VariableUpsertInput!) "
        "{ variableUpsert(input: $input) }",
        {"input": var_input}, "variableUpsert")
    if error:
        return error
    if data.get("variableUpsert") is not True:
        return "error", {"step": "variableUpsert",
                         "project_id": project_id,
                         "error": "variableUpsert did not return "
                                  "true; failing loud"}
    return "executed", {
        "project_id": project_id,
        "env_refs": [{"ref": ref,
                      "fingerprint": fingerprint(_VAULT[ref])}],
        "note": "value went vault -> Railway via GraphQL "
                "variables; only the ref/fingerprint returned"}


_HANDLERS = {
    ("supabase", "create_project"): _supabase_create_project,
    ("supabase", "apply_migration"): _supabase_apply_migration,
    ("fly", "create_app"): _fly_create_app,
    ("fly", "create_machine"): _fly_create_machine,
    ("fly", "set_secrets_from_refs"): _fly_set_secrets_from_refs,
    ("stripe", "create_checkout_test"): _stripe_create,
    ("cloudflare", "create_dns_record"): _cloudflare_dns,
    ("sentry", "create_project"): _sentry_create_project,
    ("resend", "create_domain"): _resend_create_domain,
    ("resend", "verify_domain"): _resend_verify_domain,
    ("resend", "create_api_key"): _resend_create_api_key,
    ("vercel", "create_project"): _vercel_create_project,
    ("vercel", "set_env"): _vercel_set_env,
    ("vercel", "set_env_ref"): _vercel_set_env,
    ("vercel", "deploy"): _vercel_deploy,
    ("neon", "create_project"): _neon_create_project,
    ("upstash", "create_redis"): _upstash_create_redis,
    ("railway", "create_project"): _railway_create_project,
    ("railway", "create_service"): _railway_create_service,
    ("railway", "set_env_ref"): _railway_set_env_ref,
}
