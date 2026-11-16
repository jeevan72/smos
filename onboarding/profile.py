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
        if type(self.high_contrast) is not bool:
            raise ValueError("High contrast must be a boolean")
        if type(self.schema_version) is not int:
            raise ValueError("Profile schema must be an integer")
        if not isinstance(self.selected_software, (tuple, list)):
            raise ValueError("Selected software must be a list of identifiers")
        if self.user_type not in USER_TYPES:
            raise ValueError(f"Unsupported user type: {self.user_type}")
        if self.desktop_style not in DESKTOP_STYLES:
            raise ValueError(f"Unsupported desktop style: {self.desktop_style}")
        if self.desktop_environment != "gnome":
            raise ValueError(f"Unsupported desktop environment: {self.desktop_environment}")
        if self.schema_version != 1:
            raise ValueError(f"Unsupported profile schema: {self.schema_version}")
        if any(not isinstance(item, str) or not item or any(char not in "abcdefghijklmnopqrstuvwxyz0123456789-_" for char in item) for item in self.selected_software):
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
    if not isinstance(data, dict):
        raise ValueError("Profile must be a JSON object")
    selected = data.get("selected_software", [])
    if not isinstance(selected, list):
        raise ValueError("Selected software must be a list of identifiers")
    return Profile(
        user_type=data["user_type"],
        desktop_style=data["desktop_style"],
        selected_software=tuple(selected),
        desktop_environment=data.get("desktop_environment", "gnome"),
        schema_version=data.get("schema_version", 1),
        adapter_version=str(data.get("adapter_version", "1")),
        applied_at=str(data.get("applied_at", "")),
        high_contrast=data.get("high_contrast", False),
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
