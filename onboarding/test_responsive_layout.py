"""Real GTK sizing checks; skip when a graphical GTK session is unavailable."""

import pytest

gi = pytest.importorskip("gi", reason="GTK is needed for real window measurements")
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gtk


@pytest.fixture
def graphical_session():
    Gtk.init()
    if Gdk.Display.get_default() is None:
        pytest.skip("No graphical display available")


@pytest.mark.parametrize("width", [360, 640, 1024])
@pytest.mark.parametrize("application", ["hub", "setup"])
def test_pages_fit_resized_windows(graphical_session, monkeypatch, width, application):
    from . import hub
    from .app import OnboardingWindow
    monkeypatch.setattr(hub, "load_profile", lambda: None)
    if application == "hub":
        window = hub.SimpleModeHub(None)
        stack = window.stack
        pages = ("home", "apps", "software", "settings", "help")
    else:
        window = OnboardingWindow(None)
        stack = window.pages
        pages = ("mode", "style", "software", "review")
    try:
        root = window.get_child()
        brand_icon = root.get_first_child().get_first_child().get_first_child()
        if isinstance(brand_icon, Gtk.Image):
            _, natural_height, *_ = brand_icon.measure(Gtk.Orientation.VERTICAL, -1)
            assert natural_height <= 36, "Brand artwork must not fill the window header"
        for page in pages:
            stack.set_visible_child_name(page)
            minimum, *_ = root.measure(Gtk.Orientation.HORIZONTAL, -1)
            assert minimum <= 360, (application, page, minimum)
            # Allocate directly to keep these checks independent of the host
            # compositor's floating/tiling policy.
            root.allocate(width, 480, -1, None)
            if application == "hub":
                assert window.apply_button.get_width() <= width
            else:
                assert window.next_button.get_width() <= width
    finally:
        window.destroy()


def test_navigation_wraps_on_small_screens(graphical_session, monkeypatch):
    from . import hub
    monkeypatch.setattr(hub, "load_profile", lambda: None)
    window = hub.SimpleModeHub(None)
    try:
        root = window.get_child()
        root.allocate(360, 480, -1, None)
        home = window.navigation_buttons["home"].get_parent()
        help_button = window.navigation_buttons["help"].get_parent()
        assert home.get_allocation().y < help_button.get_allocation().y
        window._show_page("settings")
        assert window.navigation_buttons["settings"].has_css_class("suggested-action")
        assert not window.navigation_buttons["home"].has_css_class("suggested-action")
    finally:
        window.destroy()


def test_settings_exposes_native_controls_without_changing_desktop(graphical_session, monkeypatch):
    from . import hub
    monkeypatch.setattr(hub, "load_profile", lambda: None)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "Hyprland")
    monkeypatch.setattr(hub.shutil, "which", lambda _: None)
    monkeypatch.setattr(hub.subprocess, "Popen", lambda *_a, **_kw: pytest.fail("Unexpected desktop launch"))
    window = hub.SimpleModeHub(None)
    try:
        window._show_page("settings")
        buttons = []
        def visit(widget):
            if isinstance(widget, Gtk.Button):
                buttons.append(widget)
            child = widget.get_first_child()
            while child is not None:
                visit(child)
                child = child.get_next_sibling()
        visit(window.stack.get_visible_child())
        native, = [button for button in buttons if button.get_label() == "System settings"]
        native.emit("clicked")
        assert "Hyprland / Sway" in window.settings_status.get_text()
        displays, = [button for button in buttons if button.get_label() == "Display settings"]
        displays.emit("clicked")
        assert "nwg-displays" in window.settings_status.get_text()
        for label, tool in (("Network / Wi-Fi", "nm-connection-editor"), ("Sound", "pavucontrol"), ("Bluetooth", "blueman-manager")):
            action, = [button for button in buttons if button.get_label() == label]
            action.emit("clicked")
            assert tool in window.settings_status.get_text()
            assert "Could not open" in window.settings_status.get_text()
        assert not window._applying_settings
    finally:
        window.destroy()
