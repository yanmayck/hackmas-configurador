"""Demo v5: coding agent hands off a manifest + production tests;
the Gemini agent configures/repairs/deploys and only delivers
"verified online" when the declared production tests pass on the
public URL.

    python3 demo.py --approved   # after connecting the Gemini connector

Without the Gemini connector (or GEMINI_API_KEY env) the agent
refuses, clearly -- but the deterministic tools still prove the
manifest validates and the already-deployed public demo passes the
example manifest's production tests. That is tool output, not a
fake agent thinking.
"""
import json
import sys
from pathlib import Path

from agent import (GeminiQuotaError, MissingLLMError,
                   llm_configured, run_agent)
from manifest import validate_manifest
from policy import AuditLog
from prod_tests import run_production_tests

PUBLIC_DEMO = "https://hackmas-configurador-bht6o.sprites.app"
MANIFEST = json.loads(
    Path("examples/sample-manifest.json").read_text())


def main() -> int:
    approved = "--approved" in sys.argv
    print("== hackmas-configurador: coding agent builds it; "
          "this agent creates/configures via management APIs, "
          "deploys, proves it online ==", flush=True)
    manifest = validate_manifest(MANIFEST, approved=approved)
    print(f"manifest valid: {manifest['project']['name']}, "
          f"services={[s['name'] for s in manifest['services']]}, "
          f"production tests="
          f"{len(manifest['verification']['tests'])} "
          "(env by name only; detect_stack skipped)")
    ok, why = llm_configured()
    print("llm configured:", ok, "-", why)
    if not ok:
        print("\n-- deterministic tool proof (not the agent): "
              "example production tests vs the public demo --")
        out = run_production_tests(
            PUBLIC_DEMO, manifest["verification"]["tests"])
        print(out["verdict"], f"({out['passed_count']}/"
              f"{out['total']})")
        try:
            run_agent(manifest=manifest, approved=approved)
        except MissingLLMError as exc:
            print("\nAGENT REFUSES TO RUN WITHOUT AI (by design):")
            print(exc)
            return 2
    audit = AuditLog("audit.jsonl")
    if approved:
        audit.record("approval", {"scope": "demo agent run",
                                  "by": "human"})
    try:
        result = run_agent(manifest=manifest, approved=approved,
                           audit=audit, max_steps=12,
                           log=lambda m: print(m, flush=True))
    except GeminiQuotaError as exc:
        # Clean message, never a raw traceback on screen.
        print("\nGEMINI QUOTA: " + str(exc), flush=True)
        return 3
    print("\n== agent summary ==")
    print(result["summary"])
    print("steps:", result["steps"], "| manifest_used:",
          result["manifest_used"], "| audit entries:",
          len(audit.entries))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
