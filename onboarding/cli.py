#!/usr/bin/env python3
"""Command-line onboarding adapter used by the terminal wizard."""

from __future__ import annotations

import argparse
import sys

from .desktop import DesktopAdapter
from .profile import Profile, save_profile


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--user-type", required=True, choices=("elder", "beginner", "advanced"))
    parser.add_argument("--desktop-style", required=True, choices=("windows", "macos", "linux"))
    parser.add_argument("--skip-desktop", action="store_true")
    args = parser.parse_args(argv)

    desktop = DesktopAdapter()
    if not args.skip_desktop:
        result = desktop.apply(args.user_type, args.desktop_style)
        if not result.success:
            print(result.message, file=sys.stderr)
            return 1

    try:
        save_profile(Profile(args.user_type, args.desktop_style))
        if not args.skip_desktop:
            desktop.commit()
    except (OSError, RuntimeError, ValueError) as error:
        if not args.skip_desktop:
            rollback = desktop.restore()
            if not rollback.success:
                print(f"Setup could not be completed: {error}; desktop rollback failed: {rollback.message}", file=sys.stderr)
                return 1
        print(f"Setup could not be completed: {error}", file=sys.stderr)
        return 1

    if args.skip_desktop:
        print("Preferences saved. Desktop changes were skipped because no graphical session is available.")
    else:
        print(f"Applied {args.desktop_style} layout and {args.user_type} mode. Profile saved.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
