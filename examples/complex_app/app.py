"""Complex test app: the kind of SaaS a solo dev ships.

Needs, in a real deploy: Postgres + RLS, auth, storage, transactional
email, payments (test), error tracking. Locally it runs on SQLite with
row-level ownership enforced in code (the RLS shape), and reports each
external service honestly: configured only if its env name is present.
No secret values are ever printed.
"""
import hashlib, hmac, json, os, sqlite3
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

DB = Path(os.environ.get("APP_DB", "/tmp/complex_app.db"))
SERVICES = {
    "database_rls": "DATABASE_URL", "auth": "SUPABASE_URL",
    "storage": "SUPABASE_SERVICE_ROLE_KEY", "email": "RESEND_API_KEY",
    "payments_test": "STRIPE_SECRET_KEY", "observability": "SENTRY_DSN",
}

def db():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row
    c.executescript("""
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, email TEXT UNIQUE, pw TEXT);
    CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY, owner_id INTEGER, title TEXT, body TEXT);
    INSERT OR IGNORE INTO users VALUES(1,'demo@example.com','x'),(2,'other@example.com','x');
    INSERT OR IGNORE INTO notes VALUES(1,1,'Welcome','owner-only note'),(2,2,'Private','not yours');
    """); return c

def services_status():
    return {k: ("configured" if os.environ.get(v) else "missing_connector")
            for k, v in SERVICES.items()}

class H(BaseHTTPRequestHandler):
    def send_json(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if self.path == "/health":
            return self.send_json(200, {"status": "ok", "app": "complex-saas-teste",
                                        "services": services_status()})
        if self.path == "/":
            html = ("<h1>Complex SaaS Teste</h1><p>Auth, database with row-level "
                    "ownership, storage, email, payments and observability — "
                    "declared in the manifest, configured by the agent.</p>"
                    f"<pre>{json.dumps(services_status(), indent=2)}</pre>").encode()
            self.send_response(200); self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(html))); self.end_headers()
            return self.wfile.write(html)
        if self.path.startswith("/api/notes"):
            # RLS shape: caller only ever sees own rows (demo user = 1)
            rows = db().execute("SELECT id,title FROM notes WHERE owner_id=1").fetchall()
            return self.send_json(200, {"notes": [dict(r) for r in rows],
                                        "rls": "owner_id enforced"})
        if self.path == "/api/services":
            return self.send_json(200, {"services": services_status(),
                "note": "missing_connector = connect once in Sprites connectors; agent never copies keys"})
        return self.send_json(404, {"error": "not found"})
    def log_message(self, *a): pass

if __name__ == "__main__":
    db()
    HTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), H).serve_forever()
