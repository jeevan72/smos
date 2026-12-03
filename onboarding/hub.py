#!/usr/bin/env python3
"""SimpleMode's everyday launcher, app centre, and desktop settings surface."""

from __future__ import annotations

import os
import argparse
import shutil
import subprocess
import sys
import threading
from collections.abc import Sequence
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk

from .desktop import DesktopAdapter
from .help_search import HelpGuide, find_help, is_large_text_request
from .layout import flow_grid, scroll_page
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
from .shortcuts import SHORTCUT_HELP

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
        self.set_size_request(360, 360)
        self.backend = backend
        self.catalog = load_catalog(catalogue_path(backend))
        self.selected_apps: set[str] = set()
        self.profile = self._load_initial_profile()
        self._applying_settings = False
        self._installing = False
        self._launching_dictation = False
        self._large_text_guide = None
        self._document_walkthrough = None
        self._help_guide = None
        self._help_search_running = False

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        root.set_margin_top(16)
        root.set_margin_bottom(16)
        root.set_margin_start(16)
        root.set_margin_end(16)
        root.append(self._navigation())
        self.hub_status = Gtk.Label(label=self.profile_warning)
        self.hub_status.set_wrap(True)
        self.hub_status.set_xalign(0)
        root.append(self.hub_status)

        self.stack = Gtk.Stack()
        self.stack.set_vexpand(True)
        self.stack.add_titled(scroll_page(self._home_page()), "home", "Home")
        self.stack.add_titled(self._apps_page(), "apps", "Apps")
        self.stack.add_titled(scroll_page(self._software_page()), "software", "Install software")
        self.stack.add_titled(scroll_page(self._settings_page()), "settings", "Settings")
        self.stack.add_titled(scroll_page(self._help_page()), "help", "Help")
        root.append(self.stack)
        self.set_child(root)

    def _load_initial_profile(self) -> Profile:
        self.profile_warning = ""
        try:
            return load_profile() or Profile("beginner", "linux")
        except (OSError, KeyError, TypeError, ValueError) as error:
            self.profile_warning = (
                f"Could not load your saved preferences: {error}. "
                "Showing default choices; your saved file has not been changed."
            )
            return Profile("beginner", "linux")

    def _navigation(self) -> Gtk.Widget:
        row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        title_box = Gtk.Box(spacing=8)
        logo = Gtk.Image.new_from_file(str(LOGO_PATH)) if LOGO_PATH.exists() else None
        if logo is not None:
            logo.set_pixel_size(30)
            title_box.append(logo)
        title = Gtk.Label(label="SimpleMode")
        title.add_css_class("title-1")
        title_box.append(title)
        title_box.set_hexpand(True)
        title_box.set_halign(Gtk.Align.START)
        row.append(title_box)
        navigation = flow_grid(5, spacing=6)
        self.navigation_buttons: dict[str, Gtk.Button] = {}
        for page, label in (("home", "Home"), ("apps", "Applications"), ("software", "Software"), ("settings", "Settings"), ("help", "Help")):
            button = Gtk.Button(label=label)
            button.connect("clicked", lambda _button, page_name=page: self._show_page(page_name))
            self.navigation_buttons[page] = button
            navigation.append(button)
        self.navigation_buttons["home"].add_css_class("suggested-action")
        row.append(scroll_page(navigation, natural_height=True))
        return row

    def _show_page(self, page_name: str) -> None:
        self.stack.set_visible_child_name(page_name)
        for name, button in self.navigation_buttons.items():
            if name == page_name:
                button.add_css_class("suggested-action")
            else:
                button.remove_css_class("suggested-action")

    @staticmethod
    def _page(title: str, subtitle: str) -> Gtk.Box:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        heading = Gtk.Label(label=title)
        heading.add_css_class("title-2")
        heading.set_halign(Gtk.Align.START)
        heading.set_wrap(True)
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
        grid = flow_grid(2, spacing=12)
        for label, callback in (
            ("Applications", lambda: self._show_page("apps")),
            ("Install software", lambda: self._show_page("software")),
            ("Settings", lambda: self._show_page("settings")),
            ("Ask SimpleMode", self._launch_assistant),
            ("SimpleMode Voice", self._launch_simplemode_voice),
            ("Dictation / Speech Note", self._launch_dictation),
            ("Set up again", self._launch_onboarding),
        ):
            button = Gtk.Button(label=label)
            button.set_size_request(190, 92)
            button.connect("clicked", lambda _button, action=callback: action())
            grid.append(button)
        page.append(grid)
        return page

    def _software_page(self) -> Gtk.Widget:
        page = self._page(
            "Install software",
            "Browse APT, Snap, and Flatpak apps in one place, or choose a downloaded .deb, .snap, .flatpak, or .flatpakref file.",
        )
        browse = Gtk.Button(label="Browse all software")
        browse.add_css_class("suggested-action")
        browse.connect("clicked", self._open_software_center)
        page.append(browse)

        choose = Gtk.Button(label="Install a downloaded package")
        choose.connect("clicked", self._choose_package)
        page.append(choose)

        self.software_status = Gtk.Label(
            label="GNOME Software will show package details and ask you to authorize each installation."
        )
        self.software_status.set_wrap(True)
        self.software_status.set_halign(Gtk.Align.START)
        page.append(self.software_status)
        return page

    def _open_software_center(self, _button: Gtk.Button | None = None, local_file: str | None = None) -> None:
        executable = shutil.which("gnome-software")
        if executable is None:
            self.software_status.set_text(
                "GNOME Software is not installed. Install gnome-software and its Snap/Flatpak plugins, then try again."
            )
            return
        command = [executable]
        if local_file is not None:
            command.extend(("--local-filename", local_file))
        try:
            subprocess.Popen(command, start_new_session=True)
        except OSError as error:
            self.software_status.set_text(f"Could not open GNOME Software: {error}")
            return
        if local_file is None:
            self.software_status.set_text("Software catalog opened. Choose a source and review the app before installing.")
        else:
            self.software_status.set_text("Package opened in GNOME Software. Review its details before installing.")

    def _choose_package(self, _button: Gtk.Button) -> None:
        dialog = Gtk.FileDialog.new()
        dialog.set_title("Choose a package to install")
        dialog.set_accept_label("Open")
        package_filter = Gtk.FileFilter.new()
        package_filter.set_name("Linux packages")
        for pattern in ("*.deb", "*.snap", "*.flatpak", "*.flatpakref"):
            package_filter.add_pattern(pattern)
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(package_filter)
        dialog.set_filters(filters)
        dialog.set_default_filter(package_filter)
        dialog.open(self, None, self._package_selected)

    def _package_selected(self, dialog: Gtk.FileDialog, result: object) -> None:
        try:
            selected = dialog.open_finish(result)
        except GLib.Error:
            return
        path = selected.get_path()
        if path is None or Path(path).suffix.lower() not in {".deb", ".snap", ".flatpak", ".flatpakref"}:
            self.software_status.set_text("Choose a .deb, .snap, .flatpak, or .flatpakref file.")
            return
        self._open_software_center(local_file=path)

    def _apps_page(self) -> Gtk.Widget:
        page = self._page("Applications", "Choose optional applications from the curated SimpleMode catalogue.")
        self.app_status = Gtk.Label()
        self.app_status.set_halign(Gtk.Align.START)
        self.app_status.set_wrap(True)
        page.append(self.app_status)
        list_box = Gtk.ListBox()
        list_box.set_selection_mode(Gtk.SelectionMode.NONE)
        self.app_checks = {}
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
            check = Gtk.CheckButton(label="Installed" if app.installed else "Install")
            self.app_checks[app.id] = check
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
        self.install_button = Gtk.Button(label="Install selected applications")
        self.install_button.add_css_class("suggested-action")
        self.install_button.connect("clicked", self._install_selected)
        page.append(self.install_button)
        return page

    def _toggle_app(self, check: Gtk.CheckButton, app_id: str) -> None:
        self.selected_apps = set(toggle_selection(self.catalog, self.selected_apps, app_id, check.get_active()))

    def _install_selected(self, _button: Gtk.Button) -> None:
        if self._installing:
            return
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
        if not accepted or not isinstance(transaction, Transaction) or self._installing:
            return
        self._installing = True
        self.install_button.set_sensitive(False)
        self.app_status.set_text("Installing applications…")
        threading.Thread(target=self._run_install, args=(transaction,), daemon=True).start()

    def _run_install(self, transaction: object) -> None:
        try:
            code = run_transaction(transaction)  # type: ignore[arg-type]
            message = "Applications installed." if code == 0 else f"Installation stopped with exit code {code}."
        except (OSError, RuntimeError) as error:
            message = f"Could not install applications: {error}"
        GLib.idle_add(self._finish_install, message)

    def _finish_install(self, message: str) -> bool:
        for app in self.catalog:
            check = self.app_checks.get(app.id)
            if check is None:
                continue
            installed = app.installed
            if installed:
                self.selected_apps.discard(app.id)
            check.set_active(app.id in self.selected_apps)
            check.set_sensitive(not installed)
            check.set_label("Installed" if installed else "Install")
        self.app_status.set_text(message)
        self._installing = False
        self.install_button.set_sensitive(True)
        return False

    def _settings_page(self) -> Gtk.Widget:
        page = self._page("Settings", "Change SimpleMode’s accessibility mode and familiar desktop layout.")
        self.mode_drop = Gtk.DropDown.new_from_strings([mode.title() for mode in MODE_CHOICES])
        self.mode_drop.set_selected(MODE_CHOICES.index(self.profile.user_type))
        self.style_drop = Gtk.DropDown.new_from_strings(["Windows", "macOS", "Linux"])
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
        self.settings_status.set_wrap(True)
        page.append(self.settings_status)
        page.append(self.contrast_toggle)
        self.layout_preview = Gtk.Label()
        self.layout_preview.set_halign(Gtk.Align.START)
        self.layout_preview.set_wrap(True)
        self.layout_preview.add_css_class("card")
        page.append(self.layout_preview)
        self._update_layout_preview()
        self.apply_button = Gtk.Button(label="Apply settings")
        self.apply_button.add_css_class("suggested-action")
        self.apply_button.connect("clicked", self._apply_settings)
        page.append(self.apply_button)
        self.restore_button = Gtk.Button(label="Recover previous desktop settings")
        self.restore_button.connect("clicked", self._restore_settings)
        page.append(self.restore_button)
        native = Gtk.Button(label="System settings")
        native.connect("clicked", self._open_system_settings)
        page.append(native)
        guidance = Gtk.Label(label="SimpleMode layout presets require GNOME. Native settings below use your current desktop.")
        guidance.set_wrap(True)
        guidance.set_xalign(0)
        page.append(guidance)
        for topic, label in (("network", "Network / Wi-Fi"), ("sound", "Sound"), ("bluetooth", "Bluetooth")):
            button = Gtk.Button(label=label)
            button.connect("clicked", lambda _button, topic=topic: self._open_settings_topic(topic))
            page.append(button)
        displays = Gtk.Button(label="Display settings")
        displays.connect("clicked", self._open_display_settings)
        page.append(displays)
        shortcuts = Gtk.Label(label="Keyboard shortcuts\n" + "\n".join(f"{keys}: {description}" for keys, description in SHORTCUT_HELP))
        shortcuts.set_wrap(True)
        shortcuts.set_xalign(0)
        shortcuts.set_selectable(True)
        page.append(shortcuts)
        return page

    def _open_system_settings(self, _button: Gtk.Button | None = None) -> None:
        self._open_native_settings(display=False)

    def _open_display_settings(self, _button: Gtk.Button | None = None) -> None:
        self._open_native_settings(display=True)

    def _open_native_settings(self, display: bool) -> None:
        # Installed GNOME tools do not imply a running GNOME compositor.
        desktop = set(os.environ.get("XDG_CURRENT_DESKTOP", "").casefold().split(":"))
        title = "Display settings" if display else "System settings"
        if desktop & {"hyprland", "sway"}:
            if not display:
                self.settings_status.set_text(
                    "Hyprland / Sway have no universal System settings panel. Use your compositor's "
                    "configuration for keyboard and appearance. Use the Network / Wi-Fi, Sound, "
                    "Bluetooth and display buttons below for individual settings."
                )
                return
            candidates = (("nwg-displays",), ("wdisplays",))
            advice = "Use nwg-displays or wdisplays, or configure monitors in your Hyprland / Sway configuration."
        elif desktop & {"kde", "plasma"}:
            candidates = (("systemsettings", "kcm_kscreen"), ("systemsettings5", "kcm_kscreen")) if display else (("systemsettings",), ("systemsettings5",))
            advice = "Open KDE System Settings from the application menu; check that systemsettings is installed."
        elif "xfce" in desktop:
            candidates = (("xfce4-display-settings",),) if display else (("xfce4-settings-manager",),)
            advice = "Open Xfce Settings from the application menu; check that xfce4-settings is installed."
        elif desktop & {"gnome", "ubuntu"}:
            candidates = (("gnome-control-center", "display"),) if display else (("gnome-control-center",),)
            advice = "Open GNOME Settings from the application menu; check that gnome-control-center is installed."
        else:
            self.settings_status.set_text(
                "No supported desktop session was detected. Open your desktop's settings from its "
                "application menu. SimpleMode supports GNOME, KDE, Xfce and Hyprland / Sway display tools."
            )
            return
        self._launch_settings_panel(title, candidates, advice)

    def _open_settings_topic(self, topic: str) -> None:
        tools = {
            "network": ("Network / Wi-Fi", "nm-connection-editor", "network-manager-applet (Arch) or network-manager-gnome (Debian/Ubuntu)", "network", "kcm_networkmanagement"),
            "sound": ("Sound", "pavucontrol", "pavucontrol", "sound", "kcm_pulseaudio"),
            "bluetooth": ("Bluetooth", "blueman-manager", "blueman", "bluetooth", "kcm_bluetooth"),
        }
        if topic not in tools:
            self.settings_status.set_text("Choose Network / Wi-Fi, Sound or Bluetooth settings.")
            return
        title, tool, package, gnome_panel, kde_panel = tools[topic]
        desktop = set(os.environ.get("XDG_CURRENT_DESKTOP", "").casefold().split(":"))
        candidates = []
        # Compositor-specific controls only make sense in that compositor's session.
        if not desktop & {"hyprland", "sway"}:
            if desktop & {"kde", "plasma"}:
                candidates.extend((("systemsettings", kde_panel), ("systemsettings5", kde_panel)))
            elif desktop & {"gnome", "ubuntu"}:
                candidates.append(("gnome-control-center", gnome_panel))
        candidates.append((tool,))
        advice = (
            f"Open {title} from your desktop menu, or install package {package} "
            f"to provide {tool}, then retry."
        )
        if topic == "network":
            advice += " nm-connection-editor edits NetworkManager connections; Wi-Fi scanning may require your network applet."
        self._launch_settings_panel(f"{title} settings", candidates, advice)

    def _launch_settings_panel(self, title: str, candidates: Sequence[tuple[str, ...]], advice: str) -> None:
        errors = []
        for command in candidates:
            executable = shutil.which(command[0])
            if executable is None:
                continue
            try:
                process = subprocess.Popen([executable, *command[1:]], start_new_session=True)
            except OSError as error:
                errors.append(f"{command[0]}: {error}")
                continue
            self.settings_status.set_text(f"Opening {title.lower()}…")
            def check_launch() -> bool:
                code = process.poll()
                if code is None:
                    return True
                if code:
                    self.settings_status.set_text(
                        f"{title} exited with code {code}. {advice} "
                        "Run the panel from a terminal in your desktop session for diagnostics."
                    )
                else:
                    self.settings_status.set_text(f"{title} command completed.")
                return False
            GLib.timeout_add(250, check_launch)
            return
        detail = "; ".join(errors) if errors else "No compatible panel is installed."
        self.settings_status.set_text(f"Could not open {title.lower()}: {detail} {advice}")

    def _update_layout_preview(self, *_args: object) -> None:
        if not hasattr(self, "layout_preview"):
            return
        index = self.style_drop.get_selected()
        if not 0 <= index < len(STYLE_CHOICES):
            self.layout_preview.set_text("Choose a desktop layout to see its preview.")
            return
        style = STYLE_CHOICES[index]
        previews = {
            "windows": "Windows layout preview\nBottom taskbar · Start menu · familiar window controls",
            "macos": "macOS layout preview\nBottom-centered dock · top panel · left-side window controls",
            "linux": "Linux layout preview\nNative GNOME layout · standard panel and workspace controls",
        }
        self.layout_preview.set_text(previews[style])

    def _apply_settings(self, _button: Gtk.Button) -> None:
        if self._applying_settings:
            return
        try:
            mode, style = selected_settings(self.mode_drop.get_selected(), self.style_drop.get_selected())
        except ValueError:
            self.settings_status.set_text("Choose an experience mode and desktop layout before applying.")
            return
        contrast = self.contrast_toggle.get_active()
        self._applying_settings = True
        for control in (self.apply_button, self.restore_button, self.mode_drop, self.style_drop, self.contrast_toggle):
            control.set_sensitive(False)
        self.settings_status.set_text("Applying desktop settings…")
        try:
            threading.Thread(
                target=self._apply_settings_worker,
                args=(self.profile, mode, style, contrast),
                daemon=True,
            ).start()
        except RuntimeError as error:
            self._finish_settings(self.profile, f"Could not start desktop settings: {error}. Try again.")

    def _apply_settings_worker(self, profile: Profile, mode: str, style: str, contrast: bool) -> None:
        updated_profile = profile
        try:
            adapter = DesktopAdapter()
            result = adapter.apply(mode, style, contrast)
            candidate = profile_after_settings_apply(profile, mode, style, result.success, high_contrast=contrast)
            if candidate is not profile:
                try:
                    save_profile(candidate)
                except (OSError, RuntimeError, ValueError) as error:
                    rollback = adapter.restore()
                    message = f"Could not save preferences: {error}. {rollback.message}"
                    GLib.idle_add(self._finish_settings, profile, message)
                    return
                updated_profile = candidate
                adapter.commit()
            message = result.message
        except (OSError, RuntimeError, ValueError) as error:
            message = f"Could not apply desktop settings: {error}"
        GLib.idle_add(self._finish_settings, updated_profile, message)

    def _finish_settings(self, profile: Profile, message: str) -> bool:
        self.profile = profile
        self.settings_status.set_text(message)
        self._applying_settings = False
        for control in (self.apply_button, self.restore_button, self.mode_drop, self.style_drop, self.contrast_toggle):
            control.set_sensitive(True)
        return False

    def _restore_settings(self, _button: Gtk.Button) -> None:
        if self._applying_settings:
            return
        self._applying_settings = True
        for control in (self.apply_button, self.restore_button, self.mode_drop, self.style_drop, self.contrast_toggle):
            control.set_sensitive(False)
        self.settings_status.set_text("Recovering desktop settings…")

        def recover() -> None:
            try:
                result = DesktopAdapter().restore()
                message = result.message
                if result.success:
                    message += " Your saved SimpleMode choices were not changed; apply them again if needed."
            except (OSError, RuntimeError, ValueError) as error:
                message = f"Could not recover desktop settings: {error}"
            GLib.idle_add(self._finish_settings, self.profile, message)

        try:
            threading.Thread(target=recover, daemon=True).start()
        except RuntimeError as error:
            self._finish_settings(self.profile, f"Could not start recovery: {error}. Try again.")

    def _help_page(self) -> Gtk.Widget:
        page = self._page("Help", "Ask how to do something, or describe what you need help with.")
        self.help_question = Gtk.Entry(placeholder_text="How do I make text bigger?", max_length=240)
        self.help_question.update_property([Gtk.AccessibleProperty.LABEL], ["Ask SimpleMode"])
        self.help_question.connect("activate", self._ask_for_help)
        page.append(self.help_question)
        self.help_submit = Gtk.Button(label="Ask SimpleMode")
        self.help_submit.add_css_class("suggested-action")
        self.help_submit.connect("clicked", self._ask_for_help)
        page.append(self.help_submit)
        self.help_result = Gtk.Label(xalign=0, wrap=True, selectable=True, visible=False)
        page.append(self.help_result)
        self.help_open = Gtk.Button(label="Open walkthrough")
        self.help_open.set_visible(False)
        self.help_open.connect("clicked", self._reopen_help_walkthrough)
        page.append(self.help_open)
        guide = Gtk.Button(label="Show me how to make text bigger")
        guide.connect("clicked", self._show_large_text_guide)
        page.append(guide)
        button = Gtk.Button(label="Open SimpleMode Assistant")
        button.connect("clicked", lambda _button: self._launch_assistant())
        page.append(button)
        dictation = Gtk.Button(label="Dictation / Speech Note")
        dictation.connect("clicked", lambda _button: self._launch_dictation())
        page.append(dictation)
        return page

    def _ask_for_help(self, _widget: Gtk.Widget) -> None:
        if self._help_search_running:
            return
        question = self.help_question.get_text().strip()
        if not question:
            self.help_result.set_text("Type a question to get help.")
            self.help_result.set_visible(True)
            self.help_question.grab_focus()
            return
        self._help_guide = None
        self.help_open.set_visible(False)
        if is_large_text_request(question) and self._show_large_text_guide(None):
            self.help_result.set_visible(False)
            return
        self._help_search_running = True
        self.help_submit.set_sensitive(False)
        self.help_question.set_editable(False)
        self.help_result.set_text("Looking through the offline guides…")
        self.help_result.set_visible(True)
        try:
            threading.Thread(target=self._help_search_worker, args=(question,), daemon=True).start()
        except RuntimeError:
            self._finish_help_search("Could not start the help search. Try again.")

    def _help_search_worker(self, question: str) -> None:
        try:
            guide = find_help(question)
        except (OSError, RuntimeError, ValueError):
            GLib.idle_add(self._finish_help_search, "Offline help is unavailable right now. Try again or open SimpleMode Assistant.")
            return
        if guide is None:
            GLib.idle_add(self._finish_help_search, "No matching offline guide. Try naming the app, setting, or device.")
        else:
            GLib.idle_add(self._finish_help_search, "", guide)

    def _finish_help_search(self, message: str, guide: HelpGuide | None = None) -> bool:
        self.help_result.set_text(message)
        self.help_result.set_visible(bool(message))
        self._help_guide = guide
        self.help_open.set_visible(guide is not None)
        self.help_question.set_editable(True)
        self.help_submit.set_sensitive(True)
        self._help_search_running = False
        if guide is not None and self.get_visible() and self.stack.get_visible_child_name() == "help":
            self._open_document_walkthrough(guide)
        return False

    def _reopen_help_walkthrough(self, _button: Gtk.Button) -> None:
        if self._document_walkthrough is not None and self._document_walkthrough.guide is self._help_guide:
            self._document_walkthrough.present()
        elif self._help_guide is not None:
            self._open_document_walkthrough(self._help_guide)

    def _open_document_walkthrough(self, guide: HelpGuide) -> None:
        from .document_walkthrough import DocumentWalkthrough

        if self._document_walkthrough is not None:
            self._document_walkthrough.close()
        if self._large_text_guide is not None:
            self._large_text_guide.close()
        self._document_walkthrough = DocumentWalkthrough(self, guide)
        SimpleModeHubApplication._close_action(self._document_walkthrough)
        self._document_walkthrough.connect("close-request", self._document_walkthrough_closed)
        self._document_walkthrough.present()

    def _document_walkthrough_closed(self, _guide: Gtk.ApplicationWindow) -> bool:
        self._document_walkthrough = None
        return False

    def _show_large_text_guide(self, _button: Gtk.Button | None) -> bool:
        if self._large_text_guide is None:
            from .large_text_guide import LargeTextGuide, large_text_settings

            settings = large_text_settings()
            if settings is None:
                self.hub_status.set_text("This guide needs GNOME. Open your desktop’s accessibility settings to change text size.")
                return False
            self._large_text_guide = LargeTextGuide(self, settings)
            SimpleModeHubApplication._close_action(self._large_text_guide)
            self._large_text_guide.connect("close-request", self._large_text_guide_closed)
            self.hub_status.set_text("")
        if self._document_walkthrough is not None:
            self._document_walkthrough.close()
        self._large_text_guide.present()
        return True

    def _large_text_guide_closed(self, guide: Gtk.ApplicationWindow) -> bool:
        self._large_text_guide = None
        guide.stop_watching()
        return False

    def _launch_simplemode_voice(self) -> None:
        executable = shutil.which("simplemode-voice")
        if executable is None:
            local = Path.home() / ".local/bin/simplemode-voice"
            executable = str(local) if local.is_file() and os.access(local, os.X_OK) else None
        if executable is None:
            self.hub_status.set_text("SimpleMode Voice is not installed. Run tools/setup_simplemode_voice.sh.")
            return
        try:
            subprocess.Popen([executable], stdin=subprocess.DEVNULL, start_new_session=True)
        except OSError as error:
            self.hub_status.set_text(f"Could not start SimpleMode Voice: {error}")
            return
        self.hub_status.set_text("SimpleMode Voice opened. Use Alt+Space to dictate.")

    def _launch_dictation(self) -> None:
        if self._launching_dictation:
            return
        self._launching_dictation = True
        self.hub_status.set_text("Opening Speech Note…")
        try:
            threading.Thread(target=self._dictation_worker, daemon=True).start()
        except RuntimeError as error:
            self._finish_dictation(f"Could not open Speech Note: {error}")

    def _dictation_worker(self) -> None:
        try:
            # Import lazily so an incomplete installation cannot prevent Hub startup.
            # Backend detection can block while querying Flatpak; keep it off GTK.
            from tools.dictation import launch
            launch()
            message = "Speech Note opened. Choose its microphone and model, then copy recognized text from the app."
        except (ImportError, OSError, RuntimeError) as error:
            # DictationError is a RuntimeError and includes actionable backend details.
            message = f"Could not open Speech Note: {error}"
        GLib.idle_add(self._finish_dictation, message)

    def _finish_dictation(self, message: str) -> bool:
        self._launching_dictation = False
        self.hub_status.set_text(message)
        return False

    def _launch_assistant(self) -> None:
        errors = []
        for terminal in ("x-terminal-emulator", "gnome-terminal", "xfce4-terminal"):
            executable = shutil.which(terminal)
            if executable is None:
                continue
            try:
                subprocess.Popen([executable, "-e", "simplemode-assistant"], start_new_session=True)
            except OSError as error:
                errors.append(str(error))
                continue
            self.hub_status.set_text("SimpleMode Assistant opened.")
            return
        detail = "; ".join(errors) if errors else "No supported terminal is installed."
        self.hub_status.set_text(f"Could not open SimpleMode Assistant: {detail}")

    def _launch_onboarding(self) -> None:
        try:
            subprocess.Popen(["simplemode-onboarding"], start_new_session=True)
        except OSError as error:
            self.hub_status.set_text(f"Could not open setup: {error}")
            return
        self.hub_status.set_text("SimpleMode setup opened.")


class SimpleModeHubApplication(Gtk.Application):
    def __init__(self, backend: str = "apt") -> None:
        application_id = "org.simplemode.Hub" if backend == "apt" else "org.simplemode.Hub.Pacman"
        super().__init__(application_id=application_id, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.backend = backend
        self.hub_window = None
        self.shortcuts_window = None

    def do_startup(self) -> None:
        Gtk.Application.do_startup(self)
        # Keep hidden windows warm so repeated shortcuts do not rebuild the UI.
        self.hold()
        self.set_accels_for_action("win.close", ["Escape"])
        for name, callback in (("toggle", self._toggle_hub), ("shortcuts", self._toggle_shortcuts)):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda _action, _parameter, callback=callback: callback())
            self.add_action(action)

    def _hub(self) -> SimpleModeHub:
        if self.hub_window is None:
            self.hub_window = SimpleModeHub(self, self.backend)
            self.hub_window.set_hide_on_close(True)
            self._close_action(self.hub_window)
        return self.hub_window

    @staticmethod
    def _close_action(window: Gtk.ApplicationWindow) -> None:
        action = Gio.SimpleAction.new("close", None)
        action.connect("activate", lambda *_: window.close())
        window.add_action(action)

    def _shortcuts(self) -> Gtk.ApplicationWindow:
        if self.shortcuts_window is None:
            window = Gtk.ApplicationWindow(application=self, title="Keyboard shortcuts")
            window.set_default_size(560, 440)
            window.set_size_request(360, 240)
            window.set_hide_on_close(True)
            page = SimpleModeHub._page("Keyboard shortcuts", "Super is the Windows or Command key. Press Escape to close this window.")
            for keys, description in SHORTCUT_HELP:
                label = Gtk.Label(label=f"{keys}\n{description}", xalign=0)
                label.set_wrap(True)
                label.set_selectable(True)
                page.append(label)
            for setter in (page.set_margin_top, page.set_margin_bottom, page.set_margin_start, page.set_margin_end):
                setter(16)
            window.set_child(scroll_page(page))
            self._close_action(window)
            self.shortcuts_window = window
        return self.shortcuts_window

    def do_activate(self) -> None:
        self._hub().present()

    def _toggle_hub(self) -> None:
        window = self._hub()
        if window.get_visible():
            window.close()
        else:
            window._show_page("apps")
            window.present()

    def _toggle_shortcuts(self) -> None:
        window = self._shortcuts()
        if window.get_visible():
            window.close()
        else:
            window.present()

    def do_command_line(self, command_line: Gio.ApplicationCommandLine) -> int:
        args = hub_parser().parse_args(command_line.get_arguments()[1:])
        if args.quit:
            self.quit()
        elif args.shortcuts:
            self._toggle_shortcuts()
        elif args.background:
            self._hub()
        elif args.toggle:
            self._toggle_hub()
        else:
            self.activate()
        return 0


def hub_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="SimpleMode Hub")
    parser.add_argument("--backend", choices=("apt", "pacman"), default="apt", help="Explicit package catalogue; APT is the Ubuntu default")
    commands = parser.add_mutually_exclusive_group()
    commands.add_argument("--toggle", action="store_true", help="Open or hide the app center")
    commands.add_argument("--shortcuts", action="store_true", help="Show or hide keyboard shortcuts")
    commands.add_argument("--background", action="store_true", help="Prepare the app center without showing it")
    commands.add_argument("--quit", action="store_true", help="Stop the background app center")
    return parser


def main() -> int:
    args = hub_parser().parse_args()
    if "DISPLAY" not in os.environ and "WAYLAND_DISPLAY" not in os.environ:
        print("No graphical session is available.", file=sys.stderr)
        return 2
    return SimpleModeHubApplication(args.backend).run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
