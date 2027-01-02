"""Persistent config: configurator.toml model, precedence,
manifest model. No terminal needed to choose the brain."""
import os
import unittest
from pathlib import Path
from unittest import mock

from config import DEFAULT_MODEL, load_config, resolve_model
from manifest import ManifestError, validate_manifest

ROOT = Path(__file__).resolve().parent.parent


class TestConfigFile(unittest.TestCase):
    def test_repo_config_file_declares_default_model(self):
        body = (ROOT / "configurator.toml").read_text("utf-8")
        self.assertIn('model = "gemini-3.5-flash-lite"', body)
        self.assertEqual(load_config().get("model"),
                         "gemini-3.5-flash-lite")

    def test_precedence_env_over_manifest_over_file_over_default(self):
        with mock.patch.dict(os.environ,
                             {"GEMINI_MODEL": "env-model"}):
            self.assertEqual(
                resolve_model(manifest_model="manifest-model",
                              config={"model": "file-model"}),
                "env-model")
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(
                resolve_model(manifest_model="manifest-model",
                              config={"model": "file-model"}),
                "manifest-model")
            self.assertEqual(
                resolve_model(config={"model": "file-model"}),
                "file-model")
            self.assertEqual(resolve_model(config={}),
                             DEFAULT_MODEL)
            self.assertEqual(DEFAULT_MODEL,
                             "gemini-3.5-flash-lite")

    def test_manifest_model_validated(self):
        import json
        m = json.loads((ROOT / "examples" / "sample-manifest.json")
                       .read_text("utf-8"))
        self.assertEqual(validate_manifest(m)["model"],
                         "gemini-3.5-flash-lite")
        m["model"] = "not a model!!"
        with self.assertRaises(ManifestError):
            validate_manifest(m)

    def test_docs_say_where_the_file_lives(self):
        for rel in ("README.md", "docs/connecting-accounts.md"):
            body = (ROOT / rel).read_text("utf-8")
            self.assertIn("configurator.toml", body, rel)
            self.assertIn('model = "gemini-3.5-flash-lite"',
                          body, rel)
            self.assertIn(
                "--env GEMINI_MODEL=gemini-3.5-flash-lite",
                body, rel)


if __name__ == "__main__":
    unittest.main()
