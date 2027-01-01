"""Tiny stdlib web app. Reads config.json; database URL comes from the
environment at runtime (injected by the connector), never from disk."""
import json, os
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

cfg = json.loads(Path(__file__).with_name("config.json").read_text())
port = cfg["port"]
assert isinstance(port, int), "port must be int"
assert "database_url_ref" in cfg, "database_url_ref missing"
assert "database_url" not in cfg, "raw secret in config!"

class H(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/health":
            body = json.dumps({"status": "ok",
                               "db_ref": cfg["database_url_ref"],
                               "db_injected": bool(os.environ.get("DATABASE_URL"))}).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body))); self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404); self.end_headers()
    def log_message(self, *a): pass

HTTPServer(("127.0.0.1", port), H).serve_forever()
