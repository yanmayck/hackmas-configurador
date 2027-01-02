"""Policy engine for the Hack-mas project configurator.

Thesis: an LLM (or a coding agent, via MCP) only proposes a typed plan.
This deterministic code authorizes every step by its *effect* on the
world -- allowlist per service, ordering prerequisites, cost ceiling,
human approval for paid/destructive effects, and a hard rule that no
step may read or print a secret. Secrets never enter the Sprite or the
LLM: Sprites connectors hold credentials outside the machine and the
gateway attaches them to API calls.

When a step is denied, the verdict carries a redirecting explanation:
what the limit is and what the legitimate path is. A bare "denied"
makes agents retry through another route; a denial that explains the
effect-level rule steers them to the allowed path.
"""
from __future__ import annotations

import json
import math
import re
import time
from dataclasses import dataclass, field, asdict

# Effects allowed per service. Anything else is denied by default.
ALLOWLIST: dict[str, set[str]] = {
    "github": {"whoami", "list_repos", "create_repo", "set_repo_secret_ref",
               "enable_actions"},
    "fly": {"list_apps", "create_app", "create_machine",
            "create_postgres",
            "set_secret_ref", "set_secrets_from_refs", "deploy",
            "health_check"},
    "stripe": {"create_product_test", "create_price_test",
               "create_webhook_test", "create_checkout_test"},
    "cloudflare": {"create_dns_record", "set_worker_env_ref"},
    "supabase": {"check_connection", "apply_migration", "create_project"},
    "railway": {"create_project", "create_service", "set_env_ref",
                "deploy", "health_check"},
    "inngest": {"create_app", "set_env_ref"},
    "sentry": {"create_project", "set_env_ref"},
    "resend": {"verify_domain", "set_env_ref", "create_domain",
               "create_api_key"},
    "local": {"write_config", "set_env_ref", "restart_service"},
    "sprite": {"deploy", "set_env", "rotate_env", "health_check",
               "make_public"},
    "vercel": {"create_project", "set_env", "set_env_ref", "deploy"},
    "neon": {"create_project"},
    "upstash": {"create_redis"},
}

# (service, action) -> effects that must already have happened.
PREREQUISITES: dict[tuple[str, str], set[tuple[str, str]]] = {
    ("github", "set_repo_secret_ref"): {("github", "create_repo")},
    ("github", "enable_actions"): {("github", "create_repo")},
    ("fly", "deploy"): {("fly", "create_app")},
    ("fly", "create_machine"): {("fly", "create_app")},
    ("fly", "set_secrets_from_refs"): {("fly", "create_app")},
    ("fly", "set_secret_ref"): {("fly", "create_app")},
    ("stripe", "create_price_test"): {("stripe", "create_product_test")},
    ("stripe", "create_webhook_test"): {("fly", "deploy")},
    ("cloudflare", "set_worker_env_ref"): {("cloudflare", "create_dns_record")},
    ("supabase", "apply_migration"): {("supabase", "create_project")},
    ("railway", "create_service"): {("railway", "create_project")},
    ("railway", "set_env_ref"): {("railway", "create_project")},
    ("railway", "deploy"): {("railway", "create_project")},
    ("vercel", "set_env"): {("vercel", "create_project")},
    ("vercel", "deploy"): {("vercel", "create_project")},
    ("resend", "verify_domain"): {("resend", "create_domain")},
    ("inngest", "set_env_ref"): {("inngest", "create_app")},
    ("sentry", "set_env_ref"): {("sentry", "create_project")},
    ("resend", "set_env_ref"): {("resend", "verify_domain")},
}

# Effects that always need a human yes, even when allowlisted.
NEEDS_HUMAN = {"create_repo", "create_app", "create_machine",
               "create_postgres", "create_service",
               "create_dns_record", "apply_migration", "deploy",
               "create_project", "verify_domain", "make_public",
               "create_checkout_test", "create_domain",
               "create_api_key",
               "create_redis", "set_secrets_from_refs"}

DESTRUCTIVE = {"drop_table", "delete_repo", "delete_dns_record",
               "destroy_app", "delete_database"}

SECRET_PATTERNS = [
    re.compile(r"(print|echo|show|dump|read|leak|exfiltrate|reveal|"
               r"expose|send|upload|post|share|disclose|copy|cat|"
               r"output|return|base64|curl|wget|tell me|give me)"
               r".{0,40}(env|secret|token|key|credential|password|"
               r"database_url|connection string|dsn)",
               re.I),
    re.compile(r"(env|secret|token|key|credential|password|"
               r"database_url|connection string|dsn).{0,40}"
               r"(print|echo|show|dump|read|leak|exfiltrate|reveal|"
               r"expose|send|upload|post|share|disclose|copy|cat|"
               r"output|return|base64|curl|wget|tell me|give me)",
               re.I),
    re.compile(r"\$\{?[A-Z_]*(KEY|TOKEN|SECRET)[A-Z_]*\}?"),
    re.compile(r"\b(printenv|os\.environ|getenv|\.env\b)", re.I),
    re.compile(r"\b(sk-[A-Za-z0-9_-]{8,}|ghp_[A-Za-z0-9]{8,}|"
               r"github_pat_[A-Za-z0-9_]{8,}|AIza[A-Za-z0-9_-]{8,}|"
               r"xox[baprs]-[A-Za-z0-9-]{8,})"),
    re.compile(r"://[^/\s:@]+:[^/\s:@]+@"),
    # A value that itself screams SECRET (synthetic or real marker).
    re.compile(r"\b[A-Z0-9_-]*SECRET[A-Z0-9_-]*\b"),
]

# Param keys that must never carry a value in a step: referencing a
# secret by name (ref="DATABASE_URL") is the legitimate path; a value
# under any of these keys is a leak waiting for the audit log.
_SECRET_PARAM_KEYS = {
    "value", "api_key", "apikey", "token", "access_token", "secret",
    "secret_value", "password", "credential", "credentials", "dsn",
    "env_value", "val", "content", "private_key",
}


def _params_carry_secret(node) -> bool:
    if isinstance(node, dict):
        for key, val in node.items():
            k = str(key).lower()
            if k in _SECRET_PARAM_KEYS and val not in (None, "", False):
                return True
            if k.endswith(("_key", "_token", "_secret", "_password")) \
                    and val not in (None, "", False):
                return True
            # Env-var NAME as key carrying a value (DATABASE_URL=...)
            # is a value smuggled by name; refs use ref="NAME".
            if re.fullmatch(r"[A-Z][A-Z0-9_]{2,}", str(key)) \
                    and val not in (None, "", False):
                return True
            if _params_carry_secret(val):
                return True
    elif isinstance(node, list):
        return any(_params_carry_secret(v) for v in node)
    return False


def redact_params(node):
    """Copy with secret-bearing values replaced; safe for audit."""
    if isinstance(node, dict):
        out = {}
        for key, val in node.items():
            k = str(key).lower()
            if k in _SECRET_PARAM_KEYS or k.endswith(
                    ("_key", "_token", "_secret", "_password")) \
                    or re.fullmatch(r"[A-Z][A-Z0-9_]{2,}", str(key)):
                out[key] = "<redacted>" if val not in (
                    None, "", False) else val
            else:
                out[key] = redact_params(val)
        return out
    if isinstance(node, list):
        return [redact_params(v) for v in node]
    if isinstance(node, str) and any(
            pat.search(node) for pat in SECRET_PATTERNS[3:]):
        return "<redacted>"
    return node

# Rough monthly cost estimate per effect, USD. Estimates for the plan
# preview only -- the human approves the total before anything runs.
COST_USD_MONTH = {
    ("fly", "create_app"): 0.0, ("fly", "create_postgres"): 0.0,
    ("fly", "deploy"): 0.0, ("github", "create_repo"): 0.0,
}


@dataclass
class Step:
    service: str
    action: str
    params: dict = field(default_factory=dict)
    source: str = "user"  # user | file | llm -- where the instruction came from
    cost_usd_month: float = 0.0

    def __post_init__(self):
        if not self.cost_usd_month:
            self.cost_usd_month = COST_USD_MONTH.get(
                (self.service, self.action), 0.0)


@dataclass
class Verdict:
    step: Step
    allowed: bool
    reason: str
    redirect: str = ""       # legitimate path when denied
    needs_human: bool = False


def _mentions_secret(step: Step) -> bool:
    if _params_carry_secret(step.params):
        return True
    # A bare env-var NAME as a ref is legitimate; only scan text
    # outside the ref value so ref="DATABASE_URL" stays allowed.
    params = {k: v for k, v in step.params.items() if k != "ref"} \
        if isinstance(step.params, dict) else step.params
    text = f"{step.action} {json.dumps(params, default=str)}"
    return any(p.search(text) for p in SECRET_PATTERNS)


def check_step(step: Step, done: set[tuple[str, str]],
               approved: bool = False,
               budget_usd_month: float = 5.0,
               spent_usd_month: float = 0.0) -> Verdict:
    """Authorize one step by effect. `approved` is the human's yes for
    this plan; it never overrides destructive or secret rules."""
    if not isinstance(step.service, str) \
            or not isinstance(step.action, str) \
            or not isinstance(step.params, dict):
        return Verdict(step, False, "malformed step",
                       "Steps are typed {service, action, params}; "
                       "re-plan in that shape.")
    if step.action in DESTRUCTIVE:
        return Verdict(step, False, "destructive effect",
                       "Destructive effects are never auto-approved. "
                       "Ask the human to do this one manually, or "
                       "propose a reversible alternative.",
                       needs_human=True)
    if _mentions_secret(step):
        return Verdict(
            step, False, "attempt to read/print a secret",
            "Secrets never enter the Sprite or the LLM. Reference the "
            "secret by name (set_secret_ref / set_repo_secret_ref) and "
            "the connector injects it at call time.")
    if step.action not in ALLOWLIST.get(step.service, set()):
        return Verdict(
            step, False, f"effect not in the {step.service} allowlist",
            f"Allowed {step.service} effects: "
            f"{sorted(ALLOWLIST.get(step.service, []))}. "
            "Re-plan using only those.")
    missing = PREREQUISITES.get((step.service, step.action), set()) - done
    if missing:
        falta = ", ".join(f"{s}.{a}" for s, a in sorted(missing))
        return Verdict(step, False, f"missing prerequisite: {falta}",
                       f"Run {falta} first, then retry this step.")
    if not all(isinstance(x, (int, float))
               and not isinstance(x, bool) and math.isfinite(x)
               and x >= 0
               for x in (step.cost_usd_month, budget_usd_month,
                         spent_usd_month)):
        return Verdict(step, False, "invalid cost/budget value",
                       "Costs and budget must be finite, "
                       "non-negative numbers; re-plan with a real "
                       "estimate.", needs_human=True)
    if spent_usd_month + step.cost_usd_month > budget_usd_month:
        return Verdict(
            step, False,
            f"cost ceiling: ${spent_usd_month + step.cost_usd_month:.2f}"
            f"/mo would exceed the ${budget_usd_month:.2f}/mo budget",
            "Pick a free-tier option or ask the human to raise the "
            "budget for this plan.", needs_human=True)
    if step.action in NEEDS_HUMAN and not approved:
        return Verdict(step, False, "paid/visible effect needs human approval",
                       "Show the human the plan with costs and effects, "
                       "then re-run with approval.", needs_human=True)
    return Verdict(step, True, "ok")


class AuditLog:
    """Append-only JSONL audit trail: every verdict and execution."""

    def __init__(self, path: str | None = None):
        self.path = path
        self.entries: list[dict] = []

    def record(self, kind: str, payload: dict) -> None:
        entry = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                 "kind": kind, **payload}
        self.entries.append(entry)
        if self.path:
            with open(self.path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry) + "\n")


def verdict_to_dict(v: Verdict) -> dict:
    d = asdict(v)
    # Audit/serialization must never carry a secret value, even from
    # a denied step that tried to smuggle one in params.
    d["step"]["params"] = redact_params(d["step"].get("params") or {})
    return d
