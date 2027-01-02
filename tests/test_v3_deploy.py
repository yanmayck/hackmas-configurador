"""v3 tests: deploy executor policy gate, env rotation proof by
fingerprint, and that env values never reach logs/audit."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import deploy as deploy_mod
from policy import AuditLog, Step, check_step


class TestDeployPolicy(unittest.TestCase):
    def test_deploy_needs_human(self):
        v = check_step(Step("sprite", "deploy"), done=set(),
                       approved=False)
        self.assertFalse(v.allowed)
        v2 = check_step(Step("sprite", "deploy"), done=set(),
                        approved=True)
        self.assertTrue(v2.allowed)

    def test_make_public_needs_human(self):
        v = check_step(Step("sprite", "make_public"), done=set(),
                       approved=False)
        self.assertFalse(v.allowed)

    def test_unknown_sprite_effect_denied(self):
        v = check_step(Step("sprite", "destroy"), done=set(),
                       approved=True)
        self.assertFalse(v.allowed)


class TestDeployRotation(unittest.TestCase):
    def test_rotation_changes_fingerprint_and_never_logs_value(self):
        values = []
        health_calls = []

        def fake_register(project_dir, env_value):
            values.append(env_value)
            return {"public_url": "https://example.sprites.app"}

        def fake_health(url, timeout=60.0, expect_fingerprint=None):
            health_calls.append(url)
            return {"http": 200, "status": "ok",
                    "demo_env_fingerprint":
                        deploy_mod.fingerprint(values[-1])}

        audit = AuditLog()
        logs = []
        with mock.patch.object(deploy_mod, "register_service",
                               fake_register), \
             mock.patch.object(deploy_mod, "wait_health", fake_health):
            result = deploy_mod.deploy(Path("sample_project"),
                                       approved=True, audit=audit,
                                       log=logs.append)
        self.assertEqual(len(values), 2)
        self.assertNotEqual(values[0], values[1])
        self.assertNotEqual(result["fingerprint_before"],
                            result["fingerprint_after"])
        self.assertEqual(result["public_url"],
                         "https://example.sprites.app")
        blob = "\n".join(logs) + str(audit.entries)
        for value in values:
            self.assertNotIn(value, blob)

    def test_deploy_without_approval_denied(self):
        with self.assertRaises(PermissionError):
            deploy_mod.deploy(Path("sample_project"), approved=False,
                              audit=AuditLog(), log=lambda *a: None)


if __name__ == "__main__":
    unittest.main()
