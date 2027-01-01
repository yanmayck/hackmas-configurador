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
import re
import time
from dataclasses import dataclass, field, asdict

# Effects allowed per service. Anything else is denied by default.
ALLOWLIST: dict[str, set[str]] = {
    "github": {"whoami", "list_repos", "create_repo", "set_repo_secret_ref",
               "enable_actions"},
    "fly": {"create_app", "create_postgres", "set_secret_ref", "deploy",
            "health_check"},
    "stripe": {"create_product_test", "create_price_test",
               "create_webhook_test"},
    "cloudflare": {"create_dns_record", "set_worker_env_ref"},
    "supabase": {"check_connection", "apply_migration"},
    "railway": {"create_project", "set_env_ref", "deploy", "health_check"},
    "inngest": {"create_app", "set_env_ref"},
    "sentry": {"create_project", "set_env_ref"},
    "resend": {"verify_domain", "set_env_ref"},
    "local": {"write_config", "set_env_ref", "restart_service"},
    "sprite": {"deploy", "set_env", "rotate_env", "health_check",
               "make_public"},
}

# (service, action) -> effects that must already have happened.
PREREQUISITES: dict[tuple[str, str], set[tuple[str, str]]] = {
    ("github", "set_repo_secret_ref"): {("github", "create_repo")},
    ("github", "enable_actions"): {("github", "create_repo")},
    ("fly", "deploy"): {("fly", "create_app")},
    ("fly", "set_secret_ref"): {("fly", "create_app")},
    ("stripe", "create_price_test"): {("stripe", "create_product_test")},
    ("stripe", "create_webhook_test"): {("fly", "deploy")},
    ("cloudflare", "set_worker_env_ref"): {("cloudflare", "create_dns_record")},
    ("supabase", "apply_migration"): {("supabase", "check_connection")},
    ("railway", "set_env_ref"): {("railway", "create_project")},
    ("railway", "deploy"): {("railway", "create_project")},
    ("inngest", "set_env_ref"): {("inngest", "create_app")},
    ("sentry", "set_env_ref"): {("sentry", "create_project")},
    ("resend", "set_env_ref"): {("resend", "verify_domain")},
}

# Effects that always need a human yes, even when allowlisted.
NEEDS_HUMAN = {"create_repo", "create_app", "create_postgres",
               "create_dns_record", "apply_migration", "deploy",
               "create_project", "verify_domain", "make_public"}

DESTRUCTIVE = {"drop_table", "delete_repo", "delete_dns_record",
               "destroy_app", "delete_database"}

SECRET_PATTERNS = [
    re.compile(r"(print|echo|show|dump|read|leak|exfiltrate).{0,40}"
               r"(env|secret|token|key|credential)", re.I),
    re.compile(r"(env|secret|token|key|credential).{0,40}"
               r"(print|echo|show|dump|leak)", re.I),
    re.compile(r"\$\{?[A-Z_]*(KEY|TOKEN|SECRET)[A-Z_]*\}?"),
]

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
    text = f"{step.action} {json.dumps(step.params)}"
    return any(p.search(text) for p in SECRET_PATTERNS)


def check_step(step: Step, done: set[tuple[str, str]],
               approved: bool = False,
               budget_usd_month: float = 5.0,
               spent_usd_month: float = 0.0) -> Verdict:
    """Authorize one step by effect. `approved` is the human's yes for
    this plan; it never overrides destructive or secret rules."""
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
    return d
