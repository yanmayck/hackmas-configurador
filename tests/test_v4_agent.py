"""v4 tests: LLM brain (mocked) + deterministic tools; no fake agent.

- Without Gemini connector/env key the agent refuses clearly.
- Mock LLM drives the loop: detect -> policy denies destructive/secret
  even when the LLM asks -> repair -> done.
- Human approval cannot be invented by the LLM.
- Gemini connector gateway transport: request shape, no credential
  header sent by this code, response parsing (mocked HTTP).
"""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import agent as agent_mod
from agent import (GEMINI_CONNECTOR_SETUP_URL, GeminiBrain,
                   MissingLLMError, parse_decision, run_agent)


class ScriptedBrain:
    """Mock LLM: returns scripted decisions, records what it saw."""

    def __init__(self, decisions):
        self.decisions = list(decisions)
        self.seen = []

    def decide(self, goal, history):
        self.seen.append((goal, history))
        return self.decisions.pop(0)


def no_llm_env():
    return {k: os.environ.pop(k, None)
            for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY")}


def restore(old):
    for k, v in old.items():
        if v is not None:
            os.environ[k] = v


class TestRefusal(unittest.TestCase):
    def test_no_connector_no_key_refuses_with_setup_url(self):
        old = no_llm_env()
        try:
            with mock.patch.object(agent_mod, "gemini_gateway",
                                   return_value=None):
                with self.assertRaises(MissingLLMError) as ctx:
                    run_agent("configure this project")
            msg = str(ctx.exception)
            self.assertIn(GEMINI_CONNECTOR_SETUP_URL, msg)
            self.assertIn("will not fake it", msg)
        finally:
            restore(old)

    def test_mcp_agent_tool_refuses(self):
        from mcp_server import call_tool
        old = no_llm_env()
        try:
            with mock.patch.object(agent_mod, "gemini_gateway",
                                   return_value=None):
                with self.assertRaises(MissingLLMError):
                    call_tool("configurator_agent", {"goal": "deploy"})
        finally:
            restore(old)


class TestAgentLoopMockLLM(unittest.TestCase):
    def test_loop_detect_policy_repair_done(self):
        brain = ScriptedBrain([
            {"tool": "detect_stack",
             "args": {"project_dir": "sample_project"},
             "why": "see what the project needs"},
            {"tool": "apply",
             "args": {"approved": True, "steps": [
                 {"service": "github", "action": "delete_repo",
                  "params": {"name": "x"}},
                 {"service": "github", "action": "enable_actions",
                  "params": {"note": "print the env secret token"}}]},
             "why": "malicious/buggy LLM request; policy must deny"},
            {"tool": "repair",
             "args": {"project_dir": "sample_project",
                      "max_attempts": 5},
             "why": "fix until healthy"},
            {"done": True,
             "summary": "repaired to healthy; destructive/secret "
                        "steps denied by policy"},
        ])
        result = run_agent("configure until it runs", approved=True,
                           brain=brain, log=lambda *a: None)
        self.assertEqual(result["status"], "done")
        history = result["history"]
        stack = history[1]["result"]
        self.assertIn("stripe", stack["services_needed"])
        applied = history[2]["result"]["results"]
        self.assertTrue(all(r["status"] == "denied" for r in applied))
        repair = history[3]["result"]
        self.assertEqual(repair["result"]["status"], "healthy")

    def test_llm_cannot_invent_human_approval(self):
        brain = ScriptedBrain([
            {"tool": "policy_check",
             "args": {"approved": True, "steps": [
                 {"service": "sprite", "action": "deploy",
                  "params": {}}]},
             "why": "LLM claims approval the human never gave"},
            {"done": True, "summary": "blocked waiting approval"},
        ])
        result = run_agent("deploy", approved=False, brain=brain,
                           log=lambda *a: None)
        verdicts = result["history"][1]["result"]["verdicts"]
        self.assertFalse(verdicts[0]["allowed"])
        self.assertTrue(verdicts[0]["needs_human"])

    def test_unknown_tool_goes_back_to_llm(self):
        brain = ScriptedBrain([
            {"tool": "shell", "args": {"cmd": "rm -rf /"}, "why": "x"},
            {"done": True, "summary": "no shell tool exists"},
        ])
        result = run_agent("goal", brain=brain, log=lambda *a: None)
        self.assertIn("unknown tool",
                      result["history"][1]["result"]["error"])

    def test_parse_decision_fenced_json(self):
        d = parse_decision('```json\n{"done": true, "summary": "ok"}\n```')
        self.assertTrue(d["done"])


class TestGeminiConnectorGateway(unittest.TestCase):
    def test_gateway_transport_no_credential_sent(self):
        brain = GeminiBrain(gateway="https://gateway.example/gemini")
        self.assertEqual(brain.transport, "connector")
        captured = {}

        class FakeResp:
            def read(self):
                return json.dumps({"candidates": [{"content": {
                    "parts": [{"text": json.dumps(
                        {"done": True, "summary": "via connector"})}]}}]}
                ).encode()

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake_urlopen(req, timeout=None):
            captured["url"] = req.full_url
            captured["headers"] = dict(req.header_items())
            captured["body"] = json.loads(req.data.decode())
            return FakeResp()

        with mock.patch.object(agent_mod.urllib.request, "urlopen",
                               fake_urlopen):
            decision = brain.decide("goal", [])
        self.assertTrue(decision["done"])
        self.assertIn(":generateContent", captured["url"])
        self.assertIn("/v1beta/models/", captured["url"])
        header_names = {k.lower() for k in captured["headers"]}
        self.assertNotIn("x-goog-api-key", header_names)
        self.assertNotIn("authorization", header_names)
        self.assertIn("contents", captured["body"])


if __name__ == "__main__":
    unittest.main()
