"""Exercise Hub workers without requiring a graphical desktop or GTK."""

import importlib.util
from pathlib import Path
import sys
import threading
from types import ModuleType, SimpleNamespace

import pytest

from .desktop import DesktopResult
from .profile import Profile


@pytest.fixture
def hub_module(monkeypatch):
    gi = ModuleType("gi")
    gi.require_version = lambda *_: None
    repository = ModuleType("gi.repository")
    repository.Gtk = SimpleNamespace(ApplicationWindow=object, Application=object)
    repository.Gio = SimpleNamespace()
    repository.GLib = SimpleNamespace()
    monkeypatch.setitem(sys.modules, "gi", gi)
    monkeypatch.setitem(sys.modules, "gi.repository", repository)
    # Do not cache the real layout module while gi points at our fake GTK:
    # graphical tests later in the same process need its real GTK bindings.
    layout = ModuleType("onboarding.layout")
    layout.flow_grid = lambda *_args, **_kwargs: None
    layout.scroll_page = lambda *_args, **_kwargs: None
    monkeypatch.setitem(sys.modules, "onboarding.layout", layout)
    spec = importlib.util.spec_from_file_location("onboarding._hub_test", Path(__file__).with_name("hub.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_hub(module):
    main_thread = threading.get_ident()
    class Control:
        sensitive = True
        text = ""
        def set_sensitive(self, value):
            assert threading.get_ident() == main_thread
            self.sensitive = value
        def set_text(self, value):
            assert threading.get_ident() == main_thread
            self.text = value
        def get_selected(self):
            return 0
        def get_active(self):
            return False
    hub = module.SimpleModeHub.__new__(module.SimpleModeHub)
    hub.profile = Profile("beginner", "linux")
    hub._applying_settings = False
    hub._installing = False
    hub._launching_dictation = False
    hub.catalog = ()
    hub.app_checks = {}
    hub.selected_apps = set()
    for name in ("apply_button", "restore_button", "mode_drop", "style_drop", "contrast_toggle", "settings_status", "install_button", "app_status", "hub_status"):
        setattr(hub, name, Control())
    return hub


@pytest.mark.parametrize("save_fails", [False, True])
def test_slow_settings_leave_the_ui_responsive(hub_module, monkeypatch, save_fails):
    hub = make_hub(hub_module)
    started = threading.Event()
    release = threading.Event()
    finished = threading.Event()
    pending = []
    saved = []
    class Adapter:
        def commit(self):
            saved.append("committed")
        def restore(self):
            saved.append("restored")
            return DesktopResult(True, "Previous desktop settings restored.")
        def apply(self, *_):
            started.set()
            assert release.wait(3)
            return DesktopResult(True, "Applied")
    def idle(callback, *args):
        pending.append((callback, args))
        finished.set()
    def save(profile):
        if save_fails:
            raise OSError("disk unavailable")
        saved.append(profile)
    monkeypatch.setattr(hub_module, "DesktopAdapter", Adapter)
    monkeypatch.setattr(hub_module, "save_profile", save)
    monkeypatch.setattr(hub_module.GLib, "idle_add", idle, raising=False)
    original = hub.profile
    try:
        hub._apply_settings(None)
        assert started.wait(3)
        assert hub._applying_settings and not hub.apply_button.sensitive
        assert hub.profile is original
        hub._apply_settings(None)  # Ignore a second click during the transaction.
        release.set()
        assert finished.wait(3)
    finally:
        release.set()
    assert len(pending) == 1
    callback, args = pending.pop()
    assert callback(*args) is False
    assert hub.apply_button.sensitive and not hub._applying_settings
    if save_fails:
        assert saved == ["restored"]
        assert hub.profile is original
        assert "disk unavailable" in hub.settings_status.text
    else:
        assert saved == [hub.profile, "committed"]
        assert hub.settings_status.text == "Applied"


def test_duplicate_install_confirmations_start_one_transaction(hub_module, monkeypatch):
    hub = make_hub(hub_module)
    jobs = []
    class Thread:
        def __init__(self, **kwargs):
            jobs.append(kwargs)
        def start(self):
            pass
    monkeypatch.setattr(hub_module.threading, "Thread", Thread)
    dialog = SimpleNamespace(choose_finish=lambda _: 1)
    transaction = hub_module.Transaction("apt", ("htop",))
    hub._install_response(dialog, None, transaction)
    hub._install_response(dialog, None, transaction)
    assert len(jobs) == 1
    assert hub._installing and not hub.install_button.sensitive
    assert hub._finish_install("done") is False
    assert not hub._installing and hub.install_button.sensitive


def test_hyprland_display_does_not_launch_gnome_panel(hub_module, monkeypatch):
    hub = make_hub(hub_module)
    monkeypatch.setenv('XDG_CURRENT_DESKTOP', 'Hyprland')
    monkeypatch.setattr(hub_module.shutil, 'which', lambda name: '/usr/bin/' + name if name == 'gnome-control-center' else None)
    calls = []
    monkeypatch.setattr(hub_module.subprocess, 'Popen', lambda *a, **k: calls.append(a))
    hub._open_display_settings(None)
    assert not calls
    assert 'wdisplays' in hub.settings_status.text


def test_hyprland_display_launches_available_native_panel(hub_module, monkeypatch):
    hub = make_hub(hub_module)
    monkeypatch.setenv('XDG_CURRENT_DESKTOP', 'Hyprland')
    monkeypatch.setattr(hub_module.shutil, 'which', lambda name: '/usr/bin/wdisplays' if name == 'wdisplays' else None)
    calls = []
    monkeypatch.setattr(hub_module.subprocess, 'Popen', lambda argv, **kw: (calls.append(argv) or SimpleNamespace(poll=lambda: None)))
    monkeypatch.setattr(hub_module.GLib, "timeout_add", lambda *_: None, raising=False)
    hub._open_display_settings(None)
    assert calls == [['/usr/bin/wdisplays']]


@pytest.mark.parametrize("error", [ValueError("bad profile"), KeyError("user_type"),
                                  TypeError("bad structure"), OSError("unreadable"),
                                  UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid")])
def test_profile_load_failure_uses_defaults_without_saving(hub_module, monkeypatch, error):
    hub = make_hub(hub_module)
    def fail():
        raise error
    monkeypatch.setattr(hub_module, "load_profile", fail)
    monkeypatch.setattr(hub_module, "save_profile", lambda *_: pytest.fail("Must not overwrite profile"))
    assert hub._load_initial_profile() == Profile("beginner", "linux")
    assert "Could not load" in hub.profile_warning
    assert "has not been changed" in hub.profile_warning


@pytest.mark.parametrize("profile", [None, Profile("elder", "macos", high_contrast=True)])
def test_initial_profile_load(hub_module, monkeypatch, profile):
    hub = make_hub(hub_module)
    monkeypatch.setattr(hub_module, "load_profile", lambda: profile)
    assert hub._load_initial_profile() == (profile or Profile("beginner", "linux"))
    assert hub.profile_warning == ""


@pytest.mark.parametrize("index", [-1, 4294967295])
def test_invalid_settings_selection_shows_feedback(hub_module, index):
    hub = make_hub(hub_module)
    hub.style_drop.get_selected = lambda: index
    hub.layout_preview = hub.settings_status
    hub._update_layout_preview()
    assert "Choose a desktop layout" in hub.layout_preview.text
    hub._apply_settings(None)
    assert "before applying" in hub.settings_status.text
    assert not hub._applying_settings and hub.apply_button.sensitive


def test_display_panel_launch_failure_tries_fallback(hub_module, monkeypatch):
    hub = make_hub(hub_module)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "Hyprland")
    monkeypatch.setattr(hub_module.shutil, "which", lambda name: "/usr/bin/" + name)
    calls = []
    def launch(argv, **kwargs):
        calls.append(argv)
        if len(calls) == 1:
            raise OSError("broken panel")
        return SimpleNamespace(poll=lambda: None)
    monkeypatch.setattr(hub_module.subprocess, "Popen", launch)
    monkeypatch.setattr(hub_module.GLib, "timeout_add", lambda *_: None, raising=False)
    hub._open_display_settings(None)
    assert [call[0] for call in calls] == ["/usr/bin/nwg-displays", "/usr/bin/wdisplays"]
    assert hub.settings_status.text == "Opening display settings…"


@pytest.mark.parametrize("action", ["_launch_assistant", "_launch_onboarding"])
def test_launch_failure_shows_status(hub_module, monkeypatch, action):
    hub = make_hub(hub_module)
    monkeypatch.setattr(hub_module.shutil, "which", lambda name: "/usr/bin/" + name)
    def fail(*args, **kwargs):
        raise OSError("launch unavailable")
    monkeypatch.setattr(hub_module.subprocess, "Popen", fail)
    getattr(hub, action)()
    assert "Could not open" in hub.hub_status.text
    assert "launch unavailable" in hub.hub_status.text


def test_missing_terminal_shows_status(hub_module, monkeypatch):
    hub = make_hub(hub_module)
    monkeypatch.setattr(hub_module.shutil, "which", lambda _: None)
    hub._launch_assistant()
    assert "No supported terminal" in hub.hub_status.text


def test_assistant_tries_next_terminal(hub_module, monkeypatch):
    hub = make_hub(hub_module)
    monkeypatch.setattr(hub_module.shutil, "which", lambda name: "/usr/bin/" + name)
    calls = []
    def launch(argv, **kwargs):
        calls.append(argv)
        if len(calls) == 1:
            raise OSError("broken terminal")
    monkeypatch.setattr(hub_module.subprocess, "Popen", launch)
    hub._launch_assistant()
    assert len(calls) == 2
    assert calls[1][0] == "/usr/bin/gnome-terminal"
    assert "opened" in hub.hub_status.text


@pytest.mark.parametrize("message", ["Applications installed.", "Installation stopped with exit code 1."])
def test_install_completion_refreshes_partial_success(hub_module, message):
    hub = make_hub(hub_module)
    hub.catalog = (SimpleNamespace(id="installed", installed=True),
                   SimpleNamespace(id="pending", installed=False))
    hub.selected_apps = {"installed", "pending"}
    class Check:
        def set_active(self, value):
            self.active = value
        def set_sensitive(self, value):
            self.sensitive = value
        def set_label(self, value):
            self.label = value
    hub.app_checks = {app.id: Check() for app in hub.catalog}
    hub._installing = True
    assert hub._finish_install(message) is False
    assert hub.selected_apps == {"pending"}
    installed, pending = (hub.app_checks[key] for key in ("installed", "pending"))
    assert not installed.active and not installed.sensitive and installed.label == "Installed"
    assert pending.active and pending.sensitive and pending.label == "Install"
    assert hub.app_status.text == message and not hub._installing


@pytest.mark.parametrize("outcome", ["success", "backend_error", "missing_module"])
def test_dictation_runs_off_ui_thread_and_reports_result(hub_module, monkeypatch, outcome):
    from tools.dictation import DictationError
    hub = make_hub(hub_module)
    main_thread = threading.get_ident()
    started, release, finished = (threading.Event() for _ in range(3))
    pending, calls = [], []
    fake = ModuleType("tools.dictation")
    def launch():
        assert threading.get_ident() != main_thread
        calls.append("launch")
        started.set()
        assert release.wait(3)
        if outcome == "backend_error":
            raise DictationError("Speech Note unavailable; check installation")
    fake.launch = launch
    monkeypatch.setitem(sys.modules, "tools.dictation", None if outcome == "missing_module" else fake)
    def idle(callback, *args):
        pending.append((callback, args))
        finished.set()
    monkeypatch.setattr(hub_module.GLib, "idle_add", idle, raising=False)
    try:
        hub._launch_dictation()
        assert hub._launching_dictation
        assert hub.hub_status.text == "Opening Speech Note…"
        if outcome != "missing_module":
            assert started.wait(3)
        hub._launch_dictation()  # Both entry points share one in-flight launch.
        release.set()
        assert finished.wait(3)
    finally:
        release.set()
    assert len(pending) == 1
    callback, args = pending.pop()
    assert callback(*args) is False
    assert not hub._launching_dictation
    if outcome == "success":
        assert "Speech Note opened" in hub.hub_status.text
    elif outcome == "backend_error":
        assert "check installation" in hub.hub_status.text
    else:
        assert "Could not open Speech Note" in hub.hub_status.text
    assert len(calls) == (0 if outcome == "missing_module" else 1)


def test_dictation_worker_start_failure_allows_retry(hub_module, monkeypatch):
    hub = make_hub(hub_module)
    class Thread:
        def __init__(self, **kwargs):
            pass
        def start(self):
            raise RuntimeError("no threads available")
    monkeypatch.setattr(hub_module.threading, "Thread", Thread)
    hub._launch_dictation()
    assert not hub._launching_dictation
    assert "no threads available" in hub.hub_status.text


@pytest.mark.parametrize("page_name", ["_home_page", "_help_page"])
def test_dictation_action_is_discoverable_on_home_and_help(hub_module, monkeypatch, page_name):
    hub = make_hub(hub_module)
    buttons, launches = [], []
    class Button:
        def __init__(self, label):
            self.label = label
            buttons.append(self)
        def connect(self, signal, callback):
            self.callback = callback
        def set_size_request(self, *_):
            pass
        def set_visible(self, *_):
            pass
        def add_css_class(self, *_):
            pass
    container = SimpleNamespace(append=lambda _: None)
    monkeypatch.setattr(hub_module.Gtk, "Button", Button, raising=False)
    monkeypatch.setattr(hub_module.Gtk, "Entry", lambda **_: SimpleNamespace(
        update_property=lambda *_: None, connect=lambda *_: None), raising=False)
    monkeypatch.setattr(hub_module.Gtk, "Label", lambda **_: object(), raising=False)
    monkeypatch.setattr(hub_module.Gtk, "AccessibleProperty", SimpleNamespace(LABEL=0), raising=False)
    monkeypatch.setattr(hub, "_page", lambda *_: container)
    monkeypatch.setattr(hub_module, "flow_grid", lambda *_args, **_kwargs: container)
    monkeypatch.setattr(hub, "_launch_dictation", lambda: launches.append(True))
    getattr(hub, page_name)()
    action, = [button for button in buttons if button.label == "Dictation / Speech Note"]
    action.callback(action)
    assert launches == [True]


@pytest.mark.parametrize("desktop,display,command", [
    ("ubuntu:GNOME", True, ["gnome-control-center", "display"]),
    ("GNOME", False, ["gnome-control-center"]),
    ("KDE", True, ["systemsettings", "kcm_kscreen"]),
    ("Plasma", False, ["systemsettings"]),
    ("XFCE", True, ["xfce4-display-settings"]),
    ("XFCE", False, ["xfce4-settings-manager"]),
    ("Hyprland", True, ["nwg-displays"]),
])
def test_native_settings_commands_and_failed_exit(hub_module, monkeypatch, desktop, display, command):
    hub = make_hub(hub_module)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", desktop)
    monkeypatch.setattr(hub_module.shutil, "which", lambda name: "/usr/bin/" + name)
    calls, pending = [], []
    def launch(argv, **kwargs):
        assert kwargs == {"start_new_session": True}
        calls.append(argv)
        return SimpleNamespace(poll=lambda: 7)
    monkeypatch.setattr(hub_module.subprocess, "Popen", launch)
    monkeypatch.setattr(hub_module.GLib, "timeout_add", lambda ms, callback: pending.append(callback), raising=False)
    hub._open_native_settings(display)
    assert calls == [["/usr/bin/" + command[0], *command[1:]]]
    assert pending.pop()() is False
    assert "exited with code 7" in hub.settings_status.text
    assert "terminal" in hub.settings_status.text


@pytest.mark.parametrize("desktop,display", [("unknown", True), ("", False), ("GNOME:Hyprland", False)])
def test_unsupported_native_controls_do_not_launch(hub_module, monkeypatch, desktop, display):
    hub = make_hub(hub_module)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", desktop)
    monkeypatch.setattr(hub_module.subprocess, "Popen", lambda *_a, **_kw: pytest.fail("Unexpected launch"))
    hub._open_native_settings(display)
    assert "settings" in hub.settings_status.text


def test_missing_gnome_panel_has_gnome_advice(hub_module, monkeypatch):
    hub = make_hub(hub_module)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    monkeypatch.setattr(hub_module.shutil, "which", lambda _: None)
    hub._open_display_settings()
    assert "gnome-control-center" in hub.settings_status.text
    assert "Hyprland" not in hub.settings_status.text


def test_settings_thread_failure_reenables_controls(hub_module, monkeypatch):
    hub = make_hub(hub_module)
    class Thread:
        def __init__(self, **kwargs):
            pass
        def start(self):
            raise RuntimeError("thread unavailable")
    monkeypatch.setattr(hub_module.threading, "Thread", Thread)
    hub._apply_settings(None)
    assert not hub._applying_settings
    assert hub.apply_button.sensitive
    assert "thread unavailable" in hub.settings_status.text


@pytest.mark.parametrize("topic,tool,panel,kcm,package", [
    ("network", "nm-connection-editor", "network", "kcm_networkmanagement", "network-manager-applet"),
    ("sound", "pavucontrol", "sound", "kcm_pulseaudio", "pavucontrol"),
    ("bluetooth", "blueman-manager", "bluetooth", "kcm_bluetooth", "blueman"),
])
@pytest.mark.parametrize("desktop", ["Hyprland", "GNOME:Hyprland", "Sway", "unknown", "GNOME", "KDE", "Plasma"])
def test_topic_selection_fallback_missing_and_exit(hub_module, monkeypatch, topic, tool, panel, kcm, package, desktop):
    hub = make_hub(hub_module)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", desktop)
    monkeypatch.setattr(hub_module.shutil, "which", lambda name: "/usr/bin/" + name)
    calls, pending = [], []
    monkeypatch.setattr(hub_module.subprocess, "Popen", lambda argv, **kw: (calls.append(argv) or SimpleNamespace(poll=lambda: 9)))
    monkeypatch.setattr(hub_module.GLib, "timeout_add", lambda ms, cb: pending.append(cb), raising=False)
    hub._open_settings_topic(topic)
    expected = ["gnome-control-center", panel] if desktop == "GNOME" else ["systemsettings", kcm] if desktop in {"KDE", "Plasma"} else [tool]
    assert calls == [["/usr/bin/" + expected[0], *expected[1:]]]
    assert pending.pop()() is False
    assert "exited with code 9" in hub.settings_status.text
    assert tool in hub.settings_status.text
    monkeypatch.setattr(hub_module.shutil, "which", lambda name: "/usr/bin/" + name if name == tool else None)
    hub._open_settings_topic(topic)
    assert calls[-1] == ["/usr/bin/" + tool]
    monkeypatch.setattr(hub_module.shutil, "which", lambda _: None)
    hub._open_settings_topic(topic)
    assert package in hub.settings_status.text
    assert tool in hub.settings_status.text
    assert "Could not open" in hub.settings_status.text
    assert len(calls) == 2


def test_topic_spawn_error_tries_standalone_and_reports_errors(hub_module, monkeypatch):
    hub = make_hub(hub_module)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
    monkeypatch.setattr(hub_module.shutil, "which", lambda name: "/usr/bin/" + name)
    calls = []
    def fail(argv, **kwargs):
        calls.append(argv)
        raise OSError("permission denied")
    monkeypatch.setattr(hub_module.subprocess, "Popen", fail)
    hub._open_settings_topic("bluetooth")
    assert calls == [["/usr/bin/gnome-control-center", "bluetooth"], ["/usr/bin/blueman-manager"]]
    assert "permission denied" in hub.settings_status.text
    assert "blueman" in hub.settings_status.text


def test_unknown_topic_does_not_launch(hub_module, monkeypatch):
    hub = make_hub(hub_module)
    monkeypatch.setattr(hub_module.subprocess, "Popen", lambda *_a, **_kw: pytest.fail("Unexpected launch"))
    hub._open_settings_topic("invalid")
    assert "Choose" in hub.settings_status.text
