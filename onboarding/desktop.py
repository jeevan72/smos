#!/usr/bin/env python3
"""GNOME capability checks, preset application, and rollback."""

from __future__ import annotations

import json
import os
import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .profile import _atomic_write
from .shortcuts import DESKTOP_DEFAULTS, apply_shortcuts, shortcut_settings


Runner = Callable[..., subprocess.CompletedProcess[str]]


@dataclass(frozen=True)
class DesktopResult:
    success: bool
    message: str
    rollback_available: bool = False
    rollback_success: bool | None = None


class DesktopAdapter:
    EXTENSIONS = (
        "dash-to-panel@jderose9.github.com",
        "ubuntu-dock@ubuntu.com",
    )
    COMMON_SETTINGS = (
        ("org.gnome.desktop.interface", "text-scaling-factor"),
        ("org.gnome.desktop.interface", "cursor-size"),
        ("org.gnome.desktop.wm.preferences", "button-layout"),
        ("org.gnome.desktop.a11y.interface", "high-contrast"),
        *((schema, key) for schema, key, _ in DESKTOP_DEFAULTS),
        *shortcut_settings(),
    )
    DOCK_KEYS = ("dock-position", "extend-height", "dock-fixed", "intellihide")

    def __init__(self, runner: Runner | None = None, home: Path | None = None) -> None:
        self.runner = runner or subprocess.run
        self.home = home or Path.home()
        self.state_dir = self.home / ".local" / "state" / "simplemode"

    @property
    def snapshot_path(self) -> Path:
        return self.state_dir / "desktop-snapshot.json"

    def _run(self, argv: list[str]) -> subprocess.CompletedProcess[str]:
        try:
            return self.runner(argv, check=False, capture_output=True, text=True, timeout=5)
        except subprocess.TimeoutExpired as error:
            raise RuntimeError(f"Desktop command timed out: {argv[0]}") from error

    def detect(self) -> tuple[bool, str]:
        desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").casefold().split(":")
        if any(name in desktop for name in ("hyprland", "sway")) or not any(
            name in desktop for name in ("gnome", "ubuntu")
        ):
            return False, (
                "SimpleMode layouts require a GNOME session. On Hyprland, Sway or other "
                "desktops, use the native System settings / display controls below; "
                "no desktop settings were changed."
            )
        if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
            return False, "No D-Bus desktop session is available. Open SimpleMode from your GNOME desktop session."
        try:
            result = self._run(["gsettings", "list-schemas"])
        except (OSError, RuntimeError) as error:
            return False, f"GNOME settings are unavailable in this session: {error}"
        if result.returncode != 0:
            return False, "GNOME settings are unavailable in this session."
        return True, "GNOME desktop detected."

    def _get(self, schema: str, key: str) -> str:
        result = self._run(["gsettings", "get", schema, key])
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or f"Could not read {schema} {key}")
        return result.stdout.strip()

    def _set(self, schema: str, key: str, value: str) -> None:
        result = self._run(["gsettings", "set", schema, key, value])
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or f"Could not set {schema} {key}")

    def _extension_available(self, extension: str) -> bool:
        try:
            result = self._run(["gnome-extensions", "info", extension])
        except FileNotFoundError:
            # A plain GNOME installation need not include the extensions CLI.
            return False
        return result.returncode == 0

    def _extension_state(self, extension: str) -> bool:
        result = self._run(["gnome-extensions", "info", extension])
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or f"Could not inspect {extension}")
        return "State: ENABLED" in result.stdout

    def _run_extension(self, action: str, extension: str) -> None:
        result = self._run(["gnome-extensions", action, extension])
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or f"Could not {action} {extension}")

    def snapshot(self, desktop_style: str) -> Path:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        settings = {
            f"{schema}.{key}": self._get(schema, key)
            for schema, key in self.COMMON_SETTINGS
        }
        # color-scheme is unavailable on some older GNOME releases; it is an
        # optional accessibility enhancement and must not block a snapshot.
        try:
            settings["org.gnome.desktop.interface.color-scheme"] = self._get(
                "org.gnome.desktop.interface", "color-scheme"
            )
        except (OSError, RuntimeError, KeyError):
            pass
        if desktop_style == "macos":
            settings.update({
                f"org.gnome.shell.extensions.dash-to-dock.{key}": self._get(
                    "org.gnome.shell.extensions.dash-to-dock", key
                )
                for key in self.DOCK_KEYS
            })

        extensions = {
            extension: self._extension_state(extension)
            for extension in self.EXTENSIONS
            if self._extension_available(extension)
        }
        snapshot = {
            "schema_version": 1,
            "transaction_id": str(uuid.uuid4()),
            "desktop_style": desktop_style,
            "settings": settings,
            "extensions": extensions,
        }
        _atomic_write(self.snapshot_path, json.dumps(snapshot, indent=2) + "\n")
        return self.snapshot_path

    def apply(self, user_type: str, desktop_style: str, high_contrast: bool = False) -> DesktopResult:
        mode_values = {
            "elder": ("1.25", "48"),
            "beginner": ("1.0", "24"),
            "advanced": ("1.0", "24"),
        }
        if user_type not in mode_values:
            return DesktopResult(False, f"Unsupported user mode: {user_type}")
        if desktop_style not in {"windows", "macos", "linux"}:
            return DesktopResult(False, f"Unsupported desktop style: {desktop_style}")

        if type(high_contrast) is not bool:
            return DesktopResult(False, "High contrast must be a boolean.")

        detected, message = self.detect()
        if not detected:
            return DesktopResult(False, message)

        required_extension = {
            "windows": "dash-to-panel@jderose9.github.com",
            "macos": "ubuntu-dock@ubuntu.com",
            "linux": None,
        }[desktop_style]
        snapshot_created = False
        try:
            if self.snapshot_path.exists():
                return DesktopResult(False, "A previous desktop transaction needs recovery. Restore the saved desktop snapshot before applying new settings.", True)
            if required_extension and not self._extension_available(required_extension):
                return DesktopResult(False, f"Required GNOME extension is unavailable: {required_extension}. Enable it in GNOME Extensions, then retry.")
            self.snapshot(desktop_style)
            snapshot_created = True
            for schema, key, value in DESKTOP_DEFAULTS:
                self._set(schema, key, value)
            apply_shortcuts(self._get, self._set)
            scaling, cursor = mode_values[user_type]
            self._set("org.gnome.desktop.interface", "text-scaling-factor", scaling)
            self._set("org.gnome.desktop.interface", "cursor-size", cursor)
            self._set(
                "org.gnome.desktop.a11y.interface", "high-contrast",
                "true" if high_contrast else "false",
            )
            self._set("org.gnome.desktop.wm.preferences", "button-layout", {
                "windows": "appmenu:minimize,maximize,close",
                "macos": "close,minimize,maximize:appmenu",
                "linux": "appmenu:minimize,maximize,close",
            }[desktop_style])
            for extension in self.EXTENSIONS:
                if self._extension_available(extension):
                    self._run_extension("disable", extension)
            if required_extension:
                self._run_extension("enable", required_extension)
            if desktop_style == "macos":
                dock_values = ("BOTTOM", "false", "false", "true")
                for key, value in zip(self.DOCK_KEYS, dock_values):
                    self._set("org.gnome.shell.extensions.dash-to-dock", key, value)
            return DesktopResult(True, f"Applied {desktop_style} layout and {user_type} mode.", True)
        except (OSError, RuntimeError, ValueError) as error:
            apply_message = str(error)
            if not snapshot_created:
                return DesktopResult(False, f"Could not prepare desktop settings: {apply_message}. No settings were changed.")
            rollback = self.restore()
            if rollback.success:
                return DesktopResult(
                    False,
                    f"{apply_message} Previous desktop settings were restored.",
                    False,
                    True,
                )
            return DesktopResult(
                False,
                f"{apply_message} Desktop rollback failed: {rollback.message}",
                True,
                False,
            )

    def commit(self) -> None:
        self.snapshot_path.unlink(missing_ok=True)

    def restore(self) -> DesktopResult:
        path = self.snapshot_path
        if not path.is_file():
            return DesktopResult(False, "No desktop snapshot is available.")
        try:
            snapshot = json.loads(path.read_text(encoding="utf-8"))
            if snapshot.get("schema_version") != 1:
                raise ValueError("Unsupported desktop snapshot schema")
            settings = snapshot["settings"]
            extensions = snapshot["extensions"]
            if not isinstance(settings, dict) or not isinstance(extensions, dict):
                raise TypeError("Invalid desktop snapshot structure")
        except (OSError, TypeError, ValueError, KeyError, json.JSONDecodeError) as error:
            return DesktopResult(False, f"Could not restore desktop settings: {error}", True, False)

        errors: list[str] = []
        for setting, value in settings.items():
            try:
                schema, key = setting.rsplit(".", 1)
                if not isinstance(value, str):
                    raise TypeError(f"Invalid value for {setting}")
                self._set(schema, key, value)
            except (OSError, RuntimeError, TypeError, ValueError) as error:
                errors.append(str(error))
        for extension, enabled in extensions.items():
            try:
                if not isinstance(extension, str) or not isinstance(enabled, bool):
                    raise TypeError("Invalid extension snapshot entry")
                self._run_extension("enable" if enabled else "disable", extension)
            except (OSError, RuntimeError, TypeError, ValueError) as error:
                errors.append(str(error))

        if errors:
            return DesktopResult(False, f"Could not restore desktop settings: {'; '.join(errors)}", True, False)
        path.unlink(missing_ok=True)
        return DesktopResult(True, "Previous desktop settings restored.", False, True)
