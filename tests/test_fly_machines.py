"""Fly Machines API connector: real read-only executor, honest
planned status for create/deploy. No credential in code/tests."""
import unittest
from unittest import mock

import configurator
from policy import Step, check_step
from tools import CATALOG


class TestFlyMachines(unittest.TestCase):
    def test_list_apps_allowlisted_without_approval(self):
        v = check_step(Step("fly", "list_apps"), set(), approved=False)
        self.assertTrue(v.allowed)

    def test_catalog_describes_real_screen_flow(self):
        fly = CATALOG["fly"]
        for needle in ("Fly.io Machines API", "read-only",
                       "read/write", "Generate token",
                       "https://api.machines.dev",
                       "Test connection", "Access configuration"):
            self.assertIn(needle, fly["login_method"])
        self.assertEqual(fly["executor_status"], "real_once_connected")
        self.assertIn("planned_not_executed", fly["executor"])

    def test_list_apps_executor_sends_no_credential(self):
        seen = {}

        def fake_get(url):
            seen["url"] = url
            return 200, {"apps": [{"name": "demo-app"}]}

        with mock.patch.object(configurator, "_connector_gateway",
                               return_value="http://gw"), \
             mock.patch.object(configurator, "_get_json", fake_get):
            out = configurator.execute_fly_readonly(
                "list_apps", {"org_slug": "yan-mayck"})
        self.assertEqual(out, {"http": 200, "apps": ["demo-app"]})
        self.assertIn("/v1/apps?org_slug=yan-mayck", seen["url"])

    def test_create_deploy_not_real_executor(self):
        self.assertNotIn(("fly", "create_app"),
                         configurator.REAL_EXECUTORS)
        self.assertNotIn(("fly", "deploy"),
                         configurator.REAL_EXECUTORS)
        with self.assertRaises(ValueError):
            configurator.execute_fly_readonly("deploy", {})

    def test_bad_org_slug_rejected(self):
        with self.assertRaises(ValueError):
            configurator.execute_fly_readonly(
                "list_apps", {"org_slug": "../etc"})


if __name__ == "__main__":
    unittest.main()
