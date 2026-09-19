#!/usr/bin/env python3
"""SimpleMode's everyday launcher, app centre, and desktop settings surface."""

from __future__ import annotations

import os
import argparse
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

from .desktop import DesktopAdapter
from .catalogs import catalogue_path
from .hub_decisions import (
    MODE_CHOICES,
    STYLE_CHOICES,
    installation_plan,
    profile_after_settings_apply,
    selected_settings,
    toggle_selection,
)
from .profile import Profile, load_profile, save_profile
from .software import Transaction, load_catalog, run_transaction

LOGO_PATH = Path(os.environ.get(
    "SIMPLEMODE_LOGO",
    "/usr/share/icons/hicolor/scalable/apps/simplemode.svg",
))
if not LOGO_PATH.exists():
    LOGO_PATH = Path(__file__).resolve().parent.parent / "debian" / "branding" / "icons" / "simplemode.svg"


class SimpleModeHub(Gtk.ApplicationWindow):
    def __init__(self, application: Gtk.Application, backend: str = "apt") -> None:
        super().__init__(application=application, title="SimpleMode")
        self.set_default_size(880, 600)
        self.backend = backend
        self.catalog = load_catalog(catalogue_path(backend))
        self.selected_apps: set[str] = set()
        self.profile = load_profile() or Profile("beginner", "linux")

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        root.set_margin_top(24)
        root.set_margin_bottom(24)
        root.set_margin_start(28)
        root.set_margin_end(28)
        root.append(self._navigation())

        self.stack = Gtk.Stack()
        self.stack.set_vexpand(True)
        self.stack.add_titled(self._home_page(), "home", "Home")
        self.stack.add_titled(self._apps_page(), "apps", "Apps")
        self.stack.add_titled(self._settings_page(), "settings", "Settings")
        self.stack.add_titled(self._help_page(), "help", "Help")
        root.append(self.stack)
        self.set_child(root)

    def _navigation(self) -> Gtk.Widget:
        row = Gtk.Box(spacing=8)
        title_box = Gtk.Box(spacing=8)
        logo = Gtk.Picture.new_for_filename(str(LOGO_PATH)) if LOGO_PATH.exists() else None
        if logo is not None:
            logo.set_size_request(28, 30)
            logo.set_can_shrink(True)
            title_box.append(logo)
        title = Gtk.Label(label="SimpleMode")
        title.add_css_class("title-1")
        title_box.append(title)
        title_box.set_hexpand(True)
        title_box.set_halign(Gtk.Align.START)
        row.append(title_box)
        for page, label in (("home", "Home"), ("apps", "Applications"), ("settings", "Settings"), ("help", "Help")):
            button = Gtk.Button(label=label)
            button.connect("clicked", lambda _button, page_name=page: self.stack.set_visible_child_name(page_name))
            row.append(button)
        return row

    @staticmethod
    def _page(title: str, subtitle: str) -> Gtk.Box:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        heading = Gtk.Label(label=title)
        heading.add_css_class("title-2")
        heading.set_halign(Gtk.Align.START)
        page.append(heading)
        detail = Gtk.Label(label=subtitle)
        detail.set_halign(Gtk.Align.START)
        detail.set_wrap(True)
        page.append(detail)
        return page

    def _home_page(self) -> Gtk.Widget:
        page = self._page(
            f"Welcome, {self.profile.user_type.title()} user",
            "Use clear, guided actions. Advanced Linux tools remain available when you need them.",
        )
        grid = Gtk.Grid(column_spacing=12, row_spacing=12)
        for index, (label, callback) in enumerate((
            ("Applications", lambda: self.stack.set_visible_child_name("apps")),
            ("Settings", lambda: self.stack.set_visible_child_name("settings")),
            ("Ask SimpleMode", self._launch_assistant),
            ("Set up again", self._launch_onboarding),
        )):
            button = Gtk.Button(label=label)
            button.set_size_request(190, 92)
            button.connect("clicked", lambda _button, action=callback: action())
            grid.attach(button, index % 2, index // 2, 1, 1)
        page.append(grid)
        return page

    def _apps_page(self) -> Gtk.Widget:
        page = self._page("Applications", "Choose optional applications from the curated SimpleMode catalogue.")
        self.app_status = Gtk.Label()
        self.app_status.set_halign(Gtk.Align.START)
        page.append(self.app_status)
        list_box = Gtk.ListBox()
        list_box.set_selection_mode(Gtk.SelectionMode.NONE)
        for app in self.catalog:
            if app.state == "builtin":
                continue
            row = Gtk.Box(spacing=12)
            row.set_margin_top(8)
            row.set_margin_bottom(8)
            name = Gtk.Label(label=f"{app.name}\n{app.description}")
            name.set_wrap(True)
            name.set_xalign(0)
            name.set_hexpand(True)
            check = Gtk.CheckButton(label="Install")
            check.set_sensitive(not app.installed)
            check.set_active(app.id in self.selected_apps)
            check.connect("toggled", self._toggle_app, app.id)
            row.append(name)
            row.append(check)
            list_box.append(row)
        scroll = Gtk.ScrolledWindow()
        scroll.set_vexpand(True)
        scroll.set_child(list_box)
        page.append(scroll)
        install = Gtk.Button(label="Install selected applications")
        install.add_css_class("suggested-action")
        install.connect("clicked", self._install_selected)
        page.append(install)
        return page

    def _toggle_app(self, check: Gtk.CheckButton, app_id: str) -> None:
        self.selected_apps = set(toggle_selection(self.catalog, self.selected_apps, app_id, check.get_active()))

    def _install_selected(self, _button: Gtk.Button) -> None:
        transaction = installation_plan(self.catalog, self.selected_apps, self.backend)
        if transaction is None:
            self.app_status.set_text("No new applications are selected.")
            return
        dialog = Gtk.AlertDialog(message="Install the selected applications?", detail="SimpleMode will use the Ubuntu package manager and ask for authorization.")
        dialog.set_buttons(["Cancel", "Install"])
        dialog.choose(self, None, self._install_response, transaction)

    def _install_response(self, dialog: Gtk.AlertDialog, result: object, transaction: object) -> None:
        try:
            accepted = dialog.choose_finish(result) == 1
        except GLib.Error:
            accepted = False
        if not accepted or not isinstance(transaction, Transaction):
            return
        self.app_status.set_text("Installing applications…")
        threading.Thread(target=self._run_install, args=(transaction,), daemon=True).start()

    def _run_install(self, transaction: object) -> None:
        try:
            code = run_transaction(transaction)  # type: ignore[arg-type]
            message = "Applications installed." if code == 0 else f"Installation stopped with exit code {code}."
        except (OSError, RuntimeError) as error:
            message = f"Could not install applications: {error}"
        GLib.idle_add(self.app_status.set_text, message)

    def _settings_page(self) -> Gtk.Widget:
        page = self._page("Settings", "Change SimpleMode’s accessibility mode and familiar desktop layout.")
        self.mode_drop = Gtk.DropDown.new_from_strings(MODE_CHOICES)
        self.mode_drop.set_selected(MODE_CHOICES.index(self.profile.user_type))
        self.style_drop = Gtk.DropDown.new_from_strings(STYLE_CHOICES)
        self.style_drop.set_selected(STYLE_CHOICES.index(self.profile.desktop_style))
        self.style_drop.connect("notify::selected", self._update_layout_preview)
        self.contrast_toggle = Gtk.CheckButton(label="Use high-contrast colours")
        self.contrast_toggle.set_active(self.profile.high_contrast)
        for label, control in (("Experience mode", self.mode_drop), ("Desktop layout", self.style_drop)):
            row = Gtk.Box(spacing=12)
            text = Gtk.Label(label=label)
            text.set_hexpand(True)
            text.set_halign(Gtk.Align.START)
            row.append(text)
            row.append(control)
            page.append(row)
        self.settings_status = Gtk.Label()
        self.settings_status.set_halign(Gtk.Align.START)
        page.append(self.settings_status)
        page.append(self.contrast_toggle)
        self.layout_preview = Gtk.Label()
        self.layout_preview.set_halign(Gtk.Align.START)
        self.layout_preview.set_wrap(True)
        self.layout_preview.add_css_class("card")
        page.append(self.layout_preview)
        self._update_layout_preview()
        apply_button = Gtk.Button(label="Apply settings")
        apply_button.add_css_class("suggested-action")
        apply_button.connect("clicked", self._apply_settings)
        page.append(apply_button)
        return page

    def _update_layout_preview(self, *_args: object) -> None:
        if not hasattr(self, "layout_preview"):
            return
        style = STYLE_CHOICES[self.style_drop.get_selected()]
        previews = {
            "windows": "Windows layout preview\nBottom taskbar · Start menu · familiar window controls",
            "macos": "macOS layout preview\nBottom-centered dock · top panel · left-side window controls",
            "linux": "Linux layout preview\nNative GNOME layout · standard panel and workspace controls",
        }
        self.layout_preview.set_text(previews[style])

    def _apply_settings(self, _button: Gtk.Button) -> None:
        mode, style = selected_settings(self.mode_drop.get_selected(), self.style_drop.get_selected())
        result = DesktopAdapter().apply(mode, style, self.contrast_toggle.get_active())
        updated_profile = profile_after_settings_apply(
            self.profile, mode, style, result.success,
            high_contrast=self.contrast_toggle.get_active(),
        )
        if updated_profile is not self.profile:
            self.profile = updated_profile
            save_profile(self.profile)
        self.settings_status.set_text(result.message)

    def _help_page(self) -> Gtk.Widget:
        page = self._page("Help", "Ask for help with Wi-Fi, applications, printers, files, permissions, updates, or terminal commands.")
        button = Gtk.Button(label="Open SimpleMode Assistant")
        button.add_css_class("suggested-action")
        button.connect("clicked", lambda _button: self._launch_assistant())
        page.append(button)
        return page

    @staticmethod
    def _launch_assistant() -> None:
        for terminal in ("x-terminal-emulator", "gnome-terminal", "xfce4-terminal"):
            if shutil.which(terminal):
                subprocess.Popen([terminal, "-e", "simplemode-assistant"], start_new_session=True)
                return
        raise RuntimeError("No supported terminal is available for the assistant.")

    @staticmethod
    def _launch_onboarding() -> None:
        subprocess.Popen(["simplemode-onboarding"], start_new_session=True)


class SimpleModeHubApplication(Gtk.Application):
    def __init__(self, backend: str = "apt") -> None:
        super().__init__(application_id="org.simplemode.Hub")
        self.backend = backend

    def do_activate(self) -> None:
        SimpleModeHub(self, self.backend).present()


def main() -> int:
    parser = argparse.ArgumentParser(description="SimpleMode Hub")
    parser.add_argument("--backend", choices=("apt", "pacman"), default="apt", help="Explicit package catalogue; APT is the Ubuntu default")
    args, gtk_args = parser.parse_known_args()
    if "DISPLAY" not in os.environ and "WAYLAND_DISPLAY" not in os.environ:
        print("No graphical session is available.", file=sys.stderr)
        return 2
    return SimpleModeHubApplication(args.backend).run([sys.argv[0], *gtk_args])


if __name__ == "__main__":
    raise SystemExit(main())
