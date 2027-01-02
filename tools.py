"""Deterministic TOOLS for the agent. No intelligence lives here.

Per the owner's rule: an AI agent without AI makes no sense -- only
its tools should be deterministic. So this module is exactly that:
file reading / stack detection, the service catalog, typed effect
proposals, policy checks, repair, deploy, env rotation and GitHub
reads through the Sprites connector. The LLM brain (agent.py) decides
which tool to call next; policy.py authorizes every effect; nothing
here decides goals, order or strategy on its own.
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from configurator import apply_plan, evaluate, format_plan
from manifest import validate_manifest
from management import MANAGEMENT, management_status, provision
from policy import AuditLog, Step, verdict_to_dict
from plugins import load_plugins, propose_plugin, run_plugin_effect
from prod_tests import run_production_tests
from repair_loop import repair_loop

# Per-service login truth. The agent NEVER creates an account in
# the user's name and NEVER logs in with their password: the human
# logs in once on the official screen and connects the service
# (Sprites connector / OAuth / API key pasted on that screen, never
# in chat or code); only then can the agent act, through the
# gateway, inside policy. Without that connection the agent can
# plan and explain, but cannot configure the user's account.
_CONN = "https://fly.io/dashboard/<your-org>/sprites/connectors/new"
CATALOG: dict[str, dict] = {
    "github": {
        "purpose": "source repo the user connects first",
        "needs_user_login": "GitHub connector (Sprites) or OAuth",
        "login_method": "Sprites connector, OAuth: human opens the "
                        "setup URL, signs in to GitHub, authorizes; "
                        "key/token stays outside the Sprite",
        "setup_url": _CONN + "?type=github&sprite=<sprite-name>",
        "docs_url": "https://docs.github.com/en/rest",
        "where_to_get_it": "no key to copy: OAuth consent screen",
        "can_without_login": "plan; read public info",
        "cannot_without_login": "read/write the user's repos",
        "env": [], "executor": "real read-only via connector",
        "executor_status": "real"},
    "gemini": {
        "purpose": "the agent's brain (LLM)",
        "needs_user_login": "Google Gemini connector (Sprites)",
        "login_method": "Sprites connector: human gets a free key "
                        "at aistudio.google.com/apikey and pastes it "
                        "ONLY on the official Fly setup screen; key "
                        "stays outside the Sprite",
        "setup_url": _CONN + "?type=gemini&sprite=<sprite-name>",
        "docs_url": "https://ai.google.dev/gemini-api/docs",
        "where_to_get_it": "aistudio.google.com/apikey (free tier)",
        "can_without_login": "nothing: agent refuses to run "
                             "instead of faking intelligence",
        "cannot_without_login": "think/decide at all",
        "env": ["GEMINI_API_KEY"],
        "executor": "real via connector gateway once connected "
                    "(fallback: GEMINI_API_KEY env + google-genai)",
        "executor_status": "real_once_connected"},
    "railway": {
        "purpose": "app hosting + managed Postgres",
        "needs_user_login": "Railway account + token connector",
        "login_method": "no ready-made Railway connector in "
                        "the Fly list (checked 2027-01-02 via "
                        "sprite-env connectors list): human creates "
                        "an ACCOUNT token (or WORKSPACE token + "
                        "workspaceId in the manifest; project "
                        "tokens cannot create projects) in Account "
                        "Settings > Tokens and connects it via "
                        "custom_api, base "
                        "https://backboard.railway.com",
        "setup_url": _CONN + "?type=custom_api&sprite=<sprite-name>",
        "docs_url": "https://docs.railway.com/reference/public-api",
        "where_to_get_it": "railway.com > Account Settings > Tokens",
        "can_without_login": "plan effects and env names",
        "cannot_without_login": "create project/deploy/set env",
        "env": ["DATABASE_URL", "PORT"],
        "executor": "create_project/create_service/set_env_ref "
                    "wired via GraphQL variables and "
                    "mock-tested, planned_not_executed until "
                    "connected; deploy not wired yet (honest "
                    "planned, never faked)",
        "executor_status": "real_once_connected"},
    "fly": {
        "purpose": "app hosting on Fly.io Machines/Sprites",
        "needs_user_login": "Fly.io account (this Sprite's org)",
        "login_method": "Add connector > Fly.io Machines API > "
                        "choose scope read-only or read/write "
                        "(deploy needs read/write) > Generate "
                        "token > name/description, base URL "
                        "https://api.machines.dev, generated "
                        "access token on the Fly screen only > "
                        "test URL /v1/apps?org_slug=<org> > Test "
                        "connection > Access configuration allow "
                        "the Sprite",
        "setup_url": _CONN + "?type=custom_api&sprite=<sprite-name>",
        "docs_url": "https://fly.io/docs/machines/api/",
        "where_to_get_it": "generated on the Fly connector screen "
                           "(Generate token); never copy it into "
                           "chat/code/GitHub",
        "can_without_login": "deploy as supervised Sprite service "
                             "(already authorized, real)",
        "cannot_without_login": "call the Machines API until the "
                                "Fly.io Machines connector is "
                                "connected and allowed for this "
                                "Sprite",
        "env": ["DATABASE_URL", "PORT"],
        "executor": "real read-only list_apps via Machines API "
                    "connector once connected; create_app / "
                    "create_machine / set_secrets_from_refs "
                    "wired to the Machines API and mock-tested, "
                    "planned_not_executed until the connector "
                    "is connected+allowed (no URL reported "
                    "without machine + IP); Sprite-service "
                    "deploy is real",
        "executor_status": "real_once_connected"},
    "stripe": {
        "purpose": "checkout/payments, test mode first",
        "needs_user_login": "Stripe account; test keys via connector",
        "login_method": "ready-made Sprites connector (choose "
                        "Stripe in the dashboard list; nothing to "
                        "download/install): human copies the TEST "
                        "secret key from Developers > API keys and "
                        "pastes it on the Fly connector screen; live "
                        "keys/KYB are the human's, never the agent's",
        "setup_url": _CONN + "?type=stripe&sprite=<sprite-name>",
        "docs_url": "https://docs.stripe.com/api",
        "where_to_get_it": "dashboard.stripe.com > Developers > "
                           "API keys (test mode)",
        "can_without_login": "plan product/price/webhook effects",
        "cannot_without_login": "create anything in Stripe",
        "env": ["STRIPE_SECRET_KEY", "STRIPE_WEBHOOK_SECRET"],
        "executor": "planned (test-mode effects allowlisted)",
        "executor_status": "planned"},
    "inngest": {
        "purpose": "event-driven jobs instead of running Redis",
        "needs_user_login": "Inngest account; keys via connector",
        "login_method": "no ready-made Inngest connector in "
                        "the Fly list (checked 2027-01-02 via "
                        "sprite-env connectors list) and no "
                        "management API creates apps/keys: human "
                        "creates app+environment once, gets "
                        "event/signing keys from the Manage page "
                        "and connects them via custom_api; the "
                        "agent injects keys by reference and the "
                        "deployed app syncs itself via its serve "
                        "endpoint (partial management only)",
        "setup_url": _CONN + "?type=custom_api&sprite=<sprite-name>",
        "docs_url": "https://www.inngest.com/docs",
        "where_to_get_it": "app.inngest.com > app > Manage > keys",
        "can_without_login": "plan env injection + app sync",
        "cannot_without_login": "create app/environment/key "
                                "(no such management API)",
        "env": ["INNGEST_EVENT_KEY", "INNGEST_SIGNING_KEY"],
        "executor": "partial management only: env-by-reference + "
                    "serve-endpoint sync; create app/key is "
                    "planned_not_executed with the honest "
                    "dashboard step, never faked",
        "executor_status": "planned"},
    "sentry": {
        "purpose": "error tracking / observability",
        "needs_user_login": "Sentry account + org/project DSN",
        "login_method": "ready-made Sprites connector (choose "
                        "Sentry in the dashboard list; nothing to "
                        "download/install): human creates an auth "
                        "token (Settings > Auth Tokens, scopes "
                        "project:write + project:read), pastes it "
                        "on the Fly connector screen; manifest "
                        "names org_slug AND team_slug; agent "
                        "creates the project and fetches the DSN",
        "setup_url": _CONN + "?type=sentry&sprite=<sprite-name>",
        "docs_url": "https://docs.sentry.io/api/",
        "where_to_get_it": "sentry.io > Settings > Auth Tokens; "
                           "DSN in project Settings > Client Keys",
        "can_without_login": "plan project/env effects",
        "cannot_without_login": "create project or set DSN",
        "env": ["SENTRY_DSN"],
        "executor": "planned (needs user connector)",
        "executor_status": "planned"},
    "resend": {
        "purpose": "transactional email",
        "needs_user_login": "Resend account + verified domain",
        "login_method": "ready-made Sprites connector (choose "
                        "Resend in the dashboard list; nothing to "
                        "download/install): human creates a "
                        "FULL_ACCESS API key (sending_access "
                        "cannot manage domains/keys) and connects "
                        "it officially; agent creates domain, "
                        "triggers verification and mints a "
                        "restricted sending_access key for the app",
        "setup_url": _CONN + "?type=resend&sprite=<sprite-name>",
        "docs_url": "https://resend.com/docs/api-reference",
        "where_to_get_it": "resend.com > API Keys",
        "can_without_login": "plan domain/env effects",
        "cannot_without_login": "verify domain or send email",
        "env": ["RESEND_API_KEY"],
        "executor": "planned (needs user connector)",
        "executor_status": "planned"},
    "cloudflare": {
        "purpose": "domain DNS + firewall/WAF",
        "needs_user_login": "Cloudflare account + token connector",
        "login_method": "ready-made Sprites connector (choose "
                        "Cloudflare in the dashboard list; nothing to "
                        "download/install): human creates a "
                        "scoped API token (My Profile > API Tokens, "
                        "DNS edit for their zone only), connects it "
                        "on the Fly connector screen; buying a domain is "
                        "always the human's",
        "setup_url": _CONN + "?type=cloudflare&sprite=<sprite-name>",
        "docs_url": "https://developers.cloudflare.com/api/",
        "where_to_get_it": "dash.cloudflare.com > My Profile > "
                           "API Tokens",
        "can_without_login": "plan DNS records",
        "cannot_without_login": "change DNS/firewall",
        "env": [], "executor": "planned (needs user connector)",
        "executor_status": "planned"},
    "supabase": {
        "purpose": "Postgres + auth/storage",
        "needs_user_login": "Supabase Management API token "
                            "(account access token), connected via "
                            "Custom API -- NOT the ready-made "
                            "Supabase Database connector, which "
                            "only reaches an existing project's "
                            "database and cannot create projects",
        "login_method": "human creates an access token at "
                        "supabase.com/dashboard > account > Access "
                        "Tokens, then Fly > Connectors > Add "
                        "connector > Custom API, base URL "
                        "https://api.supabase.com/v1 (exact base, "
                        "/v1 included), paste token on "
                        "that screen, Access configuration allow "
                        "this Sprite",
        "setup_url": _CONN + "?type=custom_api&sprite=<sprite-name>",
        "docs_url": "https://supabase.com/docs/reference/api",
        "where_to_get_it": "supabase.com/dashboard > account > "
                           "Access Tokens",
        "can_without_login": "plan project creation",
        "cannot_without_login": "create project or fetch keys",
        "env": ["SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY",
                "SUPABASE_SECRET_KEY", "SUPABASE_ANON_KEY",
                "SUPABASE_SERVICE_ROLE_KEY", "DATABASE_URL"],
        "executor": "real via Management API once the Custom "
                    "API connector is connected: creates project "
                    "(organization_slug + region_selection), "
                    "polls health to ACTIVE_HEALTHY, fetches/"
                    "creates publishable/secret keys by API, "
                    "applies schema+RLS migrations, injects by "
                    "reference; mock-tested, executed only with "
                    "resource + keys in vault",
        "executor_status": "real_once_connected"},
    "vercel": {
        "purpose": "frontend/full-stack hosting",
        "needs_user_login": "Vercel token via ready-made connector",
        "login_method": "vercel.com > Settings > Tokens, paste "
                        "on the Fly Vercel connector screen, allow "
                        "this Sprite",
        "setup_url": _CONN + "?type=vercel&sprite=<sprite-name>",
        "docs_url": "https://vercel.com/docs/rest-api",
        "where_to_get_it": "vercel.com > Settings > Tokens",
        "can_without_login": "plan project/env effects",
        "cannot_without_login": "create project/deploy",
        "env": ["DATABASE_URL"],
        "executor": "real via Vercel API once connected",
        "executor_status": "real_once_connected"},
    "neon": {
        "purpose": "serverless Postgres",
        "needs_user_login": "Neon API key via ready-made connector",
        "login_method": "console.neon.tech > Account settings > "
                        "API keys: PERSONAL key (or org key + "
                        "org_id in the manifest; project-scoped "
                        "keys cannot create projects), paste on "
                        "the Fly Neon connector screen, allow "
                        "this Sprite",
        "setup_url": _CONN + "?type=neon&sprite=<sprite-name>",
        "docs_url": "https://api-docs.neon.tech/reference",
        "where_to_get_it": "console.neon.tech > API keys",
        "can_without_login": "plan database creation",
        "cannot_without_login": "create project/database",
        "env": ["DATABASE_URL"],
        "executor": "real via Neon API once connected: creates "
                    "project, fetches connection URI by API",
        "executor_status": "real_once_connected"},
    "upstash": {
        "purpose": "serverless Redis",
        "needs_user_login": "Upstash Developer API key (not "
                            "read-only) via Custom API Basic "
                            "auth",
        "login_method": "console.upstash.com > Developer API > "
                        "create a non-read-only key; Fly > Add "
                        "connector > Custom API, base "
                        "https://api.upstash.com/v2, HTTP Basic "
                        "email:API-key entered only on that "
                        "screen, allow this Sprite (ready-made "
                        "Redis connector is data-plane only)",
        "setup_url": _CONN + "?type=custom_api&sprite=<sprite-name>",
        "docs_url": "https://upstash.com/docs/devops/developer-api",
        "where_to_get_it": "console.upstash.com > Developer API",
        "can_without_login": "plan Redis creation",
        "cannot_without_login": "create database",
        "env": ["UPSTASH_REDIS_REST_URL",
                "UPSTASH_REDIS_REST_TOKEN"],
        "executor": "real via Upstash Developer API once "
                    "connected",
        "executor_status": "real_once_connected"},
    "sprite": {
        "purpose": "deploy repaired app as supervised service",
        "needs_user_login": "this Sprite (already authorized)",
        "login_method": "already running here; no extra login",
        "setup_url": "",
        "docs_url": "https://docs.sprites.dev",
        "where_to_get_it": "n/a",
        "can_without_login": "deploy + env config/rotation + "
                             "public health (real, policy-gated)",
        "cannot_without_login": "n/a",
        "env": ["DEMO_API_KEY", "PORT"],
        "executor": "real (deploy.py, policy-gated)",
        "executor_status": "real"},
}

# Management-API truth merged in: which API CREATES/configures,
# what the human connects once. This is the catalog's spine.
for _svc, _spec in MANAGEMENT.items():
    if _svc in CATALOG:
        CATALOG[_svc].update({
            "management_api": _spec["api"],
            "gateway_base_url": _spec["gateway_base_url"],
            "official_source": _spec["official_source"],
            "creates_via_api": _spec["creates"],
            "human_once": _spec["human_once"],
            "connector_kind": _spec["connector_kind"]})
        for _extra in ("honest_limit", "partial_management",
                       "not_wired"):
            if _extra in _spec:
                CATALOG[_svc][_extra] = _spec[_extra]

_SIGNALS: list[tuple[str, str]] = [
    (r"\bstripe\b", "stripe"), (r"\binngest\b", "inngest"),
    (r"\bsentry", "sentry"), (r"\bresend\b", "resend"),
    (r"\bsupabase\b", "supabase"), (r"\brailway\b", "railway"),
    (r"\bfly\.io\b|fly\.toml", "fly"),
    (r"\bcloudflare\b|wrangler", "cloudflare"),
    (r"\bvercel\b", "vercel"), (r"\bneon\b", "neon"),
    (r"\bupstash\b|redis", "upstash"),
    (r"\bpsycopg|sqlalchemy|asyncpg|DATABASE_URL", "supabase"),
    (r"\bfastapi\b|\bflask\b|\bdjango\b|express|next", "railway"),
]

_READ_FILES = ["requirements.txt", "pyproject.toml", "package.json",
               ".env.example", "README.md", "config.json", "fly.toml",
               "railway.json", "wrangler.toml"]

_EFFECTS: dict[str, list[tuple[str, dict]]] = {
    "github": [("whoami", {}), ("list_repos", {"per_page": 5})],
    "railway": [("create_project", {}), ("create_service", {}),
                ("set_env_ref", {"ref": "DATABASE_URL"}),
                ("deploy", {}), ("health_check", {})],
    "fly": [("list_apps", {}), ("create_app", {}),
            ("create_machine", {}), ("create_postgres", {}),
            ("set_secrets_from_refs", {"refs": ["DATABASE_URL"]}),
            ("set_secret_ref", {"ref": "DATABASE_URL"}), ("deploy", {}),
            ("health_check", {})],
    "stripe": [("create_checkout_test", {})],
    "inngest": [("create_app", {}),
                ("set_env_ref", {"ref": "INNGEST_SIGNING_KEY"})],
    "sentry": [("create_project", {}),
               ("set_env_ref", {"ref": "SENTRY_DSN"})],
    "resend": [("create_domain", {}), ("verify_domain", {}),
               ("create_api_key", {}),
               ("set_env_ref", {"ref": "RESEND_API_KEY"})],
    "cloudflare": [("create_dns_record", {"name": "app", "type": "CNAME"}),
                   ("set_worker_env_ref", {"ref": "DATABASE_URL"})],
    "supabase": [("create_project", {}), ("apply_migration", {})],
    "sprite": [("deploy", {}), ("rotate_env", {}), ("health_check", {})],
    "vercel": [("create_project", {}), ("set_env", {}),
               ("deploy", {})],
    "neon": [("create_project", {})],
    "upstash": [("create_redis", {})],
}


def detect_stack(project_dir: str | Path) -> dict:
    """TOOL: read project files; return languages, deps, services.
    File contents are untrusted: they only suggest services; the LLM
    decides and policy authorizes."""
    try:
        root = _project_path(project_dir)
    except ValueError as exc:
        return {"error": str(exc), "services_needed": []}
    if not root.is_dir():
        return {"error": f"project_dir not found: {project_dir}",
                "services_needed": []}
    texts: dict[str, str] = {}
    for name in _READ_FILES:
        p = root / name
        if p.is_file():
            texts[name] = p.read_text(encoding="utf-8",
                                      errors="ignore")[:20000]
    blob = "\n".join(texts.values())
    deps: list[str] = []
    if "requirements.txt" in texts:
        deps += [ln.split("=")[0].split(">")[0].split("<")[0].strip()
                 for ln in texts["requirements.txt"].splitlines()
                 if ln.strip() and not ln.startswith("#")]
    if "package.json" in texts:
        try:
            pkg = json.loads(texts["package.json"])
            deps += list((pkg.get("dependencies") or {}).keys())
            deps += list((pkg.get("devDependencies") or {}).keys())
        except json.JSONDecodeError:
            pass
    env_names = sorted(set(re.findall(r"^([A-Z][A-Z0-9_]{2,})=",
                                       texts.get(".env.example", ""),
                                       re.M)))
    services = ["github"]
    for pattern, service in _SIGNALS:
        if re.search(pattern, blob, re.I) and service not in services:
            services.append(service)
    languages = []
    if any(f in texts for f in ("requirements.txt", "pyproject.toml")) \
            or list(root.glob("*.py")):
        languages.append("python")
    if "package.json" in texts or list(root.glob("*.ts")) \
            or list(root.glob("*.js")):
        languages.append("javascript/typescript")
    return {"files_read": sorted(texts), "languages": languages,
            "dependencies": sorted(set(deps)), "env_names": env_names,
            "services_needed": services}


def catalog_for(services: list[str]) -> dict:
    """TOOL: honest catalog notes (login needed, executor reality)."""
    return {s: CATALOG[s] for s in services if s in CATALOG}


def propose_effects(services: list[str]) -> list[dict]:
    """TOOL: typed effect proposals for services. A menu, not a plan:
    the LLM chooses which of these to actually request, in what order,
    and policy authorizes each one."""
    out = []
    for service in services:
        for action, params in _EFFECTS.get(service, []):
            out.append({"service": service, "action": action,
                        "params": dict(params)})
    return out


def _steps(raw: list[dict]) -> list[Step]:
    if not isinstance(raw, list):
        raise ValueError("steps must be a list of "
                         "{service, action, params}")
    steps = []
    for i, s in enumerate(raw):
        if not isinstance(s, dict) or not s.get("service") \
                or not s.get("action"):
            raise ValueError(
                f"steps[{i}] must be {{service, action, params}}")
        params = s.get("params") or {}
        if not isinstance(params, dict):
            raise ValueError(f"steps[{i}].params must be an object")
        steps.append(Step(str(s["service"]), str(s["action"]),
                          dict(params), source="llm"))
    return steps


def _project_path(project_dir) -> Path:
    """Project dirs stay inside the working tree: the LLM must not
    point repair/deploy/detect at /etc or another tenant's files."""
    root = Path.cwd().resolve()
    path = (root / str(project_dir)).resolve() \
        if not Path(str(project_dir)).is_absolute() \
        else Path(str(project_dir)).resolve()
    if path != root and root not in path.parents:
        raise ValueError(
            "project_dir must be inside the working directory")
    return path


def tool_policy_check(steps: list[dict], approved: bool = False) -> dict:
    verdicts = evaluate(_steps(steps), approved=approved)
    return {"plan": format_plan(verdicts),
            "verdicts": [verdict_to_dict(v) for v in verdicts]}


def tool_apply(steps: list[dict], approved: bool = False,
               audit: AuditLog | None = None) -> dict:
    """Execute policy-allowed effects with real executors (GitHub
    read-only via connector); the rest reported planned_not_executed."""
    return {"results": apply_plan(_steps(steps), approved=approved,
                                  audit=audit or AuditLog())}


def tool_repair(project_dir: str = "sample_project",
                max_attempts: int = 5) -> dict:
    try:
        max_attempts = max(1, min(10, int(max_attempts)))
    except (TypeError, ValueError):
        max_attempts = 5
    try:
        work = _project_path(project_dir)
    except ValueError as exc:
        return {"status": "denied", "error": str(exc)}
    if not work.is_dir():
        return {"status": "error",
                "error": f"project_dir not found: {project_dir}"}
    if work.name == "sample_project":
        work = Path.cwd() / "sample_project_work"
        if work.exists():
            shutil.rmtree(work)
        shutil.copytree(Path.cwd() / "sample_project", work)
    lines: list[str] = []
    result = repair_loop(work, max_attempts=int(max_attempts),
                         log=lines.append)
    return {"project_dir": str(work), "log": lines, "result": result}


def tool_deploy(project_dir: str = "sample_project_work",
                approved: bool = False) -> dict:
    if not shutil.which("sprite-env"):
        return {"status": "unavailable",
                "note": "sprite-env not found (not inside a Sprite); "
                        "deploy not faked"}
    # Never deploy the deliberately broken original: repair
    # first (idempotent), deploy the repaired copy.
    repaired = tool_repair(project_dir)
    work_dir = repaired.get("project_dir", project_dir)
    from deploy import deploy
    result = deploy(Path(work_dir), approved=approved,
                    audit=AuditLog("audit.jsonl"))
    return {"status": "deployed", **result}


def tool_validate_manifest(manifest: dict, approved: bool = False) -> dict:
    """TOOL: validate a coding-agent handoff manifest (secret values
    rejected, never logged). Grants no approval, skips no policy."""
    return {"manifest": validate_manifest(manifest, approved=approved)}


def tool_production_tests(base_url: str, tests: list,
                          approved: bool = False) -> dict:
    """TOOL: run manifest-declared production tests against the
    public URL. Green run = verified online; red = back to brain."""
    return run_production_tests(base_url, tests, approved=approved,
                                log=lambda *a: None)


def tool_deploy_and_verify(project_dir: str = "sample_project_work",
                           approved: bool = False,
                           tests: list | None = None) -> dict:
    """TOOL: deploy, then run production tests on the public URL.

    One loop, owner's design: deploy -> production tests -> failed?
    the failure is the observation the brain diagnoses/fixes from
    (repair, redeploy, retest). Only a green run is delivered as
    verified online."""
    # Deploy the repaired copy, never the deliberately broken
    # original: repair first (idempotent), then deploy its output.
    repaired = tool_repair(project_dir)
    work_dir = repaired.get("project_dir", project_dir)
    deployed = tool_deploy(work_dir, approved=approved)
    if deployed.get("status") != "deployed":
        return deployed
    public_url = deployed.get("public_url", "")
    if not tests:
        return {**deployed, "status": "deployed_unverified",
                "note": "no production tests declared in the "
                        "manifest; health alone does not prove "
                        "the app works"}
    verification = run_production_tests(
        public_url, tests, approved=approved, log=lambda *a: None)
    return {**deployed,
            "status": ("verified_online" if verification["passed"]
                       else "tests_failed"),
            "production_tests": verification,
            "next_step": ("deliver the verified URL"
                          if verification["passed"] else
                          "diagnose from production_tests results, "
                          "repair, redeploy, retest -- do not "
                          "deliver as online")}


def tool_research_service(service: str) -> dict:
    """TOOL: how to log in / connect a service, from the catalog's
    official docs. Unknown service -> gap recorded + plugin draft
    proposal path. This runtime has no web-search tool, so nothing
    is invented: unknown means update task, not a fake API."""
    key = str(service).lower()
    if key in CATALOG:
        return {"service": key, "known": True, **CATALOG[key]}
    return {"service": key, "known": False,
            "note": "not in catalog and no web-search tool in this "
                    "runtime; call propose_plugin with the "
                    "official docs URL, or file the update task",
            "next_step": "propose_plugin(service, purpose, "
                         "docs_url=<official https docs>)"}


def tool_propose_plugin(args: dict) -> dict:
    """TOOL: draft a plugin for a new service (self-improvement
    with a brake: draft never executes, human approves)."""
    return propose_plugin(
        str(args.get("service", "")), str(args.get("purpose", "")),
        str(args.get("docs_url", "")),
        str(args.get("login_method", "")),
        list(args.get("effects") or []) or None,
        list(args.get("env_names") or []) or None)


def tool_list_plugins() -> dict:
    """TOOL: approved plugins (executable) vs drafts (never run)."""
    return load_plugins()


def tool_run_plugin_effect(args: dict) -> dict:
    """TOOL: run one declared effect of an APPROVED plugin.
    Drafts are denied here too; approval of plugins is a human
    action and is deliberately not a tool."""
    return run_plugin_effect(dict(args.get("plugin") or {}),
                             str(args.get("action", "")),
                             approved=bool(args.get("approved")))



# Effects already executed in this process, so a sequence like
# supabase.create_project -> supabase.apply_migration satisfies
# policy prerequisites across separate tool calls.
_PROVISION_DONE: set = set()
_EXISTING_ID_PARAMS = ("project_ref", "project_id", "domain_id",
                       "app", "app_name", "service_id")


def tool_provision(service: str, action: str,
                   params: dict | None = None,
                   approved: bool = False) -> dict:
    """TOOL: create/configure via the service's MANAGEMENT API
    (Supabase Management, Fly Machines, Stripe, ...). Policy first:
    paid/visible creation needs human approval. Secret values
    fetched by API return only as env references + fingerprints.
    Naming an existing resource id (project_ref/project_id/
    domain_id/app) satisfies the create prerequisite: the resource
    already exists, whoever created it."""
    from policy import PREREQUISITES, Step, check_step
    params = dict(params or {})
    step = Step(service, action, params, source="llm")
    done = set(_PROVISION_DONE)
    if any(params.get(k) for k in _EXISTING_ID_PARAMS):
        done |= PREREQUISITES.get((service, action), set())
    verdict = check_step(step, done, approved=approved)
    if not verdict.allowed:
        return {"status": "denied", "reason": verdict.reason,
                "redirect": verdict.redirect}
    result = provision(service, action, params)
    if result.get("status") == "executed":
        _PROVISION_DONE.add((service, action))
    return result


def tool_management_status() -> dict:
    """TOOL: per service, which management API creates/configures,
    whether its connector is connected+allowed for this Sprite,
    and the one human step if not."""
    return management_status()


def tool_status() -> dict:
    import os
    from policy import ALLOWLIST
    return {
        "allowlist": {k: sorted(v) for k, v in ALLOWLIST.items()},
        "llm_env_key_present": bool(os.environ.get("GEMINI_API_KEY")
                                    or os.environ.get("GOOGLE_API_KEY")),
        "note": "Credentials live in Sprites connectors, outside this "
                "machine; only the Gemini key name presence is reported, "
                "never any value.",
    }


# Tool registry the LLM brain may call. name -> (fn, description, args)
TOOLS: dict[str, dict] = {
    "detect_stack": {
        "fn": lambda a: detect_stack(a.get("project_dir",
                                           "sample_project")),
        "description": "Read project files; languages, deps, env names, "
                       "services needed.",
        "args": {"project_dir": "string"}},
    "catalog": {
        "fn": lambda a: catalog_for(list(a.get("services") or [])),
        "description": "Per-service purpose, user login/connector "
                       "needed, env names, executor reality.",
        "args": {"services": "list[string]"}},
    "propose_effects": {
        "fn": lambda a: {"effects": propose_effects(
            list(a.get("services") or []))},
        "description": "Typed effect menu for services. You choose; "
                       "policy authorizes.",
        "args": {"services": "list[string]"}},
    "policy_check": {
        "fn": lambda a: tool_policy_check(list(a.get("steps") or []),
                                          bool(a.get("approved"))),
        "description": "Policy verdicts for steps, executes nothing.",
        "args": {"steps": "list[{service,action,params}]",
                 "approved": "bool (human approval)"}},
    "apply": {
        "fn": lambda a: tool_apply(list(a.get("steps") or []),
                                   bool(a.get("approved"))),
        "description": "Execute allowed effects (GitHub real via "
                       "connector; others planned_not_executed).",
        "args": {"steps": "list[{service,action,params}]",
                 "approved": "bool (human approval)"}},
    "repair": {
        "fn": lambda a: tool_repair(a.get("project_dir",
                                          "sample_project"),
                                    int(a.get("max_attempts", 5))),
        "description": "Repair loop: verify/diagnose/policy-gated fix "
                       "until healthy or ceiling.",
        "args": {"project_dir": "string", "max_attempts": "int"}},
    "deploy": {
        "fn": lambda a: tool_deploy(a.get("project_dir",
                                          "sample_project_work"),
                                    bool(a.get("approved"))),
        "description": "Real deploy as supervised Sprite service + env "
                       "config + demo env rotation + public health. "
                       "Needs human approval.",
        "args": {"project_dir": "string",
                 "approved": "bool (human approval)"}},
    "validate_manifest": {
        "fn": lambda a: tool_validate_manifest(
            dict(a.get("manifest") or {}), bool(a.get("approved"))),
        "description": "Validate a coding-agent handoff manifest "
                       "(secret values rejected). Grants no approval.",
        "args": {"manifest": "object", "approved": "bool"}},
    "production_tests": {
        "fn": lambda a: tool_production_tests(
            str(a.get("base_url", "")), list(a.get("tests") or []),
            bool(a.get("approved"))),
        "description": "Run manifest-declared production tests "
                       "against the public URL; green = verified "
                       "online, red = diagnose/fix/redeploy.",
        "args": {"base_url": "string", "tests": "list[test]",
                 "approved": "bool"}},
    "deploy_and_verify": {
        "fn": lambda a: tool_deploy_and_verify(
            a.get("project_dir", "sample_project_work"),
            bool(a.get("approved")), list(a.get("tests") or [])),
        "description": "Real deploy + production tests on the "
                       "public URL in one loop; only green is "
                       "verified_online. Needs human approval.",
        "args": {"project_dir": "string", "approved": "bool",
                 "tests": "list[test] from the manifest"}},
    "research_service": {
        "fn": lambda a: tool_research_service(
            str(a.get("service", ""))),
        "description": "How the human logs in/connects a service "
                       "(official docs/setup URLs, executor "
                       "reality). Unknown service = gap + plugin "
                       "proposal path, never an invented API.",
        "args": {"service": "string"}},
    "propose_plugin": {
        "fn": lambda a: tool_propose_plugin(a),
        "description": "Draft a declarative plugin for a service "
                       "not in the catalog. Draft NEVER executes; "
                       "human approval + green tests promote it. "
                       "No official docs URL = update task only.",
        "args": {"service": "string", "purpose": "string",
                 "docs_url": "official https docs URL",
                 "login_method": "string",
                 "effects": "list[{action,kind,description}]",
                 "env_names": "list[string]"}},
    "list_plugins": {
        "fn": lambda a: tool_list_plugins(),
        "description": "Approved plugins vs drafts (drafts are "
                       "never executable).",
        "args": {}},
    "run_plugin_effect": {
        "fn": lambda a: tool_run_plugin_effect(a),
        "description": "Run one declared effect of an approved "
                       "plugin; drafts/undeclared denied, write "
                       "effects need human approval.",
        "args": {"plugin": "approved plugin manifest object",
                 "action": "string", "approved": "bool"}},
    "provision": {
        "fn": lambda a: tool_provision(
            str(a.get("service", "")), str(a.get("action", "")),
            dict(a.get("params") or {}), bool(a.get("approved"))),
        "description": "Create/configure via MANAGEMENT API: "
                       "supabase.create_project/apply_migration, "
                       "fly.create_app/create_machine/"
                       "set_secrets_from_refs, "
                       "stripe.create_checkout_test (test mode "
                       "only), cloudflare.create_dns_record, "
                       "sentry.create_project (org_slug+"
                       "team_slug), resend.create_domain/"
                       "verify_domain/create_api_key, "
                       "vercel.create_project/set_env/deploy, "
                       "neon.create_project, "
                       "upstash.create_redis, "
                       "railway.create_project/create_service/"
                       "set_env_ref. Executed only with resource "
                       "+ promised key in vault; keys return as "
                       "env refs+fingerprints only. Needs human "
                       "approval.",
        "args": {"service": "string", "action": "string",
                 "params": "object (names/ids only, never secret "
                           "values)", "approved": "bool"}},
    "management_status": {
        "fn": lambda a: tool_management_status(),
        "description": "Which management API creates/configures "
                       "each service, connector connected+allowed "
                       "for this Sprite?, human step if not.",
        "args": {}},
    "status": {
        "fn": lambda a: tool_status(),
        "description": "Allowlist + whether LLM key is configured "
                       "(presence only).",
        "args": {}},
}
