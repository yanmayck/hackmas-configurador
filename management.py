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

If the management connector is not connected/allowed for this
Sprite, the result is planned_not_executed naming the exact human
step (connect once on the official screen). Nothing is faked.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request

# service -> management API truth
MANAGEMENT: dict[str, dict] = {
    "supabase": {
        "api": "Supabase Management API",
        "base": "https://api.supabase.com/v1",
        "connector_query": "api.supabase.com",
        "connector_kind": "custom_api (NOT the ready-made Supabase "
                          "Database connector: that only reaches an "
                          "existing project's database and cannot "
                          "create projects)",
        "human_once": "supabase.com/dashboard > account > Access "
                      "Tokens > create token; Fly > Sprites > "
                      "Connectors > Add connector > Custom API, "
                      "base URL https://api.supabase.com, paste "
                      "the token on that screen, Access "
                      "configuration: Allow all sprites (or this "
                      "Sprite)",
        "creates": ["organization lookup", "project", "project "
                    "API keys fetched by API"],
        "env_refs": ["SUPABASE_URL", "SUPABASE_ANON_KEY",
                     "SUPABASE_SERVICE_ROLE_KEY", "DATABASE_URL"],
        "docs_url": "https://supabase.com/docs/reference/api",
    },
    "fly": {
        "api": "Fly.io Machines API",
        "base": "https://api.machines.dev/v1",
        "connector_query": "api.machines.dev",
        "connector_kind": "Fly.io Machines API connector",
        "human_once": "Add connector > Fly.io Machines API > scope "
                      "read/write > Generate token > name, base "
                      "URL https://api.machines.dev, generated "
                      "token on the Fly screen > Test connection "
                      "> Access configuration: Allow all sprites "
                      "(or this Sprite)",
        "creates": ["app", "machine", "app secrets from env refs"],
        "env_refs": ["DATABASE_URL", "PORT"],
        "docs_url": "https://fly.io/docs/machines/api/",
    },
    "stripe": {
        "api": "Stripe API (test mode)",
        "base": "https://api.stripe.com/v1",
        "connector_query": "stripe",
        "connector_kind": "ready-made Stripe connector",
        "human_once": "dashboard.stripe.com > Developers > API "
                      "keys (test mode) > paste test secret key on "
                      "the Fly Stripe connector screen > Access "
                      "configuration: allow this Sprite",
        "creates": ["product", "price", "webhook endpoint"],
        "env_refs": ["STRIPE_SECRET_KEY", "STRIPE_WEBHOOK_SECRET",
                     "STRIPE_PRICE_ID"],
        "docs_url": "https://docs.stripe.com/api",
    },
    "cloudflare": {
        "api": "Cloudflare API",
        "base": "https://api.cloudflare.com/client/v4",
        "connector_query": "cloudflare",
        "connector_kind": "ready-made Cloudflare connector",
        "human_once": "dash.cloudflare.com > My Profile > API "
                      "Tokens > scoped token (DNS edit, your zone) "
                      "> paste on the Fly Cloudflare connector "
                      "screen > allow this Sprite",
        "creates": ["DNS record"],
        "env_refs": [],
        "docs_url": "https://developers.cloudflare.com/api/",
    },
    "sentry": {
        "api": "Sentry API",
        "base": "https://sentry.io/api/0",
        "connector_query": "sentry",
        "connector_kind": "ready-made Sentry connector",
        "human_once": "sentry.io > Settings > Auth Tokens > "
                      "create token (project:write) > paste on the "
                      "Fly Sentry connector screen > allow this "
                      "Sprite",
        "creates": ["project", "DSN fetched by API"],
        "env_refs": ["SENTRY_DSN"],
        "docs_url": "https://docs.sentry.io/api/",
    },
    "resend": {
        "api": "Resend API",
        "base": "https://api.resend.com",
        "connector_query": "resend",
        "connector_kind": "ready-made Resend connector",
        "human_once": "resend.com > API Keys > create key > paste "
                      "on the Fly Resend connector screen > allow "
                      "this Sprite (domain DNS records stay the "
                      "human's)",
        "creates": ["domain", "API key"],
        "env_refs": ["RESEND_API_KEY"],
        "docs_url": "https://resend.com/docs/api-reference",
    },
    "vercel": {
        "api": "Vercel API",
        "base": "https://api.vercel.com",
        "connector_query": "vercel",
        "connector_kind": "ready-made Vercel connector",
        "human_once": "vercel.com > Settings > Tokens > create "
                      "token > paste on the Fly Vercel connector "
                      "screen > allow this Sprite",
        "creates": ["project", "env vars from refs", "deployment"],
        "env_refs": ["DATABASE_URL"],
        "docs_url": "https://vercel.com/docs/rest-api",
    },
    "neon": {
        "api": "Neon API",
        "base": "https://console.neon.tech/api/v2",
        "connector_query": "neon",
        "connector_kind": "ready-made Neon connector",
        "human_once": "console.neon.tech > Account settings > API "
                      "keys > create key > paste on the Fly Neon "
                      "connector screen > allow this Sprite",
        "creates": ["project", "database", "connection URI "
                    "fetched by API"],
        "env_refs": ["DATABASE_URL"],
        "docs_url": "https://api-docs.neon.tech/reference",
    },
    "upstash": {
        "api": "Upstash Developer API",
        "base": "https://api.upstash.com/v2",
        "connector_query": "upstash",
        "connector_kind": "ready-made Upstash Redis connector",
        "human_once": "console.upstash.com > Developer API > "
                      "create API key > paste on the Fly Upstash "
                      "connector screen > allow this Sprite",
        "creates": ["Redis database", "REST URL/token fetched "
                    "by API"],
        "env_refs": ["UPSTASH_REDIS_REST_URL",
                     "UPSTASH_REDIS_REST_TOKEN"],
        "docs_url": "https://upstash.com/docs/devops/developer-api",
    },
    "railway": {
        "api": "Railway Public API (GraphQL)",
        "base": "https://backboard.railway.com/graphql/v2",
        "connector_query": "backboard.railway.com",
        "connector_kind": "custom_api (no ready-made Railway "
                          "connector in the Fly list)",
        "human_once": "railway.com > Account Settings > Tokens > "
                      "create token > Fly Custom API, base URL "
                      "https://backboard.railway.com, paste token "
                      "on that screen > allow this Sprite",
        "creates": ["project", "service", "env vars from refs"],
        "env_refs": ["DATABASE_URL", "PORT"],
        "docs_url": "https://docs.railway.com/reference/public-api",
    },
    "inngest": {
        "api": "Inngest (no public management API to create apps)",
        "base": "",
        "connector_query": "inngest",
        "connector_kind": "custom_api for event/signing keys",
        "human_once": "app.inngest.com > create app once > Manage "
                      "> keys > connect keys via Custom API > "
                      "allow this Sprite",
        "creates": [],
        "env_refs": ["INNGEST_EVENT_KEY", "INNGEST_SIGNING_KEY"],
        "docs_url": "https://www.inngest.com/docs",
        "honest_limit": "Inngest apps/keys are created in their "
                        "dashboard; there is no management API "
                        "the agent can call to create them. The "
                        "agent injects the keys by reference once "
                        "connected.",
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
            "creates": spec["creates"],
            "connector": spec["connector_kind"],
            "connected_for_this_sprite": state["connected"],
            "human_once": spec["human_once"],
            "env_refs": spec["env_refs"],
        }
        if "honest_limit" in spec:
            out[service]["honest_limit"] = spec["honest_limit"]
    return out


class ManagementClient:
    """HTTP through a connector gateway. Sends no credential.
    Injectable transport for tests (mock management APIs)."""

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
             form: bool = False):
        if self.transport is not None:
            return self.transport(method, path, payload)
        url = self.gateway + path
        if form:
            data = urllib.parse.urlencode(payload or {}).encode()
            ctype = "application/x-www-form-urlencoded"
        else:
            data = json.dumps(payload).encode() \
                if payload is not None else None
            ctype = "application/json"
        req = urllib.request.Request(
            url, data=data, method=method,
            headers={"Content-Type": ctype,
                     "User-Agent": "hackmas-configurador"})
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
    return {"service": service, "action": action,
            "status": "planned_not_executed", "reason": reason,
            "management_api": spec["api"],
            "human_once": spec["human_once"]}


def provision(service: str, action: str, params: dict | None = None,
              transport=None) -> dict:
    """Create/configure via the service's management API.

    Returns ids/URLs and env REFERENCES (fingerprints). Secret
    values fetched from the API go to the vault only."""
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
    status, result = handler(client, name, params)
    return {"service": service, "action": action, "status": status,
            "management_api": spec["api"], **result}


# --- per-service create/configure handlers -------------------------
# Each returns (status, public_result). Secret values -> vault only.

def _supabase_create_project(client, name, params):
    status, orgs = client.call("GET", "/organizations")
    if status >= 300 or not orgs:
        return "error", {"http": status, "step": "list organizations"}
    org_id = params.get("organization_id") or orgs[0]["id"]
    status, project = client.call("POST", "/projects", {
        "name": name, "organization_id": org_id,
        "region": params.get("region", "sa-east-1"),
        "db_pass": params.get("_db_pass") or _generated_password(),
        "plan": "free"})
    if status >= 300:
        return "error", {"http": status, "step": "create project"}
    ref = project.get("id") or project.get("ref")
    refs = [vault_put("SUPABASE_URL",
                      f"https://{ref}.supabase.co")]
    kstatus, keys = client.call(
        "GET", f"/projects/{ref}/api-keys?reveal=true")
    if kstatus < 300 and isinstance(keys, list):
        for key in keys:
            env = {"anon": "SUPABASE_ANON_KEY",
                   "service_role": "SUPABASE_SERVICE_ROLE_KEY"}.get(
                       key.get("name"))
            if env and key.get("api_key"):
                refs.append(vault_put(env, key["api_key"]))
    return "executed", {"project_ref": ref,
                        "project_status": project.get("status"),
                        "env_refs": refs,
                        "note": "keys fetched by Management API, "
                                "held as references; values never "
                                "printed or logged"}


def _generated_password() -> str:
    import secrets
    return secrets.token_urlsafe(24)


def _fly_create_app(client, name, params):
    org = params.get("org_slug")
    if not org:
        return "error", {"step": "org_slug required (your Fly org, from the manifest)"}
    status, app = client.call("POST", "/v1/apps",
                              {"app_name": name, "org_slug": org})
    if status >= 300:
        return "error", {"http": status, "step": "create app"}
    return "executed", {"app": app.get("name", name),
                        "url": f"https://{name}.fly.dev"}


def _fly_set_secrets_from_refs(client, name, params):
    secrets_payload = {ref: _VAULT[ref]
                       for ref in params.get("refs", [])
                       if ref in _VAULT}
    if not secrets_payload:
        return "error", {"step": "no env refs in vault to inject"}
    status, _ = client.call(
        "POST", f"/v1/apps/{name}/secrets",
        {"secrets": [{"label": k, "value": v}
                     for k, v in secrets_payload.items()]})
    return ("executed" if status < 300 else "error"), {
        "http": status,
        "injected_refs": [{"ref": k,
                           "fingerprint": fingerprint(v)}
                          for k, v in secrets_payload.items()]}


def _stripe_create(client, name, params):
    status, product = client.call(
        "POST", "/products", {"name": name}, form=True)
    if status >= 300:
        return "error", {"http": status, "step": "create product"}
    status, price = client.call("POST", "/prices", {
        "product": product["id"],
        "unit_amount": int(params.get("unit_amount", 1000)),
        "currency": params.get("currency", "brl")}, form=True)
    if status >= 300:
        return "error", {"http": status, "step": "create price"}
    refs = [vault_put("STRIPE_PRICE_ID", price["id"])]
    out = {"product_id": product["id"], "price_id": price["id"],
           "env_refs": refs}
    if params.get("webhook_url"):
        status, hook = client.call("POST", "/webhook_endpoints", {
            "url": params["webhook_url"],
            "enabled_events[]": "checkout.session.completed"},
            form=True)
        if status < 300 and hook.get("secret"):
            out["env_refs"].append(
                vault_put("STRIPE_WEBHOOK_SECRET", hook["secret"]))
            out["webhook_id"] = hook.get("id")
    return "executed", out


def _cloudflare_dns(client, name, params):
    zone = params.get("zone_id")
    if not zone:
        return "error", {"step": "zone_id required (from manifest)"}
    status, rec = client.call(
        "POST", f"/zones/{zone}/dns_records",
        {"type": params.get("type", "CNAME"), "name": name,
         "content": params.get("content", ""), "proxied": True})
    return ("executed" if status < 300 else "error"), {
        "http": status,
        "record_id": (rec.get("result") or {}).get("id")}


def _sentry_create_project(client, name, params):
    org = params.get("org_slug")
    team = params.get("team_slug") or org
    if not org:
        return "error", {"step": "org_slug required (from manifest)"}
    status, project = client.call(
        "POST", f"/teams/{org}/{team}/projects/",
        {"name": name, "platform": params.get("platform", "python")})
    if status >= 300:
        return "error", {"http": status, "step": "create project"}
    slug = project.get("slug", name)
    kstatus, keys = client.call(
        "GET", f"/projects/{org}/{slug}/keys/")
    refs = []
    if kstatus < 300 and keys:
        dsn = (keys[0].get("dsn") or {}).get("public")
        if dsn:
            refs.append(vault_put("SENTRY_DSN", dsn))
    return "executed", {"project": slug, "env_refs": refs}


def _resend_create_domain(client, name, params):
    status, domain = client.call("POST", "/domains",
                                 {"name": name})
    if status >= 300:
        return "error", {"http": status, "step": "create domain"}
    return "executed", {
        "domain_id": domain.get("id"),
        "dns_records_to_add": domain.get("records", []),
        "note": "DNS records are public values; adding them at "
                "the registrar/Cloudflare is a DNS effect, "
                "policy-gated separately"}


def _vercel_create_project(client, name, params):
    status, project = client.call("POST", "/v11/projects",
                                  {"name": name})
    if status >= 300:
        return "error", {"http": status, "step": "create project"}
    return "executed", {"project_id": project.get("id"),
                        "project": project.get("name", name)}


def _neon_create_project(client, name, params):
    status, data = client.call("POST", "/projects",
                               {"project": {"name": name}})
    if status >= 300:
        return "error", {"http": status, "step": "create project"}
    refs = []
    for uri in data.get("connection_uris", []):
        if uri.get("connection_uri"):
            refs.append(vault_put("DATABASE_URL",
                                  uri["connection_uri"]))
            break
    return "executed", {
        "project_id": (data.get("project") or {}).get("id"),
        "env_refs": refs}


def _upstash_create_redis(client, name, params):
    status, data = client.call("POST", "/redis/database", {
        "name": name, "region": params.get("region", "sa-east-1"),
        "tls": True})
    if status >= 300:
        return "error", {"http": status, "step": "create redis"}
    refs = []
    if data.get("endpoint"):
        refs.append(vault_put(
            "UPSTASH_REDIS_REST_URL",
            f"https://{data['endpoint']}"))
    if data.get("rest_token"):
        refs.append(vault_put("UPSTASH_REDIS_REST_TOKEN",
                              data["rest_token"]))
    return "executed", {"database_id": data.get("database_id"),
                        "env_refs": refs}


def _railway_create_project(client, name, params):
    query = ("mutation { projectCreate(input: {name: \"%s\"}) "
             "{ id name } }" % name.replace('"', ""))
    status, data = client.call("POST", "/graphql/v2",
                               {"query": query})
    project = ((data.get("data") or {}).get("projectCreate") or {})
    if status >= 300 or not project:
        return "error", {"http": status, "step": "projectCreate"}
    return "executed", {"project_id": project.get("id"),
                        "project": project.get("name", name)}


_HANDLERS = {
    ("supabase", "create_project"): _supabase_create_project,
    ("fly", "create_app"): _fly_create_app,
    ("fly", "set_secrets_from_refs"): _fly_set_secrets_from_refs,
    ("stripe", "create_checkout_test"): _stripe_create,
    ("cloudflare", "create_dns_record"): _cloudflare_dns,
    ("sentry", "create_project"): _sentry_create_project,
    ("resend", "create_domain"): _resend_create_domain,
    ("vercel", "create_project"): _vercel_create_project,
    ("neon", "create_project"): _neon_create_project,
    ("upstash", "create_redis"): _upstash_create_redis,
    ("railway", "create_project"): _railway_create_project,
}
