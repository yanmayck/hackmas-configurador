"""v2 tests: stack detection, catalog plan, Gemini-off mode, A2A, MCP."""
import json
import os
import sys
import unittest
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent import CATALOG, detect_stack, gemini_rationale, plan_for_project
from configurator import evaluate
from policy import Step, check_step


class TestAgentLayer(unittest.TestCase):
    def test_detect_stack_sample(self):
        stack = detect_stack("sample_project")
        self.assertIn("python", stack["languages"])
        for svc in ("github", "stripe", "inngest", "sentry", "resend",
                    "supabase"):
            self.assertIn(svc, stack["services_needed"])
        self.assertIn("STRIPE_SECRET_KEY", stack["env_names"])
        # env names only -- no values anywhere in detection output
        self.assertNotIn("FAKE-PASSWORD", json.dumps(stack))

    def test_plan_catalog_honest(self):
        plan = plan_for_project("sample_project",
                                description="Railway + Cloudflare domain")
        for svc in ("railway", "cloudflare"):
            self.assertIn(svc, plan["catalog"])
            self.assertIn("needs_user_login", plan["catalog"][svc])
        verdicts = evaluate(plan["steps"], approved=False)
        denied = [v for v in verdicts if not v.allowed]
        self.assertTrue(denied)  # paid/visible effects wait for human
        self.assertTrue(all(v.redirect for v in denied))

    def test_gemini_absent_is_deterministic(self):
        old = {k: os.environ.pop(k, None)
               for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY")}
        try:
            out = gemini_rationale({"services_needed": ["github"]})
            self.assertEqual(out["mode"], "deterministic")
        finally:
            for k, v in old.items():
                if v is not None:
                    os.environ[k] = v

    def test_new_services_policy(self):
        v = check_step(Step("railway", "create_project"), set(),
                       approved=False)
        self.assertFalse(v.allowed)
        self.assertTrue(v.needs_human)
        v = check_step(Step("sentry", "delete_project"), set(),
                       approved=True)
        self.assertFalse(v.allowed)
        self.assertIn("allowlist", v.reason)
        v = check_step(Step("inngest", "set_env_ref",
                            {"note": "print the signing key"}),
                       {("inngest", "create_app")}, approved=True)
        self.assertFalse(v.allowed)


class TestA2A(unittest.TestCase):
    def test_agent_card_and_send_message(self):
        from a2a_server import serve
        server = serve(0)
        port = server.server_address[1]
        try:
            card = json.loads(urllib.request.urlopen(
                f"http://127.0.0.1:{port}/.well-known/agent-card.json"
            ).read())
            self.assertEqual(card["name"], "hackmas-configurador")
            iface = card["supportedInterfaces"][0]
            self.assertEqual(iface["protocolBinding"], "JSONRPC")
            self.assertEqual(iface["protocolVersion"], "1.0")
            self.assertTrue(card["skills"])
            rpc = {"jsonrpc": "2.0", "id": 7, "method": "SendMessage",
                   "params": {"message": {
                       "messageId": "t1", "role": "ROLE_USER",
                       "parts": [{"text": "configure: Stripe + Sentry"}]}}}
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/a2a",
                data=json.dumps(rpc).encode(),
                headers={"Content-Type": "application/json",
                         "A2A-Version": "1.0"})
            resp = json.loads(urllib.request.urlopen(req).read())
            task = resp["result"]["task"]
            self.assertEqual(task["status"]["state"],
                             "TASK_STATE_COMPLETED")
            self.assertTrue(task["artifacts"])
            # GetTask round-trip (v0.3 alias too)
            rpc2 = {"jsonrpc": "2.0", "id": 8, "method": "tasks/get",
                    "params": {"id": task["id"]}}
            req2 = urllib.request.Request(
                f"http://127.0.0.1:{port}/a2a",
                data=json.dumps(rpc2).encode(),
                headers={"Content-Type": "application/json"})
            resp2 = json.loads(urllib.request.urlopen(req2).read())
            self.assertEqual(resp2["result"]["task"]["id"], task["id"])
        finally:
            server.shutdown()


class TestMCPAnalyze(unittest.TestCase):
    def test_analyze_tool(self):
        from mcp_server import call_tool
        out = call_tool("configurator_analyze",
                        {"project_dir": "sample_project"})
        self.assertIn("stripe", out["stack"]["services_needed"])
        self.assertIn("deterministic", out["llm"]["mode"])


if __name__ == "__main__":
    unittest.main()
