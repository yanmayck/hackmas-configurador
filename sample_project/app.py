"""Tiny stdlib web app. Reads config.json; secrets come from the
environment at runtime, never from disk. /health reports only a
SHA-256 fingerprint of the demo env var, so rotation can be proved
without ever showing the value."""
import hashlib, json, os
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

cfg = json.loads(Path(__file__).with_name("config.json").read_text())
port = int(os.environ.get("PORT", cfg["port"]))
assert isinstance(cfg["port"], int), "port must be int"
assert "database_url_ref" in cfg, "database_url_ref missing"
assert "database_url" not in cfg, "raw secret in config!"

def _fingerprint(name):
    value = os.environ.get(name)
    if not value:
        return None
    return hashlib.sha256(value.encode()).hexdigest()[:12]

class H(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path in ("/health", "/"):
            body = json.dumps({
                "status": "ok",
                "app": "hackmas-configurador sample_project",
                "db_ref": cfg["database_url_ref"],
                "db_injected": bool(os.environ.get("DATABASE_URL")),
                "demo_env_present": bool(os.environ.get("DEMO_API_KEY")),
                "demo_env_fingerprint": _fingerprint("DEMO_API_KEY"),
            }).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body))); self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404); self.end_headers()
    def log_message(self, *a): pass

if __name__ == "__main__":
    HTTPServer(("0.0.0.0", port), H).serve_forever()
