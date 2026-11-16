"""GTK layouts that reflow and scroll when a window becomes smaller."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk


def flow_grid(columns: int, spacing: int = 8) -> Gtk.FlowBox:
    grid = Gtk.FlowBox()
    grid.set_selection_mode(Gtk.SelectionMode.NONE)
    grid.set_min_children_per_line(1)
    grid.set_max_children_per_line(columns)
    grid.set_column_spacing(spacing)
    grid.set_row_spacing(spacing)
    grid.set_homogeneous(True)
    grid.set_valign(Gtk.Align.START)
    return grid


def scroll_page(page: Gtk.Widget, *, natural_height: bool = False) -> Gtk.ScrolledWindow:
    scroll = Gtk.ScrolledWindow()
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    scroll.set_propagate_natural_height(natural_height)
    scroll.set_vexpand(not natural_height)
    scroll.set_child(page)
    return scroll
