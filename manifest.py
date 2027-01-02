"""Handoff manifest: what the coding agent tells this agent.

Owner's v5 idea: instead of detect_stack guessing from files, the
coding agent that BUILT the project hands over what it knows -- via
A2A/MCP -- as a structured manifest, including the production tests
that prove "online" actually means "working". detect_stack stays as
a labelled fallback for a bare repo with no manifest.

Hard rules enforced here, deterministically, before the LLM sees it:
- Env vars are declared by NAME + purpose only. A secret VALUE
  anywhere in the manifest is rejected and never logged/echoed.
- Services must come from the known catalog.
- Production tests are safe/idempotent by default (GET/HEAD, or POST
  declared idempotent). Destructive tests need human approval.
- A manifest grants NO approval and skips NO policy check. Approval
  is the human's, passed separately to run_agent/tools.
"""
from __future__ import annotations

import re

MANIFEST_VERSION = "1.0"

KNOWN_SERVICES = {
    "github", "railway", "fly", "stripe", "inngest", "sentry",
    "resend", "cloudflare", "supabase", "sprite", "gemini",
}

# Keys that must never carry a value in a manifest. Presence with a
# non-empty value = rejected (path named, value never shown).
_SECRET_KEYS = {
    "value", "secret", "secret_value", "token", "access_token",
    "password", "api_key", "apikey", "credential", "credentials",
    "private_key", "dsn", "val", "content", "env_value", "headers",
    "authorization", "auth",
}

# Secret shapes that must not appear in ANY manifest string, even
# disguised in an innocent field (goal, description, why, purpose).
_SECRET_SHAPES = [
    re.compile(r"\b(sk-[A-Za-z0-9_-]{8,}|ghp_[A-Za-z0-9]{8,}|"
               r"github_pat_[A-Za-z0-9_]{8,}|AIza[A-Za-z0-9_-]{8,}|"
               r"xox[baprs]-[A-Za-z0-9-]{8,}|AKIA[A-Z0-9]{12,})"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._-]{8,}"),
    re.compile(r"\b[A-Z0-9_-]*SECRET[A-Z0-9_-]*\b"),
    re.compile(r"://[^/\s:@]+:[^/\s:@]+@"),
]

_TOP_KEYS = {"manifest_version", "goal", "model", "project", "runtime",
             "services", "env", "limits", "verification",
             "note"}  # note: regenerated; makes validation idempotent
_ENV_KEYS = {"name", "purpose", "required"}
_SERVICE_KEYS = {"name", "why", "status"}
_TEST_KEYS = {"name", "method", "path", "expect_status",
              "expect_body_contains", "timeout_seconds",
              "idempotent", "destructive"}
_MAX_SERVICES, _MAX_ENV, _MAX_TESTS, _MAX_STR = 50, 200, 100, 4000

_ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]{1,}$")
_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
_SERVICE_STATUS = {"configured", "missing", "unknown"}
_AUTONOMY = {"propose_only", "act_with_approval", "act_within_limits"}


class ManifestError(ValueError):
    """Manifest invalid; message lists problems, never secret values."""


def _scan_secrets(node, path: str, errors: list[str]) -> None:
    if isinstance(node, dict):
        for key, val in node.items():
            here = f"{path}.{key}" if path else str(key)
            k = str(key).lower()
            if (k in _SECRET_KEYS or k.endswith(
                    ("_key", "_token", "_secret", "_password"))
                    or (re.fullmatch(r"[A-Z][A-Z0-9_]{2,}", str(key))
                        and str(key) not in ("GET", "POST"))) \
                    and val not in (None, "", False):
                errors.append(
                    f"{here}: secret values are forbidden in a "
                    "manifest -- declare the env var by name only; "
                    "connectors inject values (value discarded, "
                    "not logged)")
            _scan_secrets(val, here, errors)
    elif isinstance(node, list):
        for i, val in enumerate(node):
            _scan_secrets(val, f"{path}[{i}]", errors)
    elif isinstance(node, str):
        # An env var NAME (STRIPE_SECRET_KEY) is a reference, not a
        # value -- declaring it by name is exactly the design.
        if path.endswith(".name") and _ENV_NAME.match(node):
            return
        if any(pat.search(node) for pat in _SECRET_SHAPES):
            errors.append(
                f"{path}: looks like a secret value disguised in "
                "text -- reference env vars by name only; "
                "connectors inject values (value discarded, "
                "not logged)")


def validate_verification_tests(raw, approved: bool = False) -> list[dict]:
    """Validate/normalize declared production tests.

    Safe by default: GET/HEAD always; POST only when declared
    idempotent; anything destructive (DELETE/PUT/PATCH or
    destructive=true) requires human approval."""
    errors: list[str] = []
    tests: list[dict] = []
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ManifestError("verification.tests must be a list")
    if len(raw) > _MAX_TESTS:
        raise ManifestError(
            f"verification.tests: at most {_MAX_TESTS} tests")
    for i, t in enumerate(raw):
        where = f"verification.tests[{i}]"
        if not isinstance(t, dict):
            errors.append(f"{where}: must be an object")
            continue
        unknown = set(t) - _TEST_KEYS
        if unknown:
            errors.append(
                f"{where}: unknown fields {sorted(unknown)} "
                "(headers/auth are never declared in a manifest)")
            continue
        method = str(t.get("method", "GET")).upper()
        if method not in ("GET", "HEAD", "POST", "PUT", "PATCH",
                          "DELETE", "OPTIONS"):
            errors.append(f"{where}.method: unknown method")
            continue
        path = t.get("path")
        if not isinstance(path, str) or not path.startswith("/") \
                or path.startswith("//") or "\\" in path \
                or any(c.isspace() or ord(c) < 32 for c in path):
            errors.append(
                f"{where}.path: required, must be a local path "
                "starting with single '/', no whitespace/control")
            continue
        destructive = bool(t.get("destructive")) or method in (
            "DELETE", "PUT", "PATCH")
        idempotent = bool(t.get("idempotent")) or method in _SAFE_METHODS
        if destructive and not approved:
            errors.append(
                f"{where}: destructive production test "
                f"({method} {path}) barred without human approval")
            continue
        if method not in _SAFE_METHODS and not idempotent \
                and not approved:
            errors.append(
                f"{where}: {method} {path} is not declared "
                "idempotent -- barred without human approval")
            continue
        expect_status = t.get("expect_status", 200)
        if not isinstance(expect_status, int) \
                or isinstance(expect_status, bool) \
                or not 100 <= expect_status <= 599:
            errors.append(f"{where}.expect_status: must be 100-599")
            continue
        timeout = t.get("timeout_seconds", 10)
        if not isinstance(timeout, (int, float)) \
                or isinstance(timeout, bool) \
                or not 0 < timeout <= 60:
            errors.append(f"{where}.timeout_seconds: must be 0-60")
            continue
        contains = t.get("expect_body_contains")
        if contains is not None and not isinstance(contains, str):
            errors.append(
                f"{where}.expect_body_contains: must be a string")
            continue
        tests.append({
            "name": str(t.get("name") or f"{method} {path}"),
            "method": method,
            "path": path,
            "expect_status": expect_status,
            "expect_body_contains": t.get("expect_body_contains"),
            "timeout_seconds": float(timeout),
            "idempotent": idempotent,
            "destructive": destructive,
        })
    if errors:
        raise ManifestError("; ".join(errors))
    return tests


def validate_manifest(raw, approved: bool = False) -> dict:
    """Validate + normalize a handoff manifest. Raises ManifestError
    listing every problem (secret values never included)."""
    if not isinstance(raw, dict):
        raise ManifestError("manifest must be a JSON object")
    errors: list[str] = []
    _scan_secrets(raw, "", errors)
    unknown_top = set(raw) - _TOP_KEYS
    if unknown_top:
        errors.append(
            f"unknown top-level fields {sorted(unknown_top)}; "
            f"allowed: {sorted(_TOP_KEYS)}")

    version = str(raw.get("manifest_version", ""))
    if version not in (MANIFEST_VERSION, "1"):
        errors.append(
            f"manifest_version: required, must be {MANIFEST_VERSION!r}")
    model = raw.get("model")
    if model is not None and not (
            isinstance(model, str)
            and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{2,80}",
                             model.strip())):
        errors.append("model: must be a model name string like "
                      "'gemini-3.5-flash-lite'")
        model = None
    goal = raw.get("goal")
    if not isinstance(goal, str) or not goal.strip() \
            or len(goal) > _MAX_STR:
        errors.append("goal: required non-empty string")

    project = raw.get("project") or {}
    if not isinstance(project, dict) or not project.get("name"):
        errors.append("project.name: required")

    runtime = raw.get("runtime") or {}
    if not isinstance(runtime, dict) \
            or not runtime.get("start_command"):
        errors.append("runtime.start_command: required")
    port = runtime.get("port") if isinstance(runtime, dict) else None
    if isinstance(runtime, dict) and "port" in runtime and (
            not isinstance(port, int)
                             or isinstance(port, bool)
                             or not 1 <= port <= 65535):
        errors.append("runtime.port: must be an int 1-65535")
    health = runtime.get("health_path", "/health") \
        if isinstance(runtime, dict) else "/health"
    if not isinstance(health, str) or not health.startswith("/"):
        errors.append("runtime.health_path: must start with '/'")

    services = []
    raw_services = raw.get("services")
    if not isinstance(raw_services, list):
        errors.append("services: required list (may be empty)")
        raw_services = []
    if len(raw_services) > _MAX_SERVICES:
        errors.append(f"services: at most {_MAX_SERVICES}")
    for i, s in enumerate(raw_services):
        if isinstance(s, dict) and set(s) - _SERVICE_KEYS:
            errors.append(
                f"services[{i}]: unknown fields "
                f"{sorted(set(s) - _SERVICE_KEYS)}")
            continue
        if not isinstance(s, dict) or not s.get("name"):
            errors.append(f"services[{i}].name: required")
            continue
        name = str(s["name"]).lower()
        if name not in KNOWN_SERVICES:
            errors.append(
                f"services[{i}]: {name!r} not in catalog "
                f"{sorted(KNOWN_SERVICES)}")
            continue
        status = str(s.get("status", "unknown")).lower()
        if status not in _SERVICE_STATUS:
            errors.append(
                f"services[{i}].status: must be one of "
                f"{sorted(_SERVICE_STATUS)}")
            continue
        services.append({"name": name, "why": str(s.get("why", "")),
                         "status": status})

    env = []
    raw_env = raw.get("env", [])
    if not isinstance(raw_env, list):
        errors.append("env: must be a list")
        raw_env = []
    if len(raw_env) > _MAX_ENV:
        errors.append(f"env: at most {_MAX_ENV} entries")
    for i, e in enumerate(raw_env):
        if isinstance(e, dict) and set(e) - _ENV_KEYS:
            errors.append(
                f"env[{i}]: unknown fields "
                f"{sorted(set(e) - _ENV_KEYS)} -- env is declared "
                "by name/purpose/required only, never a value")
            continue
        if not isinstance(e, dict) or not e.get("name"):
            errors.append(f"env[{i}].name: required")
            continue
        if not _ENV_NAME.match(str(e["name"])):
            errors.append(
                f"env[{i}].name: {e['name']!r} must look like "
                "DATABASE_URL (upper snake case, name only)")
            continue
        env.append({"name": str(e["name"]),
                    "purpose": str(e.get("purpose", "")),
                    "required": bool(e.get("required", True))})

    limits = raw.get("limits", {})
    if not isinstance(limits, dict):
        errors.append("limits: must be an object")
        limits = {}
    elif set(limits) - {"monthly_cost_ceiling_usd", "autonomy"}:
        errors.append(
            f"limits: unknown fields "
            f"{sorted(set(limits) - {'monthly_cost_ceiling_usd', 'autonomy'})}")
    ceiling = limits.get("monthly_cost_ceiling_usd")
    if "monthly_cost_ceiling_usd" in limits and (
            not isinstance(ceiling, (int, float))
            or isinstance(ceiling, bool)
            or ceiling != ceiling or ceiling in (float("inf"),)
            or ceiling < 0):
        errors.append("limits.monthly_cost_ceiling_usd: must be >= 0")
    autonomy = str(limits.get("autonomy", "act_with_approval"))
    if autonomy not in _AUTONOMY:
        errors.append(
            f"limits.autonomy: must be one of {sorted(_AUTONOMY)}")

    tests: list[dict] = []
    verification = raw.get("verification", {})
    if not isinstance(verification, dict):
        errors.append("verification: must be an object")
    elif set(verification) - {"tests"}:
        errors.append(
            f"verification: unknown fields "
            f"{sorted(set(verification) - {'tests'})}")
    else:
        try:
            tests = validate_verification_tests(
                verification.get("tests"), approved=approved)
        except ManifestError as exc:
            errors.append(str(exc))

    if errors:
        raise ManifestError("; ".join(errors))
    return {
        "manifest_version": MANIFEST_VERSION,
        "goal": goal.strip(),
        "model": model.strip() if isinstance(model, str) else None,
        "project": {
            "name": str(project["name"]),
            "description": str(project.get("description", "")),
            "repo": str(project.get("repo", "")),
        },
        "runtime": {
            "start_command": str(runtime["start_command"]),
            "port": port,
            "health_path": health,
        },
        "services": services,
        "env": env,
        "limits": {
            "monthly_cost_ceiling_usd": ceiling,
            "autonomy": autonomy,
        },
        "verification": {"tests": tests},
        "note": "Manifest is information from the coding agent, not "
                "approval: policy still authorizes every effect and "
                "human approval is passed separately.",
    }
