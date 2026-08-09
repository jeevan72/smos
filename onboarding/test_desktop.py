import json
import os
import subprocess
from pathlib import Path

from .desktop import DesktopAdapter


class DesktopRunner:
    def __init__(self, fail_button_layout_once: bool = False) -> None:
        self.calls: list[list[str]] = []
        self.fail_button_layout_once = fail_button_layout_once
        self.settings = {
            ("org.gnome.desktop.interface", "text-scaling-factor"): "1.0",
            ("org.gnome.desktop.interface", "cursor-size"): "24",
            ("org.gnome.desktop.wm.preferences", "button-layout"): "appmenu:minimize,maximize,close",
            ("org.gnome.shell.extensions.dash-to-dock", "dock-position"): "LEFT",
            ("org.gnome.shell.extensions.dash-to-dock", "extend-height"): "true",
            ("org.gnome.shell.extensions.dash-to-dock", "dock-fixed"): "true",
            ("org.gnome.shell.extensions.dash-to-dock", "intellihide"): "false",
        }

    def __call__(self, argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        self.calls.append(argv)
        if argv == ["gsettings", "list-schemas"]:
            return subprocess.CompletedProcess(argv, 0, "", "")
        if argv[:3] == ["gnome-extensions", "info", "dash-to-panel@jderose9.github.com"]:
            return subprocess.CompletedProcess(argv, 0, "State: DISABLED\n", "")
        if argv[:3] == ["gnome-extensions", "info", "ubuntu-dock@ubuntu.com"]:
            return subprocess.CompletedProcess(argv, 0, "State: ENABLED\n", "")
        if argv[:2] == ["gnome-extensions", "disable"] or argv[:2] == ["gnome-extensions", "enable"]:
            return subprocess.CompletedProcess(argv, 0, "", "")
        if argv[:2] == ["gsettings", "get"]:
            value = self.settings[(argv[2], argv[3])]
            return subprocess.CompletedProcess(argv, 0, value + "\n", "")
        if argv[:2] == ["gsettings", "set"]:
            if self.fail_button_layout_once and argv[3] == "button-layout":
                self.fail_button_layout_once = False
                return subprocess.CompletedProcess(argv, 1, "", "failed")
            self.settings[(argv[2], argv[3])] = argv[4]
            return subprocess.CompletedProcess(argv, 0, "", "")
        raise AssertionError(argv)


def test_snapshot_captures_dock_settings(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "session")
    runner = DesktopRunner()
    adapter = DesktopAdapter(runner=runner, home=tmp_path)

    adapter.apply("beginner", "macos")

    snapshot = json.loads((tmp_path / ".local/state/simplemode/desktop-snapshot.json").read_text())
    assert snapshot["schema_version"] == 1
    assert snapshot["settings"]["org.gnome.shell.extensions.dash-to-dock.dock-position"] == "LEFT"
    assert snapshot["settings"]["org.gnome.shell.extensions.dash-to-dock.intellihide"] == "false"


def test_apply_failure_restores_settings_and_consumes_snapshot(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "session")
    runner = DesktopRunner(fail_button_layout_once=True)
    adapter = DesktopAdapter(runner=runner, home=tmp_path)

    result = adapter.apply("beginner", "macos")

    assert not result.success
    assert result.rollback_success is True
    assert "restored" in result.message
    assert not (tmp_path / ".local/state/simplemode/desktop-snapshot.json").exists()


def test_invalid_input_does_not_create_snapshot(tmp_path: Path) -> None:
    adapter = DesktopAdapter(runner=DesktopRunner(), home=tmp_path)

    result = adapter.apply("invalid", "linux")

    assert not result.success
    assert not (tmp_path / ".local/state/simplemode/desktop-snapshot.json").exists()


def test_invalid_snapshot_is_not_applied(tmp_path: Path) -> None:
    snapshot_path = tmp_path / ".local/state/simplemode/desktop-snapshot.json"
    snapshot_path.parent.mkdir(parents=True)
    snapshot_path.write_text('{"schema_version": 99}', encoding="utf-8")
    adapter = DesktopAdapter(runner=DesktopRunner(), home=tmp_path)

    result = adapter.restore()

    assert not result.success
    assert result.rollback_success is False
