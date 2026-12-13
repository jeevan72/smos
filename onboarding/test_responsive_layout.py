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


@pytest.mark.parametrize("action", ["guide", "native", "skip", "already_enabled"])
def test_large_text_walkthrough(graphical_session, monkeypatch, action):
    from gi.repository import GLib
    from . import hub, large_text_guide

    class Settings:
        def __init__(self):
            self.value = GLib.Variant("d", 1.5) if action == "already_enabled" else None
            self.handlers = {}

        def connect(self, signal, callback):
            self.handlers[signal] = callback
            return signal

        def disconnect(self, signal):
            del self.handlers[signal]

        def get_user_value(self, _key):
            return self.value

        def get_double(self, _key):
            return self.value.get_double() if self.value is not None else 1.0

        def is_writable(self, _key):
            return True

        def set_double(self, key, value):
            return self.set_value(key, GLib.Variant("d", value))

        def set_value(self, key, value):
            self.value = value
            self.handlers[f"changed::{key}"](self, key)
            return True

        def reset(self, key):
            self.set_value(key, None)

    settings = Settings()
    launches = []
    monkeypatch.setattr(hub, "load_profile", lambda: None)
    monkeypatch.setattr(large_text_guide, "large_text_settings", lambda: settings)
    monkeypatch.setattr(large_text_guide.subprocess, "Popen", lambda argv, **_: launches.append(argv))
    window = hub.SimpleModeHub(None)
    key = large_text_guide.KEY
    try:
        window._show_page("help")
        window.help_question.set_text("Can you make my fonts bigger?")
        window.help_question.emit("activate")
        guide = window._large_text_guide
        assert guide.highlight.get_visible() == (action != "already_enabled")
        if action == "guide":
            guide.toggle.emit("state-set", True)
            assert settings.get_double(key) == 1.25
            assert not guide.highlight.get_visible() and guide.undo.get_visible()
            guide.undo.emit("clicked")
            assert settings.get_user_value(key) is None
            assert guide.highlight.get_visible()
        elif action == "native":
            guide.native.emit("clicked")
            assert launches == [["gnome-control-center", "universal-access"]]
            assert guide.highlight.get_visible()
            settings.set_double(key, 1.4)
            assert guide.instruction.get_text() == "Done. Large Text is on."
            assert not guide.highlight.get_visible() and not guide.undo.get_visible()
        elif action == "skip":
            guide.skip.emit("clicked")
            assert guide.instruction.get_text() == "Step skipped."
            assert settings.get_user_value(key) is None
        else:
            assert guide.instruction.get_text() == "Done. Large Text is on."
            assert settings.get_double(key) == 1.5
        guide.close()
        assert window._large_text_guide is None and not settings.handlers
    finally:
        if window._large_text_guide is not None:
            window._large_text_guide.close()
        window.destroy()


def test_document_walkthrough_tracks_skips_and_verified_wifi(graphical_session, monkeypatch):
    from . import hub
    from .document_walkthrough import DocumentWalkthrough
    from .help_search import GuideSection, HelpGuide

    monkeypatch.setattr(hub, "load_profile", lambda: None)
    monkeypatch.setattr(DocumentWalkthrough, "_start_wifi_check", lambda _: True)
    window = hub.SimpleModeHub(None)
    guide = HelpGuide("Connect to Wi-Fi", "wifi.md", (
        GuideSection("Connect", ("Select Wi-Fi", "Check connection"), numbered=True),
        GuideSection("Help", ("Open settings",)),
    ), check_wifi=True)
    try:
        window._open_document_walkthrough(guide)
        walkthrough = window._document_walkthrough
        assert walkthrough.instruction.get_text() == "Select Wi-Fi"
        walkthrough.skip.emit("clicked")
        assert walkthrough.instruction.get_text() == "Check connection"
        walkthrough.section.set_selected(1)
        walkthrough._finish_wifi_check(True)
        assert walkthrough.instruction.get_text() == "Open settings"
        walkthrough.section.set_selected(0)
        walkthrough.skip.emit("clicked")
        walkthrough._finish_wifi_check(False)
        assert walkthrough.counter.get_text() == "Step 2 of 2"
        walkthrough._finish_wifi_check(True)
        assert walkthrough.instruction.get_text() == "0 confirmed · 1 verified · 1 skipped"
        walkthrough.close()
        assert window._document_walkthrough is None and walkthrough.wifi_timer == 0
    finally:
        if window._document_walkthrough is not None:
            window._document_walkthrough.close()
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
