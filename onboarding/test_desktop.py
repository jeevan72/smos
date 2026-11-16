import json
import os
import subprocess
from pathlib import Path

from .desktop import DesktopAdapter
from .shortcuts import CUSTOM_SCHEMA, DESKTOP_DEFAULTS, MEDIA_SCHEMA, SHORTCUTS, shortcut_path, shortcut_settings
import pytest


class DesktopRunner:
    def __init__(self, fail_button_layout_once: bool = False) -> None:
        self.calls: list[list[str]] = []
        self.fail_button_layout_once = fail_button_layout_once
        self.settings = {
            ("org.gnome.desktop.interface", "text-scaling-factor"): "1.0",
            ("org.gnome.desktop.interface", "cursor-size"): "24",
            ("org.gnome.desktop.wm.preferences", "button-layout"): "appmenu:minimize,maximize,close",
            ("org.gnome.desktop.a11y.interface", "high-contrast"): "false",
            ("org.gnome.shell.extensions.dash-to-dock", "dock-position"): "LEFT",
            ("org.gnome.shell.extensions.dash-to-dock", "extend-height"): "true",
            ("org.gnome.shell.extensions.dash-to-dock", "dock-fixed"): "true",
            ("org.gnome.shell.extensions.dash-to-dock", "intellihide"): "false",
        }
        self.settings.update({(schema, key): value for schema, key, value in DESKTOP_DEFAULTS})
        self.settings.update({setting: "''" for setting in shortcut_settings()})
        self.settings[(MEDIA_SCHEMA, "custom-keybindings")] = "['/existing/']"
        self.settings[("org.gnome.shell.keybindings", "toggle-overview")] = "['<Super>s', '<Alt>F1']"
        self.settings[("org.gnome.desktop.wm.keybindings", "show-desktop")] = "['<Super>d', '<Control><Alt>d']"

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


def test_desktop_commands_have_a_timeout(tmp_path: Path) -> None:
    def runner(argv, **kwargs):
        assert kwargs["timeout"] == 5
        raise subprocess.TimeoutExpired(argv, kwargs["timeout"])

    adapter = DesktopAdapter(runner=runner, home=tmp_path)
    with pytest.raises(RuntimeError, match="timed out"):
        adapter._run(["gsettings", "list-schemas"])


def test_detection_recovers_from_a_stalled_desktop(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "session")
    def runner(argv, **kwargs):
        raise subprocess.TimeoutExpired(argv, kwargs["timeout"])
    result = DesktopAdapter(runner=runner, home=tmp_path).apply("beginner", "linux")
    assert not result.success
    assert "timed out" in result.message


def test_high_contrast_uses_accessibility_setting_and_restores(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "session")
    runner = DesktopRunner()
    adapter = DesktopAdapter(runner=runner, home=tmp_path)
    result = adapter.apply("elder", "linux", high_contrast=True)
    assert result.success
    assert runner.settings[("org.gnome.desktop.a11y.interface", "high-contrast")] == "true"
    assert not any(call[:2] == ["gsettings", "set"] and call[3] == "color-scheme" for call in runner.calls)
    assert adapter.restore().success
    assert runner.settings[("org.gnome.desktop.a11y.interface", "high-contrast")] == "false"


def test_shortcuts_preserve_existing_bindings_and_restore(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "session")
    runner = DesktopRunner()
    runner.settings[("org.gnome.mutter", "edge-tiling")] = "false"
    runner.settings[("org.gnome.desktop.peripherals.keyboard", "delay")] = "500"
    before = runner.settings.copy()
    adapter = DesktopAdapter(runner=runner, home=tmp_path)
    assert adapter.apply("beginner", "linux").success
    assert runner.settings[("org.gnome.mutter", "edge-tiling")] == "true"
    assert runner.settings[("org.gnome.desktop.peripherals.keyboard", "delay")] == "250"
    assert "/existing/" in runner.settings[(MEDIA_SCHEMA, "custom-keybindings")]
    for name, _, command, binding in SHORTCUTS:
        schema = f"{CUSTOM_SCHEMA}:{shortcut_path(name)}"
        assert runner.settings[(schema, "command")] == repr(command)
        assert runner.settings[(schema, "binding")] == repr(binding)
    assert runner.settings[("org.gnome.shell.keybindings", "toggle-overview")] == "['<Alt>F1']"
    assert runner.settings[("org.gnome.desktop.wm.keybindings", "show-desktop")] == "['<Control><Alt>d']"
    assert adapter.restore().success
    assert runner.settings == before


def test_shortcut_failure_rolls_back_all_desktop_changes(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "session")
    runner = DesktopRunner()
    before = runner.settings.copy()
    failed = False
    def fail_binding_once(argv, **kwargs):
        nonlocal failed
        if argv[:2] == ["gsettings", "set"] and argv[3] == "binding" and not failed:
            failed = True
            return subprocess.CompletedProcess(argv, 1, "", "shortcut failed")
        return runner(argv, **kwargs)
    adapter = DesktopAdapter(runner=fail_binding_once, home=tmp_path)
    result = adapter.apply("beginner", "linux")
    assert not result.success and result.rollback_success
    assert runner.settings == before


@pytest.mark.parametrize("desktop", ["Hyprland", "GNOME:Hyprland", "Sway", "KDE", ""])
def test_unsupported_desktop_never_runs_settings(tmp_path, monkeypatch, desktop):
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", desktop)
    runner = DesktopRunner()
    result = DesktopAdapter(runner=runner, home=tmp_path).apply("elder", "windows")
    assert not result.success
    assert "native" in result.message
    assert runner.calls == []


def test_composite_gnome_session_is_supported(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME:GNOME-Classic")
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "session")
    assert DesktopAdapter(runner=DesktopRunner(), home=tmp_path).detect()[0]


def test_non_boolean_contrast_never_runs_commands(tmp_path):
    runner = DesktopRunner()
    result = DesktopAdapter(runner=runner, home=tmp_path).apply("elder", "linux", "false")
    assert not result.success
    assert not runner.calls


def test_snapshot_failure_does_not_report_rollback_or_change_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "session")
    runner = DesktopRunner()
    adapter = DesktopAdapter(runner=runner, home=tmp_path)
    def fail(_style):
        raise OSError("disk full")
    monkeypatch.setattr(adapter, "snapshot", fail)
    result = adapter.apply("elder", "linux")
    assert not result.success and not result.rollback_available
    assert "No settings were changed" in result.message
    assert not any(call[:2] == ["gsettings", "set"] for call in runner.calls)


def test_native_linux_layout_works_without_extensions_tool(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "session")
    runner = DesktopRunner()
    def plain_gnome(argv, **kwargs):
        if argv[0] == "gnome-extensions":
            raise FileNotFoundError("gnome-extensions")
        return runner(argv, **kwargs)
    adapter = DesktopAdapter(runner=plain_gnome, home=tmp_path)
    assert adapter.apply("beginner", "linux").success
    assert not any("dash-to-dock" in arg for call in runner.calls for arg in call)
    assert adapter.restore().success


def test_pending_snapshot_is_preserved_for_recovery(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "session")
    runner = DesktopRunner()
    adapter = DesktopAdapter(runner=runner, home=tmp_path)
    assert adapter.apply("beginner", "linux").success
    snapshot = adapter.snapshot_path.read_bytes()
    runner.calls.clear()
    result = adapter.apply("elder", "linux")
    assert not result.success and result.rollback_available
    assert adapter.snapshot_path.read_bytes() == snapshot
    assert not any(call[:2] == ["gsettings", "set"] for call in runner.calls)
    assert adapter.restore().success
