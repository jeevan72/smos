"""Configuration management for AIE assistant."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

DEFAULT_CONFIG_NAME = "config.json"


def get_config_dir() -> Path:
    """Return path to AIE user configuration directory."""
    xdg = os.getenv("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / "aie"
    return Path.home() / ".config" / "aie"


def get_config_file() -> Path:
    """Return path to config.json file."""
    return get_config_dir() / DEFAULT_CONFIG_NAME


def load_config() -> dict[str, Any]:
    """Load user configuration, returning empty dict if missing or invalid."""
    cfg_file = get_config_file()
    if not cfg_file.is_file():
        return {}
    try:
        data = json.loads(cfg_file.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {}


def save_config(updates: dict[str, Any]) -> None:
    """Save configuration updates atomically."""
    cfg_dir = get_config_dir()
    cfg_dir.mkdir(parents=True, exist_ok=True)
    cfg_file = get_config_file()
    current = load_config()
    current.update(updates)

    tmp_file = cfg_file.with_suffix(".tmp")
    tmp_file.write_text(json.dumps(current, indent=2), encoding="utf-8")
    tmp_file.replace(cfg_file)


def get_configured_model() -> str | None:
    """Get configured model with precedence: AIE_MODEL > config.json > OLLAMA_MODEL."""
    env_model = os.getenv("AIE_MODEL")
    if env_model and env_model.strip():
        return env_model.strip()

    cfg = load_config()
    if "model" in cfg and isinstance(cfg["model"], str) and cfg["model"].strip():
        return cfg["model"].strip()

    ollama_model = os.getenv("OLLAMA_MODEL")
    if ollama_model and ollama_model.strip():
        return ollama_model.strip()

    return None


def set_configured_model(model_name: str) -> None:
    """Persist the default model to configuration file."""
    cleaned = model_name.strip()
    if not cleaned:
        raise ValueError("Model name cannot be empty.")
    save_config({"model": cleaned})
