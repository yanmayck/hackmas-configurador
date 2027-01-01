"""A2A (Agent2Agent) server for the Hack-mas configurator, stdlib only.

Implements the verifiable subset of the A2A protocol (v1.0 naming,
with v0.3 aliases accepted):
- GET  /.well-known/agent-card.json  -> Agent Card (discovery)
- POST /a2a  JSON-RPC 2.0: SendMessage (alias message/send),
  GetTask (alias tasks/get)
A message becomes a Task (submitted -> working -> completed/failed)
whose artifact carries the configuration plan + policy verdicts, or
the self-repair result. MCP (mcp_server.py) is agent->tools; A2A is
agent->agent: another agent hands this one a unit of work without
seeing its internals. The policy engine still authorizes every
effect; A2A callers get plans/results, never credentials.

Run:  python3 a2a_server.py [port]     (default 8765)
Spec: https://a2a-protocol.org/dev/whats-new-v1/
"""
from __future__ import annotations

import json
import os
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from agent import plan_for_project
from configurator import evaluate, format_plan
from repair_loop import repair_loop
import shutil

TASKS: dict[str, dict] = {}
_LOCK = threading.Lock()


def agent_card(base_url: str) -> dict:
    return {
        "name": "hackmas-configurador",
        "description": "Personal agent on a Fly.io Sprite that configures "
                       "a new project's infrastructure (GitHub, Railway, "
                       "Fly.io, Stripe, Inngest, Sentry, Resend, "
                       "Cloudflare, Supabase) and keeps fixing it until "
                       "it runs. Policy in code authorizes every effect; "
                       "secrets stay in connectors, never in the agent.",
        "version": "0.2.0",
        "supportedInterfaces": [{
            "url": f"{base_url}/a2a",
            "protocolBinding": "JSONRPC",
            "protocolVersion": "1.0",
        }],
        "capabilities": {"streaming": False, "pushNotifications": False,
                         "extendedAgentCard": False},
        "defaultInputModes": ["text/plain", "application/json"],
        "defaultOutputModes": ["text/plain", "application/json"],
        "skills": [
            {"id": "configure-project", "name": "Configure project",
             "description": "Detect stack/dependencies from a project and "
                            "return a typed multi-service configuration "
                            "plan with policy verdicts and what user "
                            "logins/connectors are needed.",
             "tags": ["devops", "deploy", "configuration"]},
            {"id": "repair-project", "name": "Repair project",
             "description": "Configure -> verify (health check) -> "
                            "diagnose -> policy-gated fix -> repeat "
                            "until the project runs.",
             "tags": ["devops", "self-repair"]},
        ],
        "securitySchemes": {},
    }


def _text_of(message: dict) -> str:
    parts = message.get("parts") or []
    texts = [p.get("text", "") for p in parts if isinstance(p, dict)]
    return " ".join(t for t in texts if t).strip()


def run_task(message: dict) -> dict:
    text = _text_of(message)
    task_id = str(uuid.uuid4())
    context_id = message.get("contextId") or str(uuid.uuid4())
    task = {"id": task_id, "contextId": context_id,
            "status": {"state": "TASK_STATE_WORKING"},
            "artifacts": [], "history": [message]}
    with _LOCK:
        TASKS[task_id] = task
    try:
        if "repair" in text.lower():
            work = Path("sample_project_work")
            if work.exists():
                shutil.rmtree(work)
            shutil.copytree("sample_project", work)
            lines: list[str] = []
            result = repair_loop(work, max_attempts=5, log=lines.append)
            payload = {"repair": result, "log": lines}
            summary = (f"repair {result['status']} in "
                       f"{result['attempts']} attempt(s)")
        else:
            plan = plan_for_project("sample_project", description=text)
            verdicts = evaluate(plan["steps"], approved=False)
            payload = {"stack": plan["stack"], "catalog": plan["catalog"],
                       "llm": plan["llm"],
                       "plan": format_plan(verdicts),
                       "steps": [f"{s.service}.{s.action}"
                                 for s in plan["steps"]]}
            summary = ("services needed: "
                       + ", ".join(plan["stack"]["services_needed"]))
        task["status"] = {"state": "TASK_STATE_COMPLETED"}
        task["artifacts"] = [{
            "artifactId": str(uuid.uuid4()), "name": "result",
            "parts": [{"text": summary},
                      {"data": payload,
                       "mediaType": "application/json"}]}]
    except Exception as exc:
        task["status"] = {"state": "TASK_STATE_FAILED",
                          "message": {"role": "ROLE_AGENT",
                                      "parts": [{"text": str(exc)}]}}
    return task


def handle_rpc(req: dict) -> dict:
    method = req.get("method", "")
    params = req.get("params") or {}
    if method in ("SendMessage", "message/send"):
        message = params.get("message") or {}
        return {"task": run_task(message)}
    if method in ("GetTask", "tasks/get"):
        task = TASKS.get(params.get("id", ""))
        if task is None:
            raise ValueError(f"task not found: {params.get('id')}")
        return {"task": task}
    raise ValueError(f"method not found: {method}")


class Handler(BaseHTTPRequestHandler):
    def _json(self, code: int, obj: dict) -> None:
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        if self.path.rstrip("/") == "/.well-known/agent-card.json":
            host = self.headers.get("Host", "localhost")
            self._json(200, agent_card(f"http://{host}"))
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self):  # noqa: N802
        if self.path.rstrip("/") not in ("/a2a", "/message:send"):
            return self._json(404, {"error": "not found"})
        length = int(self.headers.get("Content-Length") or 0)
        try:
            req = json.loads(self.rfile.read(length) or b"{}")
            if self.path.rstrip("/") == "/message:send":
                req = {"jsonrpc": "2.0", "id": None,
                       "method": "SendMessage", "params": req}
            result = handle_rpc(req)
            self._json(200, {"jsonrpc": "2.0", "id": req.get("id"),
                             "result": result})
        except Exception as exc:
            self._json(200, {"jsonrpc": "2.0", "id": None,
                             "error": {"code": -32603,
                                       "message": str(exc)}})

    def log_message(self, *args):  # keep demo output clean
        pass


def serve(port: int = 8765) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


if __name__ == "__main__":
    import sys
    port = int(sys.argv[1]) if len(sys.argv) > 1 else \
        int(os.environ.get("PORT", "8765"))
    srv = serve(port)
    print(f"A2A agent card: http://127.0.0.1:{port}"
          "/.well-known/agent-card.json")
    print(f"A2A JSON-RPC endpoint: http://127.0.0.1:{port}/a2a")
    threading.Event().wait()
