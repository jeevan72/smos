"""Present reviewed offline help one step at a time."""

from __future__ import annotations

import os
import shutil
import subprocess
from threading import Thread

from gi.repository import GLib, Gtk

from .help_search import HelpGuide, wifi_connected
from .layout import scroll_page


class DocumentWalkthrough(Gtk.ApplicationWindow):
    def __init__(self, parent: Gtk.ApplicationWindow, guide: HelpGuide) -> None:
        super().__init__(
            application=parent.get_application(), transient_for=parent,
            destroy_with_parent=True, title=f"Show Me · {guide.title}",
        )
        self.guide = guide
        self.position = 0
        self.progress: dict[tuple[int, int], str] = {}
        self.wifi_timer = 0
        self.wifi_check_running = False
        self.closed = False
        self.set_default_size(560, 440)
        self.connect("close-request", self._close_walkthrough)

        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        for edge in (page.set_margin_top, page.set_margin_bottom, page.set_margin_start, page.set_margin_end):
            edge(16)
        heading = Gtk.Label(label=guide.title, xalign=0, wrap=True)
        heading.add_css_class("title-2")
        page.append(heading)
        self.section = Gtk.DropDown.new_from_strings([section.title for section in guide.sections])
        self.section.update_property([Gtk.AccessibleProperty.LABEL], ["Guide section"])
        self.section.set_selected(guide.start)
        self.section.set_visible(len(guide.sections) > 1)
        page.append(self.section)
        self.counter = Gtk.Label(xalign=0, wrap=True)
        page.append(self.counter)
        self.instruction = Gtk.Label(xalign=0, wrap=True, selectable=True)
        page.append(self.instruction)
        self.status = Gtk.Label(xalign=0, wrap=True)
        page.append(self.status)

        launch = self._native_launcher()
        if launch:
            label, command = launch
            native = Gtk.Button(label=label)
            native.connect("clicked", lambda _: self._open_native(command))
            page.append(native)

        self.next = Gtk.Button()
        self.next.add_css_class("suggested-action")
        self.next.connect("clicked", lambda _: self._advance("confirmed"))
        page.append(self.next)
        self.skip = Gtk.Button(label="Skip step")
        self.skip.connect("clicked", lambda _: self._advance("skipped"))
        page.append(self.skip)
        self.back = Gtk.Button(label="Back")
        self.back.connect("clicked", self._back)
        page.append(self.back)
        done = Gtk.Button(label="Close walkthrough")
        done.connect("clicked", lambda _: self.close())
        page.append(done)
        page.append(Gtk.Label(label=f"Source: {guide.source}", xalign=0, wrap=True))
        self.set_child(scroll_page(page))
        self.section.connect("notify::selected", self._change_section)
        self._show_step()

    def _native_launcher(self) -> tuple[str, tuple[str, ...]] | None:
        desktop = set(os.environ.get("XDG_CURRENT_DESKTOP", "").casefold().split(":"))
        if not desktop & {"gnome", "ubuntu"}:
            return None
        panels = {
            "wifi.md": ("Open Wi-Fi settings", "wifi"),
            "printer.md": ("Open printer settings", "printers"),
            "display.md": ("Open display settings", "display"),
        }
        if self.guide.source in panels and (control_center := shutil.which("gnome-control-center")):
            label, panel = panels[self.guide.source]
            return label, (control_center, panel)
        if self.guide.source == "software.md" and (software := shutil.which("gnome-software")):
            return "Open Software", (software,)
        return None

    def _open_native(self, command: tuple[str, ...]) -> None:
        try:
            subprocess.Popen(command, start_new_session=True)
        except OSError:
            self.status.set_text("Could not open the tool. You can still follow this step manually.")

    def _change_section(self, *_args) -> None:
        self.position = 0
        self._show_step()

    def _back(self, _button: Gtk.Button) -> None:
        self.position = max(0, self.position - 1)
        self._show_step()

    def _advance(self, outcome: str) -> None:
        section = self.section.get_selected()
        if self.position < len(self.guide.sections[section].steps):
            step = (section, self.position)
            if self.progress.get(step) in (None, "skipped"):
                self.progress[step] = outcome
            self.position += 1
            self._show_step()

    def _show_step(self) -> None:
        self._stop_wifi_timer()
        selected = self.section.get_selected()
        section = self.guide.sections[selected]
        total = len(section.steps)
        finished = self.position == total
        self.back.set_sensitive(self.position > 0)
        self.next.set_visible(not finished)
        self.skip.set_visible(not finished)
        self.status.set_text("")
        if finished:
            self.counter.set_text("End of section")
            outcomes = [self.progress.get((selected, index)) for index in range(total)]
            self.instruction.set_text(
                f"{outcomes.count('confirmed')} confirmed · {outcomes.count('verified')} verified · "
                f"{outcomes.count('skipped')} skipped"
            )
            if "verified" in outcomes:
                self.status.set_text("Connected to a Wi-Fi network.")
            return

        self.counter.set_text(f"Step {self.position + 1} of {total}")
        self.instruction.set_text(section.steps[self.position])
        outcome = self.progress.get((selected, self.position))
        self.next.set_label("I did this" if section.numbered else "Next")
        if outcome:
            self.status.set_text({"confirmed": "You confirmed this step.", "verified": "Wi-Fi connection detected.",
                                  "skipped": "You skipped this step."}[outcome])
        if self._waiting_for_wifi():
            self.status.set_text("Waiting for a Wi-Fi connection. You can also confirm this step yourself.")
            self.wifi_timer = GLib.timeout_add_seconds(2, self._start_wifi_check)
            self._start_wifi_check()

    def _waiting_for_wifi(self) -> bool:
        selected = self.section.get_selected()
        return (self.guide.check_wifi and selected == self.guide.start
                and self.position == len(self.guide.sections[selected].steps) - 1
                and (selected, self.position) not in self.progress)

    def _start_wifi_check(self) -> bool:
        if not self.wifi_check_running:
            self.wifi_check_running = True
            try:
                Thread(target=self._wifi_check_worker, daemon=True).start()
            except RuntimeError:
                self._finish_wifi_check(None)
        return GLib.SOURCE_CONTINUE

    def _wifi_check_worker(self) -> None:
        GLib.idle_add(self._finish_wifi_check, wifi_connected())

    def _finish_wifi_check(self, connected: bool | None) -> bool:
        self.wifi_check_running = False
        if not self.closed and self._waiting_for_wifi():
            if connected:
                self._advance("verified")
            elif connected is None:
                self._stop_wifi_timer()
                self.status.set_text("Automatic Wi-Fi detection is unavailable. You can confirm or skip this step.")
        return GLib.SOURCE_REMOVE

    def _stop_wifi_timer(self) -> None:
        if self.wifi_timer:
            GLib.source_remove(self.wifi_timer)
            self.wifi_timer = 0

    def _close_walkthrough(self, _window: Gtk.ApplicationWindow) -> bool:
        self.closed = True
        self._stop_wifi_timer()
        return False
