"""Demo: the Gemini agent configures/repairs/deploys the sample
project by calling deterministic tools behind the policy engine.

    python3 demo.py --approved   # after connecting the Gemini connector

Without the Gemini connector (or GEMINI_API_KEY env) the agent refuses, clearly, and this demo
shows that refusal instead of faking intelligence. The already
deployed sample service keeps answering /health either way -- it
does not depend on the brain.
"""
import sys

from agent import MissingLLMError, llm_configured, run_agent
from policy import AuditLog

GOAL = ("Configure sample_project until it runs online: detect its "
        "stack and needed services, check GitHub through the "
        "connector, repair whatever is broken, deploy it as the "
        "Sprite service with env configured and the demo env rotated, "
        "and verify public health. Report honestly what still needs "
        "my login/connector per service (Railway/Stripe/Inngest/"
        "Sentry/Resend/Cloudflare/Supabase).")


def main() -> int:
    approved = "--approved" in sys.argv
    ok, why = llm_configured()
    print("== hackmas-configurador v4: LLM brain, deterministic tools ==")
    print("llm configured:", ok, "-", why)
    if not ok:
        try:
            run_agent(GOAL, approved=approved)
        except MissingLLMError as exc:
            print("\nAGENT REFUSES TO RUN WITHOUT AI (by design):")
            print(exc)
            return 2
    audit = AuditLog("audit.jsonl")
    if approved:
        audit.record("approval", {"scope": "demo agent run",
                                  "by": "human"})
    result = run_agent(GOAL, project_dir="sample_project",
                       approved=approved, audit=audit)
    print("\n== agent summary ==")
    print(result["summary"])
    print("steps:", result["steps"], "| audit entries:",
          len(audit.entries))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
