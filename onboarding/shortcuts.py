"""Shared GNOME shortcuts and responsive desktop defaults."""

import ast

CUSTOM_SCHEMA = "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding"
MEDIA_SCHEMA = "org.gnome.settings-daemon.plugins.media-keys"
SHORTCUTS = (
    ("shortcuts", "Keyboard shortcuts", "simplemode-center --shortcuts", "<Super>s"),
    ("center", "App center", "simplemode-center --toggle", "<Super>d"),
)
DESKTOP_DEFAULTS = (
    ("org.gnome.desktop.peripherals.keyboard", "delay", "250"),
    ("org.gnome.desktop.peripherals.keyboard", "repeat-interval", "20"),
    ("org.gnome.desktop.interface", "enable-animations", "false"),
    ("org.gnome.mutter", "edge-tiling", "true"),
    ("org.gnome.mutter.keybindings", "toggle-tiled-left", "['<Super>Left']"),
    ("org.gnome.mutter.keybindings", "toggle-tiled-right", "['<Super>Right']"),
)
SHORTCUT_HELP = (
    ("Super + S", "Show keyboard shortcuts"),
    ("Super + D", "Open or hide the app center"),
    ("Super + Left / Right", "Tile the window to the left or right half"),
    ("Super + Up / Down", "Maximize or restore the window"),
    ("Alt + F8, then arrow keys", "Resize the window; Enter finishes"),
    ("Alt + Tab", "Switch applications"),
    ("Alt + F4", "Close the window"),
    ("Super", "Show the desktop overview"),
)


def shortcut_path(name: str) -> str:
    return f"/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/simplemode-{name}/"


def string_array(value: str) -> list[str]:
    # Empty GVariant arrays printed by gsettings carry a type annotation.
    items = ast.literal_eval(value.removeprefix("@as "))
    if not isinstance(items, list) or not all(isinstance(item, str) for item in items):
        raise ValueError("Invalid desktop shortcut list")
    return items


def shortcut_settings() -> tuple[tuple[str, str], ...]:
    return (
        (MEDIA_SCHEMA, "custom-keybindings"),
        ("org.gnome.shell.keybindings", "toggle-overview"),
        ("org.gnome.desktop.wm.keybindings", "show-desktop"),
        *((f"{CUSTOM_SCHEMA}:{shortcut_path(name)}", key)
          for name, *_ in SHORTCUTS for key in ("name", "command", "binding")),
    )


def apply_shortcuts(get, set_value) -> None:
    paths = string_array(get(MEDIA_SCHEMA, "custom-keybindings"))
    for name, title, command, binding in SHORTCUTS:
        path = shortcut_path(name)
        for key, value in (("name", title), ("command", command), ("binding", binding)):
            set_value(f"{CUSTOM_SCHEMA}:{path}", key, repr(value))
        if path not in paths:
            paths.append(path)
    # GNOME versions can reserve these chords. Keep other overview/desktop keys.
    for schema, key, binding in (
        ("org.gnome.shell.keybindings", "toggle-overview", "<super>s"),
        ("org.gnome.desktop.wm.keybindings", "show-desktop", "<super>d"),
    ):
        bindings = string_array(get(schema, key))
        set_value(schema, key, repr([item for item in bindings if item.lower() != binding]))
    set_value(MEDIA_SCHEMA, "custom-keybindings", repr(paths))
