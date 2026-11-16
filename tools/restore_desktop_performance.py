#!/usr/bin/env python3
"""Check or restore the backed-up live SimpleMode desktop changes.

Refuses to overwrite files or icon preferences edited since the performance fix.
The accessibility-service and generated-cache repairs remain in place.
"""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess


def validate(backup):
    manifest = json.loads((backup / "manifest.json").read_text())
    home = Path.home().resolve()
    for entry in manifest["files"]:
        target = Path(entry["path"])
        if target.is_symlink() or not target.resolve().is_relative_to(home):
            raise ValueError(f"Unexpected restore target: {target}")
        if not target.is_file() or hashlib.sha256(target.read_bytes()).hexdigest() != entry["sha256"]:
            raise ValueError(f"Changed since the fix; preserve and review manually: {target}")
        if entry["backup"]:
            original = Path(entry["backup"])
            if not original.resolve().is_relative_to(backup.resolve()) or not original.is_file():
                raise ValueError(f"Invalid backup: {original}")
    theme = subprocess.check_output(
        ["gsettings", "get", "org.gnome.desktop.interface", "icon-theme"], text=True, timeout=5).strip()
    if theme != manifest["icon_theme_after"]:
        raise ValueError("Icon theme changed since the fix; preserve and review manually")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backup", required=True, type=Path)
    parser.add_argument("--apply", action="store_true", help="Restore; otherwise only check the backups")
    args = parser.parse_args()
    manifest = validate(args.backup)
    if not args.apply:
        print(f"Validated {len(manifest['files'])} files and the saved icon preference; no changes made")
        return
    for entry in manifest["files"]:
        if entry["backup"]:
            shutil.copy2(entry["backup"], entry["path"])
        else:
            Path(entry["path"]).unlink()
    subprocess.run(["gsettings", "set", "org.gnome.desktop.interface", "icon-theme",
                    manifest["icon_theme_before"]], check=True, timeout=5)
    subprocess.run(["gtk4-update-icon-cache", "-t", str(Path.home() / ".local/share/icons/hicolor")], check=True, timeout=10)
    subprocess.run(["update-desktop-database", str(Path.home() / ".local/share/applications")], check=True, timeout=10)
    subprocess.run(["hyprctl", "reload"], check=True, timeout=5)
    print("Restored the saved desktop and terminal preferences")


if __name__ == "__main__":
    main()
