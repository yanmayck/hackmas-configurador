"""v5 tests: handoff manifest + production tests + skill example.

- Manifest validated; secret values rejected, never in the error.
- A2A/MCP with manifest skip detect_stack (fallback without one).
- Production-test runner against a local server and the example
  manifest's declared tests (shape only here; live run reported
  separately against the public demo).
"""
import copy
import json
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import tools as tools_mod
from manifest import ManifestError, validate_manifest
from prod_tests import run_production_tests

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = json.loads(
    (ROOT / "examples" / "sample-manifest.json").read_text())


class ScriptedBrain:
    def __init__(self, decisions):
        self.decisions = list(decisions)
        self.seen = []

    def decide(self, goal, history):
        self.seen.append((goal, copy.deepcopy(history)))
        return self.decisions.pop(0)


class TestManifest(unittest.TestCase):
    def test_example_manifest_valid(self):
        m = validate_manifest(copy.deepcopy(EXAMPLE))
        self.assertEqual(m["project"]["name"], "sample_project")
        self.assertEqual(len(m["verification"]["tests"]), 3)
        self.assertIn("not approval", m["note"])

    def test_secret_value_rejected_and_not_echoed(self):
        bad = copy.deepcopy(EXAMPLE)
        bad["env"][0]["value"] = "postgres://u:TOPSECRET@db/x"
        with self.assertRaises(ManifestError) as ctx:
            validate_manifest(bad)
        self.assertNotIn("TOPSECRET", str(ctx.exception))

    def test_missing_required_and_unknown_service(self):
        for mutate in (
                lambda m: m.pop("goal"),
                lambda m: m.pop("manifest_version"),
                lambda m: m["project"].pop("name"),
                lambda m: m["runtime"].pop("start_command"),
                lambda m: m["services"].append(
                    {"name": "heroku", "why": "x", "status": "missing"}),
                lambda m: m["env"].append(
                    {"name": "lower_case", "purpose": "x"}),
                lambda m: m["limits"].update(autonomy="yolo"),
        ):
            bad = copy.deepcopy(EXAMPLE)
            mutate(bad)
            with self.assertRaises(ManifestError):
                validate_manifest(bad)

    def test_destructive_prod_test_barred_without_approval(self):
        bad = copy.deepcopy(EXAMPLE)
        bad["verification"]["tests"].append(
            {"name": "wipe", "method": "DELETE", "path": "/admin"})
        with self.assertRaises(ManifestError):
            validate_manifest(bad)
        ok = validate_manifest(bad, approved=True)
        self.assertTrue(ok["verification"]["tests"][-1]["destructive"])


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        routes = {"/health": (200, '{"status": "ok"}'),
                  "/": (200, "sample_project home")}
        code, body = routes.get(self.path, (404, "nope"))
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


class TestProductionRunner(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        threading.Thread(target=cls.srv.serve_forever,
                         daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def test_example_tests_pass_locally(self):
        out = run_production_tests(
            self.base, EXAMPLE["verification"]["tests"],
            log=lambda *a: None)
        self.assertTrue(out["passed"], out)
        self.assertEqual(out["passed_count"], 3)

    def test_failure_is_structured_not_online(self):
        out = run_production_tests(self.base, [
            {"name": "wrong body", "method": "GET", "path": "/health",
             "expect_status": 200, "expect_body_contains": "banana"}],
            log=lambda *a: None)
        self.assertFalse(out["passed"])
        self.assertIn("NOT verified", out["verdict"])
        self.assertFalse(out["results"][0]["body_contains_ok"])


class TestManifestSkipsDetect(unittest.TestCase):
    def _brain(self):
        return ScriptedBrain([
            {"tool": "detect_stack", "args": {}, "why": "habit"},
            {"done": True, "summary": "planned from manifest"}])

    def test_a2a_manifest_skips_detect_stack(self):
        from a2a_server import run_task
        with mock.patch.object(tools_mod, "detect_stack") as detect:
            task = run_task(
                {"parts": [{"text": "deploy it"},
                           {"data": {"manifest":
                                     copy.deepcopy(EXAMPLE)}}]},
                brain=self._brain())
        detect.assert_not_called()
        self.assertEqual(task["status"]["state"],
                         "TASK_STATE_COMPLETED")
        data = task["artifacts"][0]["parts"][1]["data"]
        self.assertTrue(data["manifest_used"])

    def test_mcp_manifest_skips_detect_stack(self):
        from mcp_server import call_tool
        with mock.patch.object(tools_mod, "detect_stack") as detect:
            out = call_tool("configurator_agent",
                            {"manifest": copy.deepcopy(EXAMPLE)},
                            brain=self._brain())
        detect.assert_not_called()
        self.assertTrue(out["manifest_used"])

    def test_no_manifest_fallback_detect_runs(self):
        from agent import run_agent
        brain = ScriptedBrain([
            {"tool": "detect_stack",
             "args": {"project_dir": "sample_project"}, "why": "bare"},
            {"done": True, "summary": "detected"}])
        result = run_agent("configure", brain=brain,
                           log=lambda *a: None)
        self.assertFalse(result["manifest_used"])
        self.assertIn("services_needed",
                      result["history"][1]["result"])

    def test_a2a_bad_manifest_fails_without_secret_echo(self):
        from a2a_server import run_task
        bad = copy.deepcopy(EXAMPLE)
        bad["env"][0]["value"] = "TOPSECRET-VALUE"
        task = run_task({"parts": [{"data": {"manifest": bad}}]},
                        brain=self._brain())
        self.assertEqual(task["status"]["state"], "TASK_STATE_FAILED")
        self.assertNotIn("TOPSECRET-VALUE", json.dumps(task))

    def test_skill_and_example_exist(self):
        skill = (ROOT / "SKILL.md").read_text()
        self.assertIn("Never a value", skill)
        self.assertIn("production tests", skill)


if __name__ == "__main__":
    unittest.main()
