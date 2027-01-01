"""Deterministic executor TOOL (no brain here).

The LLM agent (agent.py) proposes typed steps; policy.py authorizes
each effect; this module executes only effects with a real, safe
implementation (GitHub read-only via the Sprites connector gateway).
Everything else is reported planned_not_executed -- never faked.
The old keyword planner was deleted in v4: planning is the LLM's job.
"""
from __future__ import annotations

import json
import subprocess
import urllib.request

from policy import AuditLog, Step, Verdict, check_step, verdict_to_dict


def evaluate(steps: list[Step], approved: bool = False,
             budget_usd_month: float = 5.0) -> list[Verdict]:
    done: set[tuple[str, str]] = set()
    spent = 0.0
    verdicts = []
    for step in steps:
        v = check_step(step, done, approved=approved,
                       budget_usd_month=budget_usd_month,
                       spent_usd_month=spent)
        verdicts.append(v)
        if v.allowed:
            done.add((step.service, step.action))
            spent += step.cost_usd_month
    return verdicts


def format_plan(verdicts: list[Verdict]) -> str:
    lines = []
    total = sum(v.step.cost_usd_month for v in verdicts if v.allowed)
    for v in verdicts:
        mark = "OK  " if v.allowed else "DENY"
        lines.append(f"[{mark}] {v.step.service}.{v.step.action} "
                     f"(${v.step.cost_usd_month:.2f}/mo) - {v.reason}")
        if not v.allowed and v.redirect:
            lines.append(f"       -> {v.redirect}")
    lines.append(f"Estimated monthly cost of allowed steps: ${total:.2f}")
    return "\n".join(lines)


# --- Real execution: GitHub read-only through the Sprites connector ---
# The credential lives outside the Sprite; the gateway attaches it.
# This code sends no Authorization header and holds no secret.

def _github_gateway() -> str:
    out = subprocess.run(
        ["sprite-env", "connectors", "find", "github"],
        capture_output=True, text=True, timeout=30, check=True)
    data = json.loads(out.stdout)
    connector = data.get("connector") or {}
    gateway = connector.get("gateway_base_url")
    if not gateway:
        raise RuntimeError("GitHub connector not connected to this Sprite")
    return gateway.rstrip("/")


def _get_json(url: str):
    req = urllib.request.Request(
        url, headers={"Accept": "application/vnd.github+json",
                      "User-Agent": "hackmas-configurador"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.status, json.loads(resp.read().decode())


def execute_github_readonly(action: str, params: dict) -> dict:
    gateway = _github_gateway()
    if action == "whoami":
        status, user = _get_json(f"{gateway}/user")
        return {"http": status, "login": user.get("login"),
                "id": user.get("id"),
                "public_repos": user.get("public_repos")}
    if action == "list_repos":
        per_page = int(params.get("per_page", 5))
        status, repos = _get_json(
            f"{gateway}/user/repos?sort=updated&per_page={per_page}")
        return {"http": status,
                "repos": [r.get("full_name") for r in repos]}
    raise ValueError(f"no real executor for github.{action} in this demo")


REAL_EXECUTORS = {("github", "whoami"), ("github", "list_repos")}


def apply_plan(steps: list[Step], approved: bool = False,
               audit: AuditLog | None = None) -> list[dict]:
    """Evaluate, then really execute only the safe read-only effects.
    Allowed effects without a real executor are reported honestly as
    planned-not-executed instead of being simulated as done."""
    audit = audit or AuditLog()
    verdicts = evaluate(steps, approved=approved)
    results = []
    for v in verdicts:
        audit.record("verdict", verdict_to_dict(v))
        key = (v.step.service, v.step.action)
        if not v.allowed:
            results.append({"step": f"{key[0]}.{key[1]}",
                            "status": "denied", "reason": v.reason,
                            "redirect": v.redirect})
        elif key in REAL_EXECUTORS:
            try:
                out = execute_github_readonly(v.step.action, v.step.params)
                audit.record("executed", {"step": f"{key[0]}.{key[1]}",
                                          "result": out})
                results.append({"step": f"{key[0]}.{key[1]}",
                                "status": "executed", "result": out})
            except Exception as exc:  # report, never fake success
                results.append({"step": f"{key[0]}.{key[1]}",
                                "status": "error", "error": str(exc)})
        else:
            results.append({"step": f"{key[0]}.{key[1]}",
                            "status": "planned_not_executed",
                            "note": "allowed by policy; no real executor "
                                    "wired in this demo build"})
    return results
