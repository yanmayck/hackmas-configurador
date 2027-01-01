"""AI agent layer: detect a project's stack and plan its configuration.

Design (v2): deterministic first, LLM optional.
- `detect_stack()` reads project files (requirements.txt, pyproject.toml,
  package.json, .env.example, README, config) and dependency names.
- `plan_for_project()` maps detected needs to a catalog of services
  (Railway, Fly.io, Stripe, Inngest, Sentry, Resend/email, Cloudflare,
  Supabase, GitHub). Each catalog entry declares: effects, what login /
  connector the *user* must connect, env-var *names* (never values),
  and whether a real executor exists here.
- If GEMINI_API_KEY is present in the environment AND the optional
  `google-genai` SDK is installed, Gemini enriches the plan with a
  short rationale. Without key/SDK everything still works: the plan is
  deterministic and auditable. The key is only ever read from the
  environment (set later by the human on Fly.io), never from chat/code.
- The policy engine (policy.py) authorizes every effect. Configuring
  someone else's accounts is only possible through that person's own
  connectors/OAuth per service; without a connector a step stays
  "planned, needs user login" -- never faked.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from policy import Step

# service -> catalog entry. env = variable NAMES the app will need;
# values are injected by connectors/secret refs, never stored here.
CATALOG: dict[str, dict] = {
    "github": {
        "purpose": "source repo the user connects first (OAuth/connector)",
        "needs_user_login": "GitHub connector (Sprites) or OAuth app",
        "env": [],
        "executor": "real read-only via Sprites connector gateway",
    },
    "railway": {
        "purpose": "app hosting + managed Postgres/Redis alternative",
        "needs_user_login": "Railway account + API token connector",
        "env": ["DATABASE_URL", "PORT"],
        "executor": "planned (needs user connector)",
    },
    "fly": {
        "purpose": "app hosting on Fly.io Machines/Sprites",
        "needs_user_login": "Fly.io account (this Sprite's org)",
        "env": ["DATABASE_URL", "PORT"],
        "executor": "planned (needs user approval + executor)",
    },
    "stripe": {
        "purpose": "checkout/payments, test mode first",
        "needs_user_login": "Stripe account; test keys via connector",
        "env": ["STRIPE_SECRET_KEY", "STRIPE_WEBHOOK_SECRET"],
        "executor": "planned (test-mode effects allowlisted)",
    },
    "inngest": {
        "purpose": "event-driven background jobs (instead of running Redis)",
        "needs_user_login": "Inngest account; event/signing keys via connector",
        "env": ["INNGEST_EVENT_KEY", "INNGEST_SIGNING_KEY"],
        "executor": "planned (needs user connector)",
    },
    "sentry": {
        "purpose": "error tracking / observability",
        "needs_user_login": "Sentry account + org/project DSN",
        "env": ["SENTRY_DSN"],
        "executor": "planned (needs user connector)",
    },
    "resend": {
        "purpose": "transactional email",
        "needs_user_login": "Resend account + verified domain",
        "env": ["RESEND_API_KEY"],
        "executor": "planned (needs user connector)",
    },
    "cloudflare": {
        "purpose": "domain DNS + firewall/WAF in front of the app",
        "needs_user_login": "Cloudflare account + API token connector",
        "env": [],
        "executor": "planned (needs user connector)",
    },
    "supabase": {
        "purpose": "Postgres + auth/storage (database REST via connector)",
        "needs_user_login": "Supabase project; secret key stays in connector",
        "env": ["SUPABASE_URL", "SUPABASE_SECRET_KEY"],
        "executor": "planned (connector reaches DB, not project mgmt)",
    },
}

# dependency / env-name signals -> service the project needs configured
_SIGNALS: list[tuple[str, str]] = [
    (r"\bstripe\b", "stripe"),
    (r"\binngest\b", "inngest"),
    (r"\bsentry", "sentry"),
    (r"\bresend\b", "resend"),
    (r"\bsupabase\b", "supabase"),
    (r"\brailway\b", "railway"),
    (r"\bfly\.io\b|fly\.toml", "fly"),
    (r"\bcloudflare\b|wrangler", "cloudflare"),
    (r"\bpsycopg|sqlalchemy|asyncpg|DATABASE_URL", "supabase"),
    (r"\bfastapi\b|\bflask\b|\bdjango\b|express|next", "railway"),
]

_READ_FILES = ["requirements.txt", "pyproject.toml", "package.json",
               ".env.example", "README.md", "config.json", "fly.toml",
               "railway.json", "wrangler.toml"]


def detect_stack(project_dir: str | Path) -> dict:
    """Read project files; return languages, deps and needed services.
    File contents are untrusted input: they only *suggest* services;
    the policy engine decides what may actually happen."""
    root = Path(project_dir)
    texts: dict[str, str] = {}
    for name in _READ_FILES:
        p = root / name
        if p.is_file():
            texts[name] = p.read_text(encoding="utf-8", errors="ignore")[:20000]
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
                                       texts.get(".env.example", ""), re.M)))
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


# service -> ordered effects the agent would configure
_EFFECTS: dict[str, list[tuple[str, dict]]] = {
    "github": [("whoami", {}), ("list_repos", {"per_page": 5})],
    "railway": [("create_project", {}), ("set_env_ref", {"ref": "DATABASE_URL"}),
                ("deploy", {}), ("health_check", {})],
    "fly": [("create_app", {}), ("create_postgres", {}),
            ("set_secret_ref", {"ref": "DATABASE_URL"}), ("deploy", {}),
            ("health_check", {})],
    "stripe": [("create_product_test", {}), ("create_price_test", {}),
               ("create_webhook_test", {})],
    "inngest": [("create_app", {}), ("set_env_ref", {"ref": "INNGEST_SIGNING_KEY"})],
    "sentry": [("create_project", {}), ("set_env_ref", {"ref": "SENTRY_DSN"})],
    "resend": [("verify_domain", {}), ("set_env_ref", {"ref": "RESEND_API_KEY"})],
    "cloudflare": [("create_dns_record", {"name": "app", "type": "CNAME"}),
                   ("set_worker_env_ref", {"ref": "DATABASE_URL"})],
    "supabase": [("check_connection", {})],
}


def plan_for_project(project_dir: str | Path,
                     description: str = "") -> dict:
    """Stack detection -> typed multi-service plan + honest catalog notes.
    Optional Gemini rationale when key+SDK are present (see below)."""
    stack = detect_stack(project_dir)
    if description:
        for pattern, service in _SIGNALS:
            if re.search(pattern, description, re.I) \
                    and service not in stack["services_needed"]:
                stack["services_needed"].append(service)
    steps: list[Step] = []
    for service in stack["services_needed"]:
        for action, params in _EFFECTS.get(service, []):
            steps.append(Step(service, action, dict(params), source="agent"))
    return {"stack": stack, "steps": steps,
            "catalog": {s: CATALOG[s] for s in stack["services_needed"]},
            "llm": gemini_rationale(stack, description)}


def gemini_rationale(stack: dict, description: str = "") -> dict:
    """Optional Gemini enrichment. Key comes only from the environment
    (GEMINI_API_KEY / GOOGLE_API_KEY, set by the human on Fly.io).
    Absent key or SDK -> deterministic mode, reported honestly."""
    if not (os.environ.get("GEMINI_API_KEY")
            or os.environ.get("GOOGLE_API_KEY")):
        return {"mode": "deterministic",
                "note": "GEMINI_API_KEY not set; plan is deterministic. "
                        "Set it on Fly.io to enable Gemini rationale."}
    try:
        from google import genai  # optional dependency: google-genai
    except ImportError:
        return {"mode": "deterministic",
                "note": "google-genai SDK not installed; "
                        "pip install google-genai to enable Gemini."}
    try:
        client = genai.Client()  # reads GEMINI_API_KEY from environment
        model = os.environ.get("GEMINI_MODEL", "gemini-flash-latest")
        prompt = ("In 3 short sentences, explain the deploy configuration "
                  "order and risks for this project. Never ask for or "
                  f"print secret values. Stack: {json.dumps(stack)} "
                  f"Description: {description}")
        resp = client.models.generate_content(model=model, contents=prompt)
        return {"mode": "gemini", "model": model, "rationale": resp.text}
    except Exception as exc:  # never break the deterministic plan
        return {"mode": "deterministic",
                "note": f"Gemini call failed ({exc}); deterministic plan kept."}
