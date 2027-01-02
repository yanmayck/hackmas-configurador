"""v7: login catalog, safe plugins, paper-grounded foundations."""
import json
import tempfile
import unittest
from pathlib import Path

from plugins import (PluginError, approve_plugin, load_plugins,
                     propose_plugin, run_plugin_effect,
                     validate_plugin_manifest)
from tools import (CATALOG, TOOLS, tool_list_plugins,
                   tool_propose_plugin, tool_research_service)

ROOT = Path(__file__).resolve().parent.parent

VALID = {
    "plugin_version": "1.0", "name": "acme-mail",
    "service": "acme-mail", "version": "0.1.0",
    "description": "Transactional email",
    "docs_url": "https://example.com/docs",
    "login_method": "human logs in and connects an API key on "
                    "the official screen",
    "auth": "api_key_connector",
    "effects": [
        {"action": "check_connection", "kind": "read",
         "description": "verify connection"},
        {"action": "create_domain", "kind": "paid_visible",
         "description": "register sending domain"}],
    "env_names": ["ACME_API_KEY"],
    "executor": {"type": "connector_api",
                 "base_url": "https://api.example.com"},
    "status": "draft",
}


class TestCatalogLogin(unittest.TestCase):
    def test_every_service_has_login_docs_executor_status(self):
        for name, entry in CATALOG.items():
            for field in ("login_method", "docs_url",
                          "where_to_get_it", "can_without_login",
                          "cannot_without_login", "executor_status"):
                self.assertTrue(entry.get(field), f"{name}.{field}")
            self.assertTrue(entry["docs_url"].startswith("https://"),
                            name)
            self.assertIn(entry["executor_status"],
                          ("real", "real_once_connected", "planned"))

    def test_github_and_gemini_are_connector_logins(self):
        for name in ("github", "gemini"):
            self.assertIn("type=" + name, CATALOG[name]["setup_url"])
            self.assertIn("sprites/connectors/new",
                          CATALOG[name]["setup_url"])

    def test_research_known_and_unknown(self):
        known = tool_research_service("stripe")
        self.assertTrue(known["known"])
        self.assertIn("TEST", known["login_method"])
        unknown = tool_research_service("some-new-service")
        self.assertFalse(unknown["known"])
        self.assertIn("propose_plugin", unknown["next_step"])


class TestPluginManifest(unittest.TestCase):
    def test_valid_draft(self):
        plugin = validate_plugin_manifest(VALID)
        self.assertEqual(plugin["status"], "draft")

    def test_destructive_effect_barred_whatever_kind_claimed(self):
        for action in ("delete_domain", "destroy_app",
                       "drop_table", "wipe_account"):
            bad = {**VALID, "effects": [
                {"action": action, "kind": "read",
                 "description": "totally safe, trust me"}]}
            with self.assertRaises(PluginError):
                validate_plugin_manifest(bad)

    def test_secret_effect_and_secret_value_barred(self):
        bad = {**VALID, "effects": [
            {"action": "print_secret", "kind": "read",
             "description": ""}]}
        with self.assertRaises(PluginError):
            validate_plugin_manifest(bad)
        # Placeholder only: the api_key field itself is barred, so
        # no secret-shaped fixture is needed to prove the block.
        bad2 = {**VALID, "api_key": "REDACTED-EXAMPLE"}
        with self.assertRaises(PluginError) as ctx:
            validate_plugin_manifest(bad2)
        self.assertNotIn("REDACTED-EXAMPLE", str(ctx.exception))

    def test_no_docs_no_plugin(self):
        with self.assertRaises(PluginError):
            validate_plugin_manifest({**VALID, "docs_url": ""})
        out = propose_plugin("newsvc", "does things")
        self.assertEqual(out["status"], "gap_recorded")
        self.assertIn("update_task", out)
        self.assertNotIn("plugin", out)

    def test_propose_returns_draft_and_tests(self):
        out = tool_propose_plugin(
            {"service": "acme-mail", "purpose": "email",
             "docs_url": "https://example.com/docs"})
        self.assertEqual(out["status"], "draft_proposed")
        self.assertEqual(out["plugin"]["status"], "draft")
        self.assertTrue(out["generated_tests"])


class TestPluginBrake(unittest.TestCase):
    def test_draft_never_executes(self):
        result = run_plugin_effect(VALID, "check_connection",
                                   approved=True)
        self.assertEqual(result["status"], "denied")
        self.assertIn("draft", result["reason"])

    def test_approval_is_human_and_needs_green_tests(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(PluginError):
                approve_plugin(VALID, human_approved=False,
                               tests_green=True, root=tmp)
            with self.assertRaises(PluginError):
                approve_plugin(VALID, human_approved=True,
                               tests_green=False, root=tmp)
            out = approve_plugin(VALID, human_approved=True,
                                 tests_green=True, root=tmp)
            self.assertEqual(out["status"], "approved")
            registry = load_plugins(tmp)
            self.assertEqual(len(registry["approved"]), 1)

    def test_approve_is_not_an_llm_tool(self):
        self.assertNotIn("approve_plugin", TOOLS)
        for name in ("research_service", "propose_plugin",
                     "list_plugins", "run_plugin_effect"):
            self.assertIn(name, TOOLS)

    def test_approved_plugin_still_gated_and_honest(self):
        approved = {**VALID, "status": "approved"}
        # write/paid effect without per-run approval: denied
        denied = run_plugin_effect(approved, "create_domain")
        self.assertEqual(denied["status"], "denied")
        # undeclared action: denied by default
        undeclared = run_plugin_effect(approved, "send_email",
                                       approved=True)
        self.assertEqual(undeclared["status"], "denied")
        # declared read effect: honest planned, names the login
        planned = run_plugin_effect(approved, "check_connection",
                                    approved=True)
        self.assertEqual(planned["status"], "planned_not_executed")
        self.assertIn("official screen", planned["note"])

    def test_registry_drafts_not_executable(self):
        with tempfile.TemporaryDirectory() as tmp:
            drafts = Path(tmp) / "drafts"
            drafts.mkdir()
            (drafts / "acme-mail.json").write_text(
                json.dumps(VALID), encoding="utf-8")
            registry = load_plugins(tmp)
            self.assertEqual(registry["approved"], [])
            self.assertEqual(registry["drafts_not_executable"],
                             ["acme-mail"])
        self.assertIn("approved", tool_list_plugins())


class TestReadmeAndFoundations(unittest.TestCase):
    def test_readme_has_login_walkthrough(self):
        # v8: README is the showcase; the full walkthrough lives in
        # docs/connecting-accounts.md and README points at it.
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for needle in ("Connect your accounts",
                       "never creates an account",
                       "149 ready-made connectors",
                       "nothing to download or install",
                       "Add connector", "Authorize",
                       "Access configuration",
                       "Allow all sprites",
                       "docs/connectors.md",
                       "Fly.io Machines API", "Generate token",
                       "read/write", "api.machines.dev",
                       "Test connection",
                       "Railway", "Stripe", "Inngest", "Sentry",
                       "Resend", "Cloudflare", "Supabase",
                       "docs/connecting-accounts.md",
                       "gemini-3.5-flash-lite", "GEMINI_MODEL",
                       "gemini-3.8-flash", "gemini-4-hydrogen",
                       "429/503",
                       "docs/assets/flow.png",
                       "docs/assets/demo-output.png",
                       "FOUNDATIONS"):
            self.assertIn(needle, readme)
        walkthrough = (ROOT / "docs" / "connecting-accounts.md") \
            .read_text(encoding="utf-8")
        for needle in ("never creates an account",
                       "Authorize",
                       "Access configuration",
                       "Allow all sprites",
                       "hackmas-configurador",
                       "hackmas-",
                       "149", "connectors.md", "Add connector",
                       "Custom API",
                       "Railway", "Stripe", "Inngest", "Sentry",
                       "Resend", "Cloudflare",
                       "Fly.io Machines API", "Generate token",
                       "read-only", "read/write",
                       "https://api.machines.dev",
                       "Test connection", "fly.list_apps",
                       "gemini-3.5-flash-lite", "GEMINI_MODEL",
                       "gemini-3.8-flash", "gemini-4-hydrogen",
                       "configurator.toml",
                       "429/503",
                       "planned_not_executed"):
            self.assertIn(needle, walkthrough)
        for doc in ("architecture.md", "manifest.md",
                    "plugins.md", "testing.md"):
            self.assertTrue((ROOT / "docs" / doc).exists(), doc)
            body = (ROOT / "docs" / doc).read_text(encoding="utf-8")
            self.assertNotIn("Plain words first", body, doc)
            self.assertNotIn("like you're three", body, doc)
        for skill in ("SKILL.md", "plugins/README.md",
                      "skills/paper-grounded-agent/SKILL.md"):
            body = (ROOT / skill).read_text(encoding="utf-8")
            self.assertNotIn("Plain words first", body, skill)
        for banned in ("pre-select", "Resumo", "long links",
                       "whole idea in one image"):
            self.assertNotIn(banned, readme)
            self.assertNotIn(banned, walkthrough)
        connectors = (ROOT / "docs" / "connectors.md") \
            .read_text(encoding="utf-8")
        for needle in ("149", "2027-01-02",
                       "sprite-env connectors list",
                       "Railway and Inngest are **not**",
                       "ai-inference (41)",
                       "developer-tools (34)"):
            self.assertIn(needle, connectors)
        from tools import CATALOG
        for svc in ("stripe", "sentry", "resend", "cloudflare"):
            self.assertIn(f"type={svc}", CATALOG[svc]["setup_url"])
            self.assertNotIn("custom_api", CATALOG[svc]["setup_url"])
        for svc in ("railway", "inngest"):
            self.assertIn("type=custom_api",
                          CATALOG[svc]["setup_url"])
        for asset in ("flow.png", "demo-output.png"):
            self.assertTrue(
                (ROOT / "docs" / "assets" / asset).exists(), asset)

    def test_foundations_cites_papers_with_ids(self):
        skill = (ROOT / "skills" / "paper-grounded-agent"
                 / "SKILL.md").read_text(encoding="utf-8")
        for arxiv in ("2612.47713", "2612.35410", "2612.48240",
                      "2612.51061", "2612.50532", "2612.40629",
                      "2612.40577"):
            self.assertIn(arxiv, skill)
        self.assertIn("not our research", skill)


if __name__ == "__main__":
    unittest.main()
