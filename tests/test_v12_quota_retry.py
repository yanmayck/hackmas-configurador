"""429/503: backoff honoring Retry-After, model fallback,
clean quota error, no raw traceback in demo."""
import io, json, unittest, urllib.error
from pathlib import Path
from unittest import mock
import agent
from agent import GeminiBrain, GeminiQuotaError, retry_delay

ROOT = Path(__file__).resolve().parent.parent

def http_err(code, headers=None, body=b"{}"):
    return urllib.error.HTTPError("https://x", code, "err",
                                  headers or {}, io.BytesIO(body))

def ok_resp(text='{"done": true, "summary": "ok"}'):
    payload = json.dumps({"candidates": [{"content": {"parts":
        [{"text": text}]}}]}).encode()
    cm = mock.MagicMock()
    cm.__enter__.return_value.read.return_value = payload
    cm.__exit__.return_value = False
    return cm

class TestQuotaRetry(unittest.TestCase):
    def brain(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            return GeminiBrain(gateway="https://gw.example")

    def test_retry_after_header_and_body_and_backoff(self):
        e = http_err(429, {"Retry-After": "7"})
        self.assertEqual(retry_delay(e, 0), 7.0)
        e = http_err(429); e._body_text = '{"retryDelay": "13s"}'
        self.assertEqual(retry_delay(e, 0), 13.0)
        e = http_err(503); e._body_text = ""
        self.assertEqual([retry_delay(e, i) for i in range(4)],
                         [3.0, 6.0, 12.0, 24.0])

    def test_retries_then_succeeds(self):
        calls = [http_err(429, {"Retry-After": "1"}),
                 http_err(503), ok_resp()]
        with mock.patch.object(agent.urllib.request, "urlopen",
                               side_effect=calls), \
             mock.patch.object(agent.time, "sleep") as sleep:
            out = self.brain()._generate("hi")
        self.assertIn("done", out)
        self.assertEqual(sleep.call_count, 2)

    def test_fallback_model_after_primary_quota(self):
        calls = [http_err(429) for _ in range(4)] + [ok_resp()]
        brain = self.brain()
        with mock.patch.object(agent.urllib.request, "urlopen",
                               side_effect=calls), \
             mock.patch.object(agent.time, "sleep"):
            out = brain._generate("hi")
        self.assertIn("done", out)
        self.assertEqual(brain.model, "gemini-3.1-flash-lite")

    def test_all_quota_clean_error(self):
        calls = [http_err(429) for _ in range(8)]
        with mock.patch.object(agent.urllib.request, "urlopen",
                               side_effect=calls), \
             mock.patch.object(agent.time, "sleep"):
            with self.assertRaises(GeminiQuotaError) as cm:
                self.brain()._generate("hi")
        self.assertIn("quota", str(cm.exception).lower())
        self.assertIn("GEMINI_MODEL", str(cm.exception))

    def test_demo_catches_quota_no_traceback(self):
        body = (ROOT / "demo.py").read_text("utf-8")
        self.assertIn("except GeminiQuotaError", body)
        self.assertIn("GEMINI QUOTA", body)
        for rel in ("README.md", "docs/connecting-accounts.md"):
            self.assertIn("GEMINI_FALLBACK_MODELS",
                          (ROOT / rel).read_text("utf-8"), rel)
