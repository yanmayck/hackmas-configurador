"""Pet shop landing + API. Stdlib only, structured, no secrets."""
import json, os
from http.server import BaseHTTPRequestHandler, HTTPServer

PRODUCTS = [
    {"id": 1, "name": "Racao premium 10kg", "price_brl": 189.90},
    {"id": 2, "name": "Brinquedo interativo", "price_brl": 49.90},
    {"id": 3, "name": "Shampoo neutro 500ml", "price_brl": 39.90},
]
HTML = """<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<title>Pet Shop Teste</title><style>body{font-family:system-ui;margin:40px}
.card{border:1px solid #ddd;border-radius:12px;padding:16px;margin:12px 0}</style>
</head><body><h1>Pet Shop Teste</h1><p>Loja de teste colocada no ar pelo agente configurador.</p>
<div id="products"></div><script>
fetch('/api/products').then(r=>r.json()).then(d=>{
 document.getElementById('products').innerHTML =
  d.products.map(p=>`<div class="card"><b>${p.name}</b> — R$ ${p.price_brl}</div>`).join('');
});</script></body></html>"""

class H(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        if self.path == "/health":
            self._send(200, json.dumps({"status": "ok", "app": "pet-shop-teste"}))
        elif self.path == "/":
            self._send(200, HTML, "text/html; charset=utf-8")
        elif self.path == "/api/products":
            self._send(200, json.dumps({"products": PRODUCTS}))
        else:
            self._send(404, json.dumps({"error": "not found"}))
    def log_message(self, *a): pass

if __name__ == "__main__":
    HTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), H).serve_forever()
