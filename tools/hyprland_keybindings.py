#!/usr/bin/env python3
"""Export active Hyprland bindings for Quickshell's searchable shortcut view."""

import json
import subprocess
import sys


def describe(binding: dict) -> str:
    if binding.get("description"):
        return binding["description"]
    action, argument = binding.get("dispatcher", ""), binding.get("arg", "")
    direction = {"l": "left", "r": "right", "u": "up", "d": "down"}.get(argument, argument)
    if action in {"movefocus", "movewindow", "swapwindow"}:
        label = {"movefocus": "Focus", "movewindow": "Move window", "swapwindow": "Swap window"}[action]
        return f"{label} {direction}"
    labels = {
        "killactive": "Close window", "togglefloating": "Toggle floating window",
        "fullscreen": "Maximize window" if argument == "1" else "Toggle full screen",
        "pseudo": "Toggle pseudo tiling", "togglesplit": "Change tiling split",
        "resizeactive": "Resize window", "workspace": "Switch workspace",
        "movetoworkspace": "Move window to workspace",
        "movetoworkspacesilent": "Move window to workspace without following",
        "togglespecialworkspace": "Show or hide saved windows",
        "exit": "Log out", "movewindow": "Move window", "resizewindow": "Resize window",
    }
    if action in labels:
        return labels[action] + (f" {argument}" if action in {"workspace", "movetoworkspace", "resizeactive"} else "")
    if action == "exec":
        for match, label in (
            ("shortcutsToggle", "Show keyboard shortcuts"),
            ("search appsToggle", "Open or close app center"),
            ("search workspacesToggle", "Open or close workspace overview"),
            ("search toggle", "Open or close app center"),
            ("settings toggle", "Open or close settings"),
            ("voxtype", "Toggle voice typing"),
            ("ptyxis", "Open terminal"), ("nautilus", "Open files"),
            ("google-chrome", "Open browser"), ("fuzzel", "Open application menu"),
            ("grim", "Take screenshot"), ("wallpaperSelector", "Choose wallpaper"),
            ("hypr-window-switcher", "Switch windows"),
        ):
            if match in argument:
                return label
        return f"Run {argument}"
    return f"{action} {argument}".strip()


def shortcut_tree(bindings: list[dict]) -> dict:
    rows = []
    for binding in bindings:
        mask = binding.get("modmask", 0)
        mods = [name for bit, name in ((64, "Super"), (4, "Ctrl"), (8, "Alt"), (1, "Shift")) if mask & bit]
        key = binding.get("key") or f"code:{binding.get('keycode', 0)}"
        rows.append({"mods": mods, "key": key, "dispatcher": binding.get("dispatcher", ""),
                     "params": binding.get("arg", ""), "comment": describe(binding)})
    return {"name": "Active keyboard shortcuts", "children": [], "keybinds": rows}


def main() -> int:
    try:
        result = subprocess.run(["hyprctl", "-j", "binds"], capture_output=True, text=True, check=True, timeout=3)
        bindings = json.loads(result.stdout)
        if not isinstance(bindings, list):
            raise ValueError("Expected a list of active bindings")
        print(json.dumps(shortcut_tree(bindings)))
        return 0
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(json.dumps({"name": "Shortcuts unavailable", "children": [], "keybinds": []}))
        print(f"Could not read Hyprland shortcuts: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
