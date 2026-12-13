"""An offline walkthrough for GNOME's Large Text setting."""

from __future__ import annotations

import os
import subprocess

from gi.repository import Gio, Gtk


SCHEMA = "org.gnome.desktop.interface"
KEY = "text-scaling-factor"
LARGE_TEXT_SCALE = 1.25


def large_text_settings() -> Gio.Settings | None:
    desktop = set(os.environ.get("XDG_CURRENT_DESKTOP", "").casefold().split(":"))
    if desktop & {"hyprland", "sway"} or not desktop & {"gnome", "ubuntu"}:
        return None
    source = Gio.SettingsSchemaSource.get_default()
    schema = source.lookup(SCHEMA, True) if source else None
    if schema is None or not schema.has_key(KEY):
        return None
    return Gio.Settings.new_full(schema, None, None)


class LargeTextGuide(Gtk.ApplicationWindow):
    def __init__(self, parent: Gtk.ApplicationWindow, settings: Gio.Settings) -> None:
        super().__init__(
            application=parent.get_application(), transient_for=parent,
            destroy_with_parent=True, title="Show Me · Larger text",
        )
        self.settings = settings
        self.previous_value = None
        self.can_undo = False
        self.skipped = False
        self.set_default_size(420, 340)

        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        for edge in (page.set_margin_top, page.set_margin_bottom, page.set_margin_start, page.set_margin_end):
            edge(16)
        heading = Gtk.Label(label="Make text easier to read", xalign=0, wrap=True)
        heading.add_css_class("title-2")
        page.append(heading)
        self.instruction = Gtk.Label(xalign=0, wrap=True)
        page.append(self.instruction)

        self.highlight = Gtk.Frame()
        css = Gtk.CssProvider()
        css.load_from_data(b"frame { border: 3px solid currentColor; border-radius: 8px; }")
        self.highlight.get_style_context().add_provider(css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        row = Gtk.Box(spacing=10, margin_top=12, margin_bottom=12, margin_start=12, margin_end=12)
        row.append(Gtk.Image.new_from_icon_name("go-next-symbolic"))
        label = Gtk.Label(label="Large Text", hexpand=True, xalign=0, wrap=True)
        row.append(label)
        self.toggle = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.toggle.update_property([Gtk.AccessibleProperty.LABEL], ["Large Text"])
        self.toggle.connect("state-set", self._enable_large_text)
        row.append(self.toggle)
        self.highlight.set_child(row)
        page.append(self.highlight)

        self.native = Gtk.Button(label="Open Accessibility Settings")
        self.native.connect("clicked", self._open_native_settings)
        page.append(self.native)
        self.skip = Gtk.Button(label="Skip this step")
        self.skip.connect("clicked", self._skip)
        page.append(self.skip)
        self.undo = Gtk.Button(label="Undo text size change")
        self.undo.connect("clicked", self._undo)
        page.append(self.undo)
        done = Gtk.Button(label="Done")
        done.connect("clicked", lambda _button: self.close())
        page.append(done)
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroller.set_child(page)
        self.set_child(scroller)

        self.change_handler = self.settings.connect(f"changed::{KEY}", self._settings_changed)
        self.writable_handler = self.settings.connect(f"writable-changed::{KEY}", self._settings_changed)
        self._refresh()
        self.set_focus(self.toggle if self.highlight.get_visible() else done)

    def _settings_changed(self, _settings: Gio.Settings, _key: str) -> None:
        if self.settings.get_double(KEY) != LARGE_TEXT_SCALE:
            self.can_undo = False
        self._refresh()

    def _refresh(self) -> None:
        enabled = self.settings.get_double(KEY) > 1.0
        pending = not (enabled or self.skipped)
        writable = self.settings.is_writable(KEY)
        self.highlight.set_visible(pending and writable)
        self.native.set_visible(pending)
        self.skip.set_visible(pending)
        self.undo.set_visible(self.can_undo and not self.skipped and writable)
        if self.skipped:
            self.instruction.set_text("Step skipped.")
        elif enabled:
            self.instruction.set_text("Done. Large Text is on.")
        elif writable:
            self.instruction.set_text("Turn on the highlighted switch to make text bigger across your desktop.")
        else:
            self.instruction.set_text("Text size is locked in this session. You can skip this step.")

    def _enable_large_text(self, _switch: Gtk.Switch, active: bool) -> bool:
        if active and not self.skipped and self.settings.get_double(KEY) <= 1.0:
            self.previous_value = self.settings.get_user_value(KEY)
            self.can_undo = self.settings.set_double(KEY, LARGE_TEXT_SCALE)
            self._refresh()
            if not self.can_undo:
                self.instruction.set_text("Could not change text size. Try Accessibility Settings or skip this step.")
        return True

    def _undo(self, _button: Gtk.Button) -> None:
        if not self.can_undo or self.settings.get_double(KEY) != LARGE_TEXT_SCALE:
            self._refresh()
            return
        if not self.settings.is_writable(KEY):
            self.instruction.set_text("Text size is locked in this session.")
            return
        if self.previous_value is None:
            self.settings.reset(KEY)
        elif not self.settings.set_value(KEY, self.previous_value):
            self.instruction.set_text("Could not restore the previous text size.")
            return
        self.can_undo = False
        self._refresh()

    def _open_native_settings(self, _button: Gtk.Button) -> None:
        try:
            subprocess.Popen(["gnome-control-center", "universal-access"], start_new_session=True)
        except OSError:
            self.instruction.set_text("Open Settings → Accessibility → Seeing and turn on Large Text.")
        else:
            self.instruction.set_text("In Accessibility Settings, open Seeing and turn on Large Text. You can return here at any time.")

    def _skip(self, _button: Gtk.Button) -> None:
        self.skipped = True
        self._refresh()

    def stop_watching(self) -> None:
        self.settings.disconnect(self.change_handler)
        self.settings.disconnect(self.writable_handler)
