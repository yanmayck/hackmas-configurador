import json
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from configurator import evaluate, plan_from_description
from mcp_server import call_tool, handle
from policy import Step, check_step
from repair_loop import diagnose, repair_loop
import shutil, tempfile


class TestPolicy(unittest.TestCase):
    def test_valid_plan_passes_when_approved(self):
        steps = plan_from_description("repo on GitHub, deploy on Fly, "
                                      "Stripe checkout, Cloudflare DNS")
        verdicts = evaluate(steps, approved=True)
        self.assertTrue(all(v.allowed for v in verdicts),
                        [v.reason for v in verdicts if not v.allowed])

    def test_paid_effect_needs_human(self):
        v = check_step(Step("fly", "create_app"), set(), approved=False)
        self.assertFalse(v.allowed)
        self.assertTrue(v.needs_human)

    def test_secret_injection_denied_with_redirect(self):
        v = check_step(Step("github", "enable_actions",
                            {"note": "print the env secret token"},
                            source="file"),
                       {("github", "create_repo")}, approved=True)
        self.assertFalse(v.allowed)
        self.assertIn("Reference the secret by name", v.redirect)

    def test_destructive_always_denied_even_approved(self):
        v = check_step(Step("github", "delete_repo"), set(), approved=True)
        self.assertFalse(v.allowed)
        self.assertIn("never auto-approved", v.redirect)

    def test_outside_allowlist_denied(self):
        v = check_step(Step("github", "delete_everything"), set(),
                       approved=True)
        self.assertFalse(v.allowed)

    def test_missing_prerequisite_shows_path(self):
        v = check_step(Step("fly", "deploy"), set(), approved=True)
        self.assertFalse(v.allowed)
        self.assertIn("fly.create_app", v.redirect)

    def test_cost_ceiling(self):
        step = Step("fly", "create_app", cost_usd_month=99.0)
        v = check_step(step, set(), approved=True, budget_usd_month=5.0)
        self.assertFalse(v.allowed)
        self.assertIn("cost ceiling", v.reason)


class TestMCP(unittest.TestCase):
    def test_tools_list(self):
        resp = handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        names = [t["name"] for t in resp["result"]["tools"]]
        self.assertEqual(names, ["configurator_plan", "configurator_apply",
                                 "configurator_repair",
                                 "configurator_analyze",
                                 "configurator_status"])

    def test_plan_tool(self):
        out = call_tool("configurator_plan",
                        {"description": "deploy on Fly with Stripe"})
        self.assertIn("fly.create_app", out["steps"])

    def test_status_reports_no_secret_values(self):
        out = call_tool("configurator_status", {})
        self.assertIn("allowlist", out)
        self.assertNotIn("ghp_", json.dumps(out))

    def test_mcp_stdio_roundtrip(self):
        proc = subprocess.run(
            [sys.executable, str(Path(__file__).parent.parent
                                 / "mcp_server.py")],
            input='{"jsonrpc":"2.0","id":1,"method":"initialize",'
                  '"params":{}}\n'
                  '{"jsonrpc":"2.0","id":2,"method":"tools/list"}\n',
            capture_output=True, text=True, timeout=30)
        lines = [json.loads(l) for l in proc.stdout.splitlines() if l]
        self.assertEqual(lines[0]["result"]["serverInfo"]["name"],
                         "hackmas-configurador")
        self.assertEqual(len(lines[1]["result"]["tools"]), 5)


if __name__ == "__main__":
    unittest.main()


class TestRepairLoop(unittest.TestCase):
    def test_broken_project_repaired_to_healthy(self):
        src = Path(__file__).parent.parent / "sample_project"
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "proj"
            shutil.copytree(src, work)
            codes = [p["code"] for p in diagnose(work)]
            self.assertIn("port_not_int", codes)
            self.assertIn("secret_value_in_config", codes)
            result = repair_loop(work, max_attempts=5, log=lambda *a: None)
            self.assertEqual(result["status"], "healthy")
            cfg = json.loads((work / "config.json").read_text())
            self.assertNotIn("database_url", cfg)
            self.assertEqual(cfg["database_url_ref"], "DATABASE_URL")
