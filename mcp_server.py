"""MCP server (stdio) exposing the AGENT, not loose tools.

A coding agent hands this agent a goal; the Gemini brain works it
with deterministic tools behind the policy engine. Without the
Gemini connector connected (or GEMINI_API_KEY env),
configurator_agent returns a clear
configuration error -- there is no deterministic fallback brain.

  configurator_agent  - goal -> LLM agent loop -> summary + history
  configurator_status - is the LLM configured? allowlist (no secrets)
"""
from __future__ import annotations

import json
import os
import sys

from agent import MissingLLMError, llm_configured, run_agent
from policy import AuditLog
from tools import tool_status

TOOLS = [
    {
        "name": "configurator_agent",
        "description": "Hand a goal to the Gemini-powered configurator "
                       "agent. It detects the stack, plans with "
                       "deterministic tools, policy authorizes every "
                       "effect, repairs and deploys until healthy/"
                       "online or blocked. Requires the Gemini connector "
                       "(key off-Sprite) or GEMINI_API_KEY env; "
                       "without either, returns a "
                       "clear configuration error (no fake agent).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "goal": {"type": "string"},
                "project_dir": {"type": "string",
                                "default": "sample_project"},
                "approved": {"type": "boolean", "default": False},
                "max_steps": {"type": "integer", "default": 12},
            },
            "required": ["goal"],
        },
    },
    {
        "name": "configurator_status",
        "description": "Whether the LLM brain is configured (presence "
                       "only, never values) + policy allowlist.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def call_tool(name: str, args: dict) -> dict:
    if name == "configurator_agent":
        audit = AuditLog(os.environ.get("CONFIGURATOR_AUDIT_LOG"))
        result = run_agent(
            str(args["goal"]),
            project_dir=str(args.get("project_dir", "sample_project")),
            approved=bool(args.get("approved")),
            max_steps=int(args.get("max_steps", 12)),
            audit=audit, log=lambda *a: None)
        return {"status": result["status"],
                "summary": result["summary"],
                "steps": result["steps"],
                "history": result["history"]}
    if name == "configurator_status":
        ok, why = llm_configured()
        return {"llm_configured": ok, "llm": why, **tool_status()}
    raise ValueError(f"unknown tool: {name}")


def handle(msg: dict) -> dict | None:
    method = msg.get("method", "")
    msg_id = msg.get("id")
    if method == "initialize":
        result = {"protocolVersion": "2024-11-05",
                  "capabilities": {"tools": {}},
                  "serverInfo": {"name": "hackmas-configurador",
                                 "version": "0.4.0"}}
    elif method == "notifications/initialized":
        return None
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        params = msg.get("params", {})
        try:
            out = call_tool(params.get("name", ""),
                            params.get("arguments", {}) or {})
            result = {"content": [{"type": "text",
                                   "text": json.dumps(out, indent=2,
                                                      default=str)}]}
        except MissingLLMError as exc:
            result = {"content": [{"type": "text",
                                   "text": f"configuration error: {exc}"}],
                      "isError": True}
        except Exception as exc:
            result = {"content": [{"type": "text",
                                   "text": f"error: {exc}"}],
                      "isError": True}
    elif method == "ping":
        result = {}
    else:
        if msg_id is None:
            return None
        return {"jsonrpc": "2.0", "id": msg_id,
                "error": {"code": -32601,
                          "message": f"method not found: {method}"}}
    if msg_id is None:
        return None
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        response = handle(msg)
        if response is not None:
            sys.stdout.write(json.dumps(response) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
