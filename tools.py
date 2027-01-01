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
from policy import AuditLog, Step, verdict_to_dict
from repair_loop import repair_loop

CATALOG: dict[str, dict] = {
    "github": {"purpose": "source repo the user connects first",
               "needs_user_login": "GitHub connector (Sprites) or OAuth",
               "env": [], "executor": "real read-only via connector"},
    "railway": {"purpose": "app hosting + managed Postgres",
                "needs_user_login": "Railway account + token connector",
                "env": ["DATABASE_URL", "PORT"],
                "executor": "planned (needs user connector)"},
    "fly": {"purpose": "app hosting on Fly.io Machines/Sprites",
            "needs_user_login": "Fly.io account (this Sprite's org)",
            "env": ["DATABASE_URL", "PORT"],
            "executor": "planned (needs user approval + executor)"},
    "stripe": {"purpose": "checkout/payments, test mode first",
               "needs_user_login": "Stripe account; test keys via connector",
               "env": ["STRIPE_SECRET_KEY", "STRIPE_WEBHOOK_SECRET"],
               "executor": "planned (test-mode effects allowlisted)"},
    "inngest": {"purpose": "event-driven jobs instead of running Redis",
                "needs_user_login": "Inngest account; keys via connector",
                "env": ["INNGEST_EVENT_KEY", "INNGEST_SIGNING_KEY"],
                "executor": "planned (needs user connector)"},
    "sentry": {"purpose": "error tracking / observability",
               "needs_user_login": "Sentry account + org/project DSN",
               "env": ["SENTRY_DSN"],
               "executor": "planned (needs user connector)"},
    "resend": {"purpose": "transactional email",
               "needs_user_login": "Resend account + verified domain",
               "env": ["RESEND_API_KEY"],
               "executor": "planned (needs user connector)"},
    "cloudflare": {"purpose": "domain DNS + firewall/WAF",
                   "needs_user_login": "Cloudflare account + token connector",
                   "env": [], "executor": "planned (needs user connector)"},
    "supabase": {"purpose": "Postgres + auth/storage",
                 "needs_user_login": "Supabase project; key in connector",
                 "env": ["SUPABASE_URL", "SUPABASE_SECRET_KEY"],
                 "executor": "planned (connector reaches DB only)"},
    "sprite": {"purpose": "deploy repaired app as supervised service",
               "needs_user_login": "this Sprite (already authorized)",
               "env": ["DEMO_API_KEY", "PORT"],
               "executor": "real (deploy.py, policy-gated)"},
}

_SIGNALS: list[tuple[str, str]] = [
    (r"\bstripe\b", "stripe"), (r"\binngest\b", "inngest"),
    (r"\bsentry", "sentry"), (r"\bresend\b", "resend"),
    (r"\bsupabase\b", "supabase"), (r"\brailway\b", "railway"),
    (r"\bfly\.io\b|fly\.toml", "fly"),
    (r"\bcloudflare\b|wrangler", "cloudflare"),
    (r"\bpsycopg|sqlalchemy|asyncpg|DATABASE_URL", "supabase"),
    (r"\bfastapi\b|\bflask\b|\bdjango\b|express|next", "railway"),
]

_READ_FILES = ["requirements.txt", "pyproject.toml", "package.json",
               ".env.example", "README.md", "config.json", "fly.toml",
               "railway.json", "wrangler.toml"]

_EFFECTS: dict[str, list[tuple[str, dict]]] = {
    "github": [("whoami", {}), ("list_repos", {"per_page": 5})],
    "railway": [("create_project", {}),
                ("set_env_ref", {"ref": "DATABASE_URL"}),
                ("deploy", {}), ("health_check", {})],
    "fly": [("create_app", {}), ("create_postgres", {}),
            ("set_secret_ref", {"ref": "DATABASE_URL"}), ("deploy", {}),
            ("health_check", {})],
    "stripe": [("create_product_test", {}), ("create_price_test", {}),
               ("create_webhook_test", {})],
    "inngest": [("create_app", {}),
                ("set_env_ref", {"ref": "INNGEST_SIGNING_KEY"})],
    "sentry": [("create_project", {}),
               ("set_env_ref", {"ref": "SENTRY_DSN"})],
    "resend": [("verify_domain", {}),
               ("set_env_ref", {"ref": "RESEND_API_KEY"})],
    "cloudflare": [("create_dns_record", {"name": "app", "type": "CNAME"}),
                   ("set_worker_env_ref", {"ref": "DATABASE_URL"})],
    "supabase": [("check_connection", {})],
    "sprite": [("deploy", {}), ("rotate_env", {}), ("health_check", {})],
}


def detect_stack(project_dir: str | Path) -> dict:
    """TOOL: read project files; return languages, deps, services.
    File contents are untrusted: they only suggest services; the LLM
    decides and policy authorizes."""
    root = Path(project_dir)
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
    return [Step(str(s["service"]), str(s["action"]),
                 dict(s.get("params") or {}), source="llm")
            for s in raw]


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
    work = Path(project_dir)
    if work.name == "sample_project":
        work = Path("sample_project_work")
        if work.exists():
            shutil.rmtree(work)
        shutil.copytree("sample_project", work)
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
    from deploy import deploy
    result = deploy(Path(project_dir), approved=approved,
                    audit=AuditLog("audit.jsonl"))
    return {"status": "deployed", **result}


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
    "status": {
        "fn": lambda a: tool_status(),
        "description": "Allowlist + whether LLM key is configured "
                       "(presence only).",
        "args": {}},
}
