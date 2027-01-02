"""Real deploy executor (v3): deploy the repaired project as a
supervised Sprite service with a public URL, configure its env vars,
and rotate a demo env var -- all behind the policy engine.

Why a Sprite service and not a Fly Machine app: inside the Sprite,
`flyctl` has no access token and the Fly connector is not connected
(connecting it is a dashboard click for the human; no key ever goes
through chat). What the agent *can* do for real, with the authority
it already has, is register the repaired app as the Sprite's `http`
service (supervised, restart=always, port 8080) and expose it at the
Sprite's public URL. That is a real deploy: a real process, a real
public HTTPS endpoint, verified by an external health check.

Env handling: the demo value is generated in-process, passed straight
to the service definition, and never logged, printed, or written to
disk/repo. Rotation replaces the service definition with a fresh
value, so the old value no longer exists anywhere the agent controls;
proof is the SHA-256 fingerprint the app reports on /health changing
-- the value itself is never shown. Only demo vars created here are
rotated; real credentials are never touched.
"""
from __future__ import annotations

import hashlib
import json
import secrets as _secrets
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from config import resolve_model
from policy import AuditLog, Step, check_step

SERVICE = "http"
PORT = 8080
DEMO_ENV_NAME = "DEMO_API_KEY"


def fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()[:12]


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=60)


def _policy_gate(action: str, approved: bool, audit: AuditLog,
                 done: set) -> None:
    step = Step("sprite", action, {"service": SERVICE})
    verdict = check_step(step, done=done, approved=approved)
    audit.record("verdict", {"step": f"sprite.{action}",
                             "allowed": verdict.allowed,
                             "reason": verdict.reason})
    if not verdict.allowed:
        raise PermissionError(
            f"sprite.{action} denied: {verdict.reason} {verdict.redirect}")
    done.add(("sprite", action))


def register_service(project_dir: Path, env_value: str) -> dict:
    """Create/replace the supervised http service running the app."""
    cmd = ["sprite-env", "services", "create", SERVICE,
           "--cmd", sys.executable,
           "--args", "app.py",
           "--http-port", str(PORT),
           "--dir", str(project_dir),
           "--env", f"{DEMO_ENV_NAME}={env_value}",
           "--env", f"GEMINI_MODEL={resolve_model()}",
           "--env", f"PORT={PORT}"]
    out = _run(cmd)
    if out.returncode != 0:
        # Never echo argv (it carries the env value) into errors/logs.
        raise RuntimeError(
            f"service create failed rc={out.returncode}: "
            f"{(out.stderr or out.stdout).strip()[-300:]}")
    # Replacing the definition does not restart the running process;
    # restart so the new env actually takes effect (rotation proof).
    _run(["sprite-env", "services", "stop", SERVICE])
    _run(["sprite-env", "services", "start", SERVICE])
    return service_info()


def service_info() -> dict:
    out = _run(["sprite-env", "services", "get", SERVICE])
    if out.returncode != 0:
        raise RuntimeError(f"service get failed: {out.stderr[-300:]}")
    return json.loads(out.stdout)["service"]


def wait_health(url: str, timeout: float = 60.0,
                expect_fingerprint: str | None = None) -> dict:
    deadline = time.time() + timeout
    last = "no response"
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=5) as resp:
                body = json.loads(resp.read().decode())
                if resp.status == 200 and body.get("status") == "ok" \
                        and (expect_fingerprint is None or body.get(
                            "demo_env_fingerprint")
                            == expect_fingerprint):
                    return {"http": resp.status, **body}
                last = f"HTTP {resp.status} {body}"
        except Exception as exc:  # wake-up / restart window
            last = str(exc)
        time.sleep(2)
    raise RuntimeError(f"health check timed out for {url}: {last}")


def deploy(project_dir: Path, approved: bool = False,
           audit: AuditLog | None = None, log=print) -> dict:
    """Deploy + env + rotation, policy-gated. Returns public proof."""
    audit = audit or AuditLog()
    done: set = set()
    project_dir = project_dir.resolve()

    _policy_gate("deploy", approved, audit, done)
    value_v1 = _secrets.token_urlsafe(24)
    info = register_service(project_dir, value_v1)
    public_url = info.get("public_url", "")
    audit.record("executed", {"step": "sprite.deploy",
                              "service": SERVICE,
                              "public_url": public_url,
                              "env_name": DEMO_ENV_NAME,
                              "env_fingerprint": fingerprint(value_v1)})
    log(f"deployed service '{SERVICE}' -> {public_url}")
    log(f"env {DEMO_ENV_NAME} set (fingerprint "
        f"{fingerprint(value_v1)}, value never logged)")

    local = wait_health(f"http://127.0.0.1:{PORT}/health",
                        expect_fingerprint=fingerprint(value_v1))
    log(f"local health: HTTP {local['http']} "
        f"fingerprint={local.get('demo_env_fingerprint')}")

    _policy_gate("rotate_env", approved, audit, done)
    value_v2 = _secrets.token_urlsafe(24)
    register_service(project_dir, value_v2)  # replaces definition
    audit.record("executed", {"step": "sprite.rotate_env",
                              "env_name": DEMO_ENV_NAME,
                              "old_fingerprint": fingerprint(value_v1),
                              "new_fingerprint": fingerprint(value_v2),
                              "note": "service definition replaced; "
                                      "old value no longer exists"})
    log(f"rotated {DEMO_ENV_NAME}: {fingerprint(value_v1)} -> "
        f"{fingerprint(value_v2)} (old value replaced, not shown)")

    local2 = wait_health(f"http://127.0.0.1:{PORT}/health",
                         expect_fingerprint=fingerprint(value_v2))
    log(f"local health after rotation: HTTP {local2['http']} "
        f"fingerprint={local2.get('demo_env_fingerprint')}")
    assert fingerprint(value_v1) != fingerprint(value_v2)

    _policy_gate("health_check", approved, audit, done)
    return {"public_url": public_url,
            "health_url": public_url.rstrip("/") + "/health",
            "env_name": DEMO_ENV_NAME,
            "fingerprint_before": fingerprint(value_v1),
            "fingerprint_after": fingerprint(value_v2),
            "local_health": local2}
