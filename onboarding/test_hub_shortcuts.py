"""Real GTK lifecycle checks for repeated desktop shortcut activation."""

from types import SimpleNamespace
import uuid

import pytest

gi = pytest.importorskip("gi")
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gtk


@pytest.fixture
def application(monkeypatch):
    Gtk.init()
    if Gdk.Display.get_default() is None:
        pytest.skip("No graphical display available")
    from . import hub
    monkeypatch.setattr(hub, "load_profile", lambda: None)
    app = hub.SimpleModeHubApplication()
    app.set_application_id(f"org.simplemode.Test{uuid.uuid4().hex}")
    app.register(None)
    yield app
    for window in app.get_windows():
        window.destroy()
    app.release()


def command(application, *args):
    return application.do_command_line(SimpleNamespace(get_arguments=lambda: ["simplemode-center", *args]))


def test_toggle_reuses_one_window_and_opens_applications(application):
    command(application, "--background")
    original = application.hub_window
    assert not original.get_visible()
    command(application, "--toggle")
    assert original.get_visible()
    assert original.stack.get_visible_child_name() == "apps"
    command(application, "--toggle")
    assert not original.get_visible()
    command(application, "--toggle")
    assert application.hub_window is original and original.get_visible()
    application.activate()
    assert len(application.get_windows()) == 1


def test_shortcuts_do_not_open_the_app_center(application):
    command(application, "--shortcuts")
    window = application.shortcuts_window
    assert application.hub_window is None
    assert window.get_visible()
    command(application, "--shortcuts")
    assert not window.get_visible()
    command(application, "--shortcuts")
    assert application.shortcuts_window is window and window.get_visible()
    minimum, *_ = window.get_child().measure(Gtk.Orientation.HORIZONTAL, -1)
    assert minimum <= 360


def test_closing_keeps_the_window_available(application):
    command(application, "--toggle")
    original = application.hub_window
    original.close()
    assert original in application.get_windows()
    assert not original.get_visible()
    command(application, "--toggle")
    assert application.hub_window is original and original.get_visible()


def test_desktop_actions_toggle_without_a_python_relaunch(application):
    application.activate_action("toggle", None)
    assert application.hub_window.get_visible()
    application.activate_action("toggle", None)
    assert not application.hub_window.get_visible()
    application.activate_action("shortcuts", None)
    assert application.shortcuts_window.get_visible()
    application.activate_action("shortcuts", None)
    assert not application.shortcuts_window.get_visible()
