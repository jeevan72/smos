#!/usr/bin/env python3
"""Validated SimpleMode profile storage."""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

USER_TYPES = ("elder", "beginner", "advanced")
DESKTOP_STYLES = ("windows", "macos", "linux")


@dataclass(frozen=True)
class Profile:
    user_type: str
    desktop_style: str
    selected_software: tuple[str, ...] = ()
    desktop_environment: str = "gnome"
    schema_version: int = 1
    adapter_version: str = "1"
    applied_at: str = ""
    high_contrast: bool = False

    def __post_init__(self) -> None:
        if self.user_type not in USER_TYPES:
            raise ValueError(f"Unsupported user type: {self.user_type}")
        if self.desktop_style not in DESKTOP_STYLES:
            raise ValueError(f"Unsupported desktop style: {self.desktop_style}")
        if self.desktop_environment != "gnome":
            raise ValueError(f"Unsupported desktop environment: {self.desktop_environment}")
        if self.schema_version != 1:
            raise ValueError(f"Unsupported profile schema: {self.schema_version}")
        if any(not item or any(char not in "abcdefghijklmnopqrstuvwxyz0123456789-_" for char in item) for item in self.selected_software):
            raise ValueError("Invalid software identifier")

    def to_dict(self) -> dict[str, object]:
        return asdict(self) | {"selected_software": list(self.selected_software)}


def default_config_dir(home: Path | None = None) -> Path:
    return (home or Path.home()) / ".config" / "simplemode"


def profile_path(home: Path | None = None) -> Path:
    return default_config_dir(home) / "profile.json"


def compatibility_path(home: Path | None = None) -> Path:
    return (home or Path.home()) / ".simplemode-profile"


def load_profile(home: Path | None = None) -> Profile | None:
    path = profile_path(home)
    if not path.is_file():
        return None
    with path.open(encoding="utf-8") as handle:
        data = json.load(handle)
    return Profile(
        user_type=str(data["user_type"]),
        desktop_style=str(data["desktop_style"]),
        selected_software=tuple(str(item) for item in data.get("selected_software", [])),
        desktop_environment=str(data.get("desktop_environment", "gnome")),
        schema_version=int(data.get("schema_version", 1)),
        adapter_version=str(data.get("adapter_version", "1")),
        applied_at=str(data.get("applied_at", "")),
        high_contrast=bool(data.get("high_contrast", False)),
    )


def _atomic_write(path: Path, content: str, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.chmod(temporary, mode)
        except OSError:
            pass
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def save_profile(profile: Profile, home: Path | None = None) -> None:
    applied = profile.applied_at or datetime.now(timezone.utc).isoformat()
    saved = Profile(
        user_type=profile.user_type,
        desktop_style=profile.desktop_style,
        selected_software=profile.selected_software,
        desktop_environment=profile.desktop_environment,
        schema_version=profile.schema_version,
        adapter_version=profile.adapter_version,
        applied_at=applied,
        high_contrast=profile.high_contrast,
    )
    path = profile_path(home)
    _atomic_write(path, json.dumps(saved.to_dict(), indent=2) + "\n")
    compatibility = f"USER_TYPE={saved.user_type}\nDESKTOP_STYLE={saved.desktop_style}\n"
    _atomic_write(compatibility_path(home), compatibility)


def read_legacy_profile(home: Path | None = None) -> dict[str, str]:
    path = compatibility_path(home)
    if not path.is_file():
        return {}
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        match = re.fullmatch(r"(USER_TYPE|DESKTOP_STYLE)=(.+)", line)
        if not match:
            continue
        key, value = match.groups()
        valid = USER_TYPES if key == "USER_TYPE" else DESKTOP_STYLES
        if value in valid:
            values[key] = value
    return values


def read_user_type(home: Path | None = None) -> str:
    try:
        profile = load_profile(home)
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
        profile = None
    if profile is not None:
        return profile.user_type
    return read_legacy_profile(home).get("USER_TYPE", "beginner")


def has_valid_profile(home: Path | None = None) -> bool:
    try:
        if load_profile(home) is not None:
            return True
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
        pass
    legacy = read_legacy_profile(home)
    return "USER_TYPE" in legacy and "DESKTOP_STYLE" in legacy


def check_ollama_status() -> tuple[bool, str]:
    """Check whether the local Ollama daemon is reachable and has the recommended model."""
    import json
    import urllib.request

    host = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
    try:
        req = urllib.request.Request(f"{host}/api/tags", headers={"User-Agent": "aie-setup"})
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            models = [m.get("name", "") for m in data.get("models", [])]
            has_qwen = any("qwen" in m.lower() for m in models)
            if has_qwen:
                return True, f"Ollama is running with recommended model installed ({models[0]})."
            return True, "Ollama is running, but model 'qwen3.5:0.8b' is not installed. (Run: ollama pull qwen3.5:0.8b)"
    except Exception:
        return False, "Ollama daemon is not running. (Offline RAG mode will be used by default)"


def run_wizard(
    home: Path | None = None,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> Profile:
    """Interactive first-run wizard to configure AIE user preferences."""
    output_fn("\n" + "=" * 60)
    output_fn("  🤖 Welcome to AIE — Local AI Terminal Assistant Setup")
    output_fn("=" * 60 + "\n")

    output_fn("Checking local AI services...")
    ollama_ok, ollama_msg = check_ollama_status()
    output_fn(f"  [{'✓' if ollama_ok else '!'}] {ollama_msg}\n")

    output_fn("Choose your preferred assistant mode:")
    output_fn("  1) Beginner — Step-by-step explanations, helpful commands (Recommended)")
    output_fn("  2) Elder    — Simplified explanations, gentle guidance")
    output_fn("  3) Advanced — Concise terminal outputs, technical details")
    choice = input_fn("Select mode [1/2/3] (default: 1): ").strip()
    mode_map = {"1": "beginner", "2": "elder", "3": "advanced", "": "beginner"}
    user_type = mode_map.get(choice, "beginner")

    output_fn("\nChoose your desktop layout preference:")
    output_fn("  1) Linux standard (Default)")
    output_fn("  2) macOS style")
    output_fn("  3) Windows style")
    style_choice = input_fn("Select style [1/2/3] (default: 1): ").strip()
    style_map = {"1": "linux", "2": "macos", "3": "windows", "": "linux"}
    desktop_style = style_map.get(style_choice, "linux")

    profile = Profile(user_type=user_type, desktop_style=desktop_style)
    target = save_profile(profile, home)
    output_fn(f"\n✓ Configuration saved successfully to {target}")
    output_fn("You're all set! Run 'aie' or ask questions like 'aie how to wifi'.\n")
    return profile


def main() -> int:
    home = Path.home()
    if len(sys.argv) == 2 and sys.argv[1] == "--user-type":
        print(read_user_type(home))
        return 0
    if len(sys.argv) == 2 and sys.argv[1] == "--valid":
        return 0 if has_valid_profile(home) else 1
    print("usage: profile.py [--user-type|--valid]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
