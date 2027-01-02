"""Tool tests: stack detection, catalog, policy, A2A/MCP surfaces."""
import json
import os
import sys
import unittest
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools import CATALOG, catalog_for, detect_stack, propose_effects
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

    def test_catalog_and_effect_menu_honest(self):
        catalog = catalog_for(["railway", "cloudflare"])
        for svc in ("railway", "cloudflare"):
            self.assertIn("needs_user_login", catalog[svc])
        steps = [Step(e["service"], e["action"], e["params"])
                 for e in propose_effects(["railway", "cloudflare"])]
        verdicts = evaluate(steps, approved=False)
        denied = [v for v in verdicts if not v.allowed]
        self.assertTrue(denied)  # paid/visible effects wait for human
        self.assertTrue(all(v.redirect for v in denied))

    def test_no_key_agent_refuses(self):
        from unittest import mock
        import agent
        from agent import MissingLLMError, run_agent
        old = {k: os.environ.pop(k, None)
               for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY")}
        try:
            with mock.patch.object(agent, "gemini_gateway",
                                   return_value=None), \
                 self.assertRaises(MissingLLMError) as ctx:
                run_agent("configure this project")
            self.assertIn("GEMINI_API_KEY", str(ctx.exception))
            self.assertIn("will not fake it", str(ctx.exception))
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
            old = {k: os.environ.pop(k, None)
                   for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY")}
            try:
                from unittest import mock
                import agent
                with mock.patch.object(agent, "gemini_gateway",
                                       return_value=None):
                    resp = json.loads(
                        urllib.request.urlopen(req).read())
            finally:
                for k, v in old.items():
                    if v is not None:
                        os.environ[k] = v
            task = resp["result"]["task"]
            # No LLM key -> agent refuses; task fails, never faked.
            self.assertEqual(task["status"]["state"],
                             "TASK_STATE_FAILED")
            self.assertIn("GEMINI_API_KEY",
                          task["status"]["message"]["parts"][0]["text"])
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


class TestMCPStatus(unittest.TestCase):
    def test_status_tool(self):
        from mcp_server import call_tool
        out = call_tool("configurator_status", {})
        self.assertIn("llm_configured", out)
        self.assertIn("allowlist", out)


if __name__ == "__main__":
    unittest.main()
