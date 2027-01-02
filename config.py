"""Choosing the brain model.

Main path: the GEMINI_MODEL environment variable on the service
definition where the agent runs. On a Sprite, env vars live in
the service definition -- there is no separate env screen:

    sprite-env services create <service> --cmd python3 \
        --args demo.py --env GEMINI_MODEL=gemini-3.5-flash-lite

Set it once when creating/updating the service; it stays there
across restarts. No terminal-every-time.

Alternative: configurator.toml in the project root:

    model = "gemini-3.5-flash-lite"

Precedence when the agent picks a model, highest first:
1. GEMINI_MODEL environment variable on the service.
2. "model" declared in the handoff manifest, if present.
3. model = "..." in configurator.toml.
4. Built-in default: gemini-3.5-flash-lite.

No secrets belong in configurator.toml -- the Gemini key stays
in the Sprites connector, never in a file.
"""
from __future__ import annotations

import os
import tomllib
from pathlib import Path

DEFAULT_MODEL = "gemini-3.5-flash-lite"
CONFIG_FILENAME = "configurator.toml"


def _config_candidates() -> list[Path]:
    paths = []
    override = os.environ.get("CONFIGURATOR_CONFIG")
    if override:
        paths.append(Path(override))
    paths.append(Path.cwd() / CONFIG_FILENAME)
    paths.append(Path(__file__).resolve().parent / CONFIG_FILENAME)
    return paths


def load_config() -> dict:
    """Read configurator.toml if present; {} when absent/invalid."""
    for path in _config_candidates():
        try:
            if path.is_file():
                with path.open("rb") as fh:
                    data = tomllib.load(fh)
                return data if isinstance(data, dict) else {}
        except (OSError, tomllib.TOMLDecodeError):
            return {}
    return {}


def resolve_model(manifest_model: str | None = None,
                  config: dict | None = None) -> str:
    """Pick the brain model. Precedence: GEMINI_MODEL env >
    manifest "model" > configurator.toml model > default."""
    env = os.environ.get("GEMINI_MODEL", "").strip()
    if env:
        return env
    if manifest_model and str(manifest_model).strip():
        return str(manifest_model).strip()
    cfg = load_config() if config is None else config
    model = cfg.get("model")
    if isinstance(model, str) and model.strip():
        return model.strip()
    return DEFAULT_MODEL
