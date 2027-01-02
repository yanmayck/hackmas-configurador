"""Production-test runner: prove "online" means "working".

The coding agent declares, in the handoff manifest, the checks that
prove the deployed app actually works (routes, expected status, a
snippet the body must contain). This deterministic tool runs them
against the public URL after a deploy. Only a green run lets the
agent deliver "it's online"; a red run goes back to the Gemini
brain as an observation, closing the owner's loop:

    deploy -> production tests -> failed? diagnose/fix -> deploy
    again -> test again -> passed? deliver the verified URL.

Safety: tests are validated by manifest.validate_verification_tests
(safe/idempotent by default; destructive barred without human
approval). No credentials are sent; bodies are truncated in results.
"""
from __future__ import annotations

import time
import urllib.error
import urllib.parse
import urllib.request

from manifest import validate_verification_tests


def run_production_tests(base_url: str, tests, approved: bool = False,
                         log=print) -> dict:
    """Run declared tests against base_url; structured result."""
    normalized = validate_verification_tests(tests, approved=approved)
    parsed = urllib.parse.urlparse(str(base_url))
    if parsed.scheme not in ("http", "https") or not parsed.netloc \
            or parsed.username or parsed.password:
        raise ValueError(
            "base_url must be a plain http(s) URL without "
            "credentials (no file://, no user:pass@)")
    base = str(base_url).rstrip("/")
    results = []
    for t in normalized:
        url = base + t["path"]
        started = time.time()
        status, body, error = None, "", None
        req = urllib.request.Request(
            url, method=t["method"],
            headers={"User-Agent": "hackmas-configurador-prod-tests"})
        try:
            with urllib.request.urlopen(
                    req, timeout=t["timeout_seconds"]) as resp:
                status = resp.status
                body = resp.read(65536).decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            status = exc.code
            body = exc.read(65536).decode("utf-8", "replace")
        except Exception as exc:  # DNS/connect/timeout = failed test
            error = f"{type(exc).__name__}: {exc}"
        contains = t.get("expect_body_contains")
        body_ok = True if not contains else contains in body
        ok = error is None and status == t["expect_status"] and body_ok
        result = {
            "name": t["name"], "method": t["method"],
            "path": t["path"], "url": url, "ok": ok,
            "status": status, "expect_status": t["expect_status"],
            "body_contains_ok": body_ok if contains else None,
            "error": error,
            "elapsed_ms": round((time.time() - started) * 1000),
            "body_snippet": body[:200],
        }
        results.append(result)
        log(f"[prod-test] {'PASS' if ok else 'FAIL'} {t['method']} "
            f"{t['path']} -> {status} (expected "
            f"{t['expect_status']})"
            + (f" error={error}" if error else ""))
    passed = all(r["ok"] for r in results) and bool(results)
    return {
        "base_url": base,
        "passed": passed,
        "total": len(results),
        "passed_count": sum(1 for r in results if r["ok"]),
        "results": results,
        "verdict": ("verified online: all production tests passed"
                    if passed else
                    "NOT verified: production tests failed or none "
                    "declared -- diagnose, fix, redeploy, retest; "
                    "do not deliver as online"),
    }
