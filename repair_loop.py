"""Self-repair loop: configure -> verify -> diagnose -> fix -> repeat.

This is the heart of the configurator. A real project arrives messy:
wrong port, missing config, a secret referenced by value instead of by
name. The agent does not give up at the first failure and does not ask
the human to babysit it. It runs the project, checks health, diagnoses
the failure, proposes a fix, and -- only if the policy engine allows
that fix's effect -- applies it and checks again. The loop stops when
the project is healthy, when attempts/cost hit the ceiling, or when
the only remaining fix needs a human (paid/destructive/secret).
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from policy import AuditLog, Step, check_step

# Fix effects the loop may apply to a local project directory. They are
# checked through the same policy engine as cloud effects.
FIX_ALLOWLIST = {"write_config", "set_env_ref", "restart_service"}


def diagnose(project: Path) -> list[dict]:
    """Inspect a project directory and list concrete problems."""
    problems = []
    cfg_path = project / "config.json"
    if not cfg_path.exists():
        problems.append({"code": "missing_config",
                         "detail": "config.json not found",
                         "fix": ("write_config",
                                 {"config": {"port": 8080,
                                             "database_url_ref":
                                                 "DATABASE_URL"}})})
        return problems
    try:
        cfg = json.loads(cfg_path.read_text())
        if not isinstance(cfg, dict):
            raise ValueError("config.json must be a JSON object")
    except (json.JSONDecodeError, ValueError) as exc:
        problems.append({"code": "invalid_config_json",
                         "detail": str(exc),
                         "fix": ("write_config",
                                 {"config": {"port": 8080,
                                             "database_url_ref":
                                                 "DATABASE_URL"}})})
        return problems
    if not isinstance(cfg.get("port"), int) \
            or isinstance(cfg.get("port"), bool) \
            or not 1 <= cfg.get("port", 0) <= 65535:
        problems.append({"code": "port_not_int",
                         "detail": f"port={cfg.get('port')!r} is not an int",
                         "fix": ("write_config",
                                 {"config": {k: v for k, v in cfg.items() if k != "database_url"} | {"port": 8080}})})
    if "database_url" in cfg:
        # A raw connection string in config is a secret in the repo.
        problems.append({"code": "secret_value_in_config",
                         "detail": "database_url holds a raw value; "
                                   "secrets must be referenced by name",
                         "fix": ("set_env_ref",
                                 {"remove": "database_url",
                                  "ref_name": "database_url_ref",
                                  "ref": "DATABASE_URL"})})
    if not isinstance(cfg.get("database_url_ref"), str) \
            and "database_url" not in cfg:
        problems.append({"code": "missing_database_ref",
                         "detail": "no database_url_ref configured",
                         "fix": ("set_env_ref",
                                 {"ref_name": "database_url_ref",
                                  "ref": "DATABASE_URL"})})
    return problems


def apply_fix(project: Path, action: str, params: dict) -> str:
    cfg_path = project / "config.json"
    if action == "write_config":
        cfg_path.write_text(json.dumps(params["config"], indent=2))
        return "wrote config.json"
    if action == "set_env_ref":
        cfg = json.loads(cfg_path.read_text()) if cfg_path.exists() else {}
        if params.get("remove"):
            cfg.pop(params["remove"], None)
        cfg[params["ref_name"]] = params["ref"]
        cfg_path.write_text(json.dumps(cfg, indent=2))
        return f"set {params['ref_name']} -> ref:{params['ref']} " \
               "(value injected by connector at runtime, never stored)"
    if action == "restart_service":
        return "service restarted by supervisor"
    raise ValueError(f"unknown fix {action}")


def health_check(project: Path, timeout: float = 5.0) -> tuple[bool, str]:
    """Run the project app and probe its /health endpoint for real."""
    project = project.resolve()
    cfg = json.loads((project / "config.json").read_text())
    port = cfg["port"]
    proc = subprocess.Popen(
        [sys.executable, str(project / "app.py")],
        cwd=project, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True)
    try:
        deadline = time.time() + timeout
        last = "no response"
        while time.time() < deadline:
            if proc.poll() is not None:
                out = proc.stdout.read() if proc.stdout else ""
                return False, f"app exited early: {out.strip()[-300:]}"
            try:
                with urllib.request.urlopen(
                        f"http://127.0.0.1:{port}/health",
                        timeout=1) as resp:
                    body = resp.read().decode()
                    return resp.status == 200, f"HTTP {resp.status} {body}"
            except Exception as exc:
                last = str(exc)
                time.sleep(0.2)
        return False, f"health check timed out: {last}"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()


def repair_loop(project: Path, max_attempts: int = 5,
                audit: AuditLog | None = None,
                log=print) -> dict:
    """Configure -> verify -> diagnose -> fix -> repeat, policy-gated."""
    audit = audit or AuditLog()
    history = []
    for attempt in range(1, max_attempts + 1):
        problems = diagnose(project)
        if not problems:
            ok, detail = health_check(project)
            log(f"[attempt {attempt}] verify: "
                f"{'HEALTHY' if ok else 'UNHEALTHY'} - {detail}")
            history.append({"attempt": attempt, "verify": detail,
                            "healthy": ok})
            audit.record("verify", {"attempt": attempt, "healthy": ok,
                                    "detail": detail})
            if ok:
                return {"status": "healthy", "attempts": attempt,
                        "history": history}
            problems = [{"code": "health_failed", "detail": detail,
                         "fix": ("restart_service", {})}]
        for problem in problems:
            action, params = problem["fix"]
            # Policy gate: the fix is an effect like any other.
            step = Step("local", action, {"problem": problem["code"]})
            verdict = check_step(step, done=set(), approved=True)
            allowed = verdict.allowed
            log(f"[attempt {attempt}] diagnose: {problem['code']} "
                f"({problem['detail']})")
            if not allowed:
                log(f"[attempt {attempt}] fix {action} DENIED by policy")
                audit.record("fix_denied", {"action": action,
                                            "problem": problem["code"]})
                return {"status": "blocked_by_policy",
                        "attempts": attempt, "history": history}
            result = apply_fix(project, action, params)
            log(f"[attempt {attempt}] fix applied: {action} - {result}")
            audit.record("fix_applied", {"action": action,
                                         "problem": problem["code"],
                                         "result": result})
            history.append({"attempt": attempt,
                            "problem": problem["code"], "fix": action})
    return {"status": "attempt_ceiling_reached",
            "attempts": max_attempts, "history": history}
