"""Safe plugins + self-improvement with a brake (v7).

Owner's idea: when a service is not in the catalog yet, the agent
should research how it works, improve itself, and create a plugin
for it -- or file an update task. The brake that makes that safe:

- A plugin is DECLARATIVE DATA (a validated JSON manifest), never
  arbitrary generated code. There is no code loading here at all.
- The brain may PROPOSE a plugin draft and generated tests. A draft
  never executes, in production or anywhere else.
- A plugin only becomes executable after a HUMAN approves it and its
  tests are green. Approval is deliberately NOT exposed as an LLM
  tool, so the model cannot approve its own plugin.
- Even an approved plugin's effects pass policy: destructive and
  secret-reading effects are rejected at manifest validation, and
  write/paid/visible effects still need per-run human approval.
- If a safe plugin cannot be proposed (no official docs URL, no
  connector path), the fallback is an update task for the human /
  coding agent -- recorded, not silently dropped.

Research honesty: this runtime has no general web-search tool.
`research_service` returns the catalog's official docs/setup URLs
for known services; for unknown ones it records the gap and
proposes a draft skeleton the human can complete from the official
docs. It never invents an API.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from policy import DESTRUCTIVE, SECRET_PATTERNS, AuditLog

PLUGIN_VERSION = "1.0"
_SLUG = re.compile(r"^[a-z][a-z0-9-]{1,63}$")
_ACTION = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]{1,}$")
_EFFECT_KINDS = {"read", "write", "paid_visible"}
_AUTH_KINDS = {"sprites_connector", "oauth", "api_key_connector",
               "none"}
_EXECUTOR_TYPES = {"connector_api", "http_api", "manual_task"}
_TOP_KEYS = {"plugin_version", "name", "service", "version",
             "description", "docs_url", "login_method", "auth",
             "effects", "env_names", "executor", "status"}
_EFFECT_KEYS = {"action", "kind", "description"}
_SECRET_KEYS = {"value", "secret", "token", "password", "api_key",
                "apikey", "credential", "credentials", "private_key",
                "authorization", "auth_value", "env_value", "dsn"}
# Words that make an action destructive/secret by effect, whatever
# kind the author claims (policy by effect, not by label).
_BAD_ACTION_WORDS = ("delete", "destroy", "drop", "wipe", "purge",
                     "print_secret", "read_secret", "dump_env",
                     "exfiltrate", "leak")


class PluginError(ValueError):
    """Plugin manifest invalid; message never echoes secret values."""


def _scan_secrets(node, path, errors):
    if isinstance(node, dict):
        for key, val in node.items():
            k = str(key).lower()
            if k in _SECRET_KEYS and val not in (None, "", False):
                errors.append(f"{path}.{key}: secret values are not "
                              "allowed in a plugin manifest; "
                              "reference env by name only")
            _scan_secrets(val, f"{path}.{key}", errors)
    elif isinstance(node, list):
        for i, val in enumerate(node):
            _scan_secrets(val, f"{path}[{i}]", errors)
    elif isinstance(node, str):
        if any(p.search(node) for p in SECRET_PATTERNS[3:]):
            errors.append(f"{path}: looks like a secret value; "
                          "rejected and not echoed")


def validate_plugin_manifest(raw) -> dict:
    """Validate a declarative plugin manifest. Raises PluginError."""
    if not isinstance(raw, dict):
        raise PluginError("plugin manifest must be an object")
    errors: list[str] = []
    _scan_secrets(raw, "plugin", errors)
    unknown = set(raw) - _TOP_KEYS
    if unknown:
        errors.append(f"unknown fields {sorted(unknown)}")
    if str(raw.get("plugin_version", "")) != PLUGIN_VERSION:
        errors.append(f"plugin_version must be {PLUGIN_VERSION!r}")
    name = str(raw.get("name", ""))
    if not _SLUG.fullmatch(name):
        errors.append("name: slug like 'acme-mail' required")
    service = str(raw.get("service", ""))
    if not _SLUG.fullmatch(service):
        errors.append("service: slug required")
    docs = str(raw.get("docs_url", ""))
    if not docs.startswith("https://"):
        errors.append("docs_url: official https docs URL required "
                      "(no plugin without a source)")
    if not str(raw.get("login_method", "")).strip():
        errors.append("login_method: say how the human logs in / "
                      "connects (the agent never logs in as them)")
    auth = str(raw.get("auth", ""))
    if auth not in _AUTH_KINDS:
        errors.append(f"auth must be one of {sorted(_AUTH_KINDS)}")
    status = str(raw.get("status", "draft"))
    if status not in ("draft", "approved"):
        errors.append("status must be draft or approved")
    effects = []
    raw_effects = raw.get("effects")
    if not isinstance(raw_effects, list) or not raw_effects:
        errors.append("effects: non-empty list required")
        raw_effects = []
    if len(raw_effects) > 50:
        errors.append("effects: at most 50")
    for i, e in enumerate(raw_effects):
        if not isinstance(e, dict) or set(e) - _EFFECT_KEYS:
            errors.append(f"effects[{i}]: fields must be "
                          f"{sorted(_EFFECT_KEYS)}")
            continue
        action = str(e.get("action", ""))
        kind = str(e.get("kind", ""))
        if not _ACTION.fullmatch(action):
            errors.append(f"effects[{i}].action: snake_case required")
            continue
        if action in DESTRUCTIVE or any(
                w in action for w in _BAD_ACTION_WORDS):
            errors.append(
                f"effects[{i}].action {action!r}: destructive or "
                "secret-reading effects can never be plugin effects, "
                "whatever kind is claimed")
            continue
        if kind not in _EFFECT_KINDS:
            errors.append(f"effects[{i}].kind must be one of "
                          f"{sorted(_EFFECT_KINDS)} (destructive is "
                          "not a plugin kind)")
            continue
        effects.append({"action": action, "kind": kind,
                        "description": str(e.get("description", ""))})
    env_names = raw.get("env_names", [])
    if not isinstance(env_names, list) or any(
            not _ENV_NAME.fullmatch(str(n)) for n in env_names):
        errors.append("env_names: list of ENV_VAR names only")
        env_names = []
    executor = raw.get("executor") or {}
    if not isinstance(executor, dict) or \
            executor.get("type") not in _EXECUTOR_TYPES:
        errors.append("executor.type must be one of "
                      f"{sorted(_EXECUTOR_TYPES)}")
        executor = {}
    if executor.get("type") in ("connector_api", "http_api"):
        base = str(executor.get("base_url", ""))
        if base and not base.startswith("https://"):
            errors.append("executor.base_url must be https")
    if errors:
        raise PluginError("; ".join(errors))
    return {
        "plugin_version": PLUGIN_VERSION, "name": name,
        "service": service, "version": str(raw.get("version", "0.1.0")),
        "description": str(raw.get("description", "")),
        "docs_url": docs,
        "login_method": str(raw["login_method"]), "auth": auth,
        "effects": effects, "env_names": list(env_names),
        "executor": {"type": executor["type"],
                     "base_url": str(executor.get("base_url", ""))},
        "status": status,
    }


def propose_plugin(service: str, purpose: str = "",
                   docs_url: str = "", login_method: str = "",
                   effects: list | None = None,
                   env_names: list | None = None) -> dict:
    """TOOL for the brain: draft a plugin for an unknown service.

    Returns a DRAFT manifest + generated test names + an update task
    fallback. Persists nothing, executes nothing. A draft only runs
    after human approval + green tests (approve_plugin, not an LLM
    tool). Without an official docs URL there is no plugin at all --
    only the update task, so the agent never invents an API."""
    slug = re.sub(r"[^a-z0-9-]+", "-", str(service).lower()).strip("-")
    update_task = {
        "title": f"Add {service} support to hackmas-configurador",
        "for": "human or coding agent",
        "why": purpose or f"user wants {service} configured",
        "steps": [
            "Read the service's official API/auth docs.",
            "Decide the login path: Sprites connector, OAuth, or "
            "API key pasted by the human on the official screen "
            "(never in chat/code).",
            "Fill the plugin draft, write tests, get human "
            "approval, then move it to plugins/approved/.",
        ],
    }
    if not docs_url.startswith("https://"):
        return {"status": "gap_recorded", "service": service,
                "note": "no official docs URL known and this "
                        "runtime has no web-search tool, so no "
                        "plugin was invented; update task filed",
                "update_task": update_task}
    draft = {
        "plugin_version": PLUGIN_VERSION,
        "name": f"{slug}-plugin", "service": slug,
        "version": "0.1.0",
        "description": purpose or f"Configure {service}",
        "docs_url": docs_url,
        "login_method": login_method or (
            "human logs in on the service's official screen and "
            "connects it (Sprites connector / OAuth / API key on "
            "the official screen); the agent never logs in as them"),
        "auth": "api_key_connector",
        "effects": effects or [
            {"action": "check_connection", "kind": "read",
             "description": "verify the user's connection works"}],
        "env_names": env_names or [],
        "executor": {"type": "connector_api", "base_url": ""},
        "status": "draft",
    }
    try:
        draft = validate_plugin_manifest(draft)
    except PluginError as exc:
        return {"status": "draft_invalid", "service": service,
                "error": str(exc), "update_task": update_task}
    return {
        "status": "draft_proposed", "plugin": draft,
        "generated_tests": [
            f"test_{slug}_manifest_validates",
            f"test_{slug}_draft_does_not_execute",
            f"test_{slug}_write_effect_needs_human_approval",
            f"test_{slug}_no_secret_value_in_manifest_or_logs",
        ],
        "next_step": "human reviews the draft against the official "
                     "docs, tests go green, human approves -> "
                     "plugins/approved/. Until then it does not run.",
        "update_task": update_task,
    }


def _load_dir(directory: Path) -> list[dict]:
    out = []
    if directory.is_dir():
        for path in sorted(directory.glob("*.json")):
            try:
                out.append(validate_plugin_manifest(
                    json.loads(path.read_text(encoding="utf-8"))))
            except (PluginError, json.JSONDecodeError, OSError):
                continue  # invalid plugin files never load
    return out


def load_plugins(root: str | Path = "plugins") -> dict:
    """Registry: only plugins/approved/ with status approved load as
    executable. Drafts are listed, never executable."""
    root = Path(root)
    approved = [p for p in _load_dir(root / "approved")
                if p["status"] == "approved"]
    drafts = _load_dir(root / "drafts")
    return {"approved": approved,
            "drafts_not_executable": [p["name"] for p in drafts]}


def approve_plugin(draft: dict, *, human_approved: bool,
                   tests_green: bool,
                   root: str | Path = "plugins") -> dict:
    """HUMAN action, deliberately not an LLM tool: promote a draft
    to plugins/approved/ only with explicit human approval AND
    green tests. Generated code/manifests never self-approve."""
    if not human_approved:
        raise PluginError("plugin approval is a human decision; "
                          "the agent cannot approve its own plugin")
    if not tests_green:
        raise PluginError("plugin tests must be green before "
                          "approval")
    plugin = validate_plugin_manifest({**draft, "status": "approved"})
    dest = Path(root) / "approved"
    dest.mkdir(parents=True, exist_ok=True)
    path = dest / f"{plugin['name']}.json"
    path.write_text(json.dumps(plugin, indent=2) + "\n",
                    encoding="utf-8")
    return {"status": "approved", "plugin": plugin["name"],
            "path": str(path)}


def run_plugin_effect(plugin: dict, action: str, *,
                      approved: bool = False,
                      audit: AuditLog | None = None) -> dict:
    """Execute one declared plugin effect -- with every brake:
    draft never runs; undeclared action denied; write/paid effects
    need per-run human approval; approved declarative plugins have
    no wired executor yet, so the honest result is
    planned_not_executed naming the connector the human must
    connect. Nothing is faked."""
    plugin = validate_plugin_manifest(plugin)
    audit = audit or AuditLog()
    effect = next((e for e in plugin["effects"]
                   if e["action"] == action), None)
    if plugin["status"] != "approved":
        result = {"status": "denied",
                  "reason": "plugin is a draft; drafts never "
                            "execute. Human approval + green tests "
                            "first (plugins/approved/)."}
    elif effect is None:
        result = {"status": "denied",
                  "reason": f"action {action!r} is not declared in "
                            "the plugin manifest; undeclared "
                            "effects are denied by default"}
    elif effect["kind"] in ("write", "paid_visible") and not approved:
        result = {"status": "denied",
                  "reason": "write/paid/visible plugin effect needs "
                            "human approval for this run"}
    else:
        result = {"status": "planned_not_executed",
                  "plugin": plugin["name"], "action": action,
                  "note": "approved declarative plugin; no live "
                          "executor wired for this service yet. "
                          "Human connects it first: "
                          + plugin["login_method"]}
    audit.record("plugin_effect",
                 {"plugin": plugin["name"], "action": action,
                  "status": result["status"]})
    return result
