"""GUI-free decisions used by the SimpleMode Hub."""

from __future__ import annotations

from dataclasses import replace
from typing import Iterable

from .profile import Profile
from .software import App, Transaction, plan_install


MODE_CHOICES = ("elder", "beginner", "advanced")
STYLE_CHOICES = ("windows", "macos", "linux")


def toggle_selection(
    apps: Iterable[App], selected_ids: Iterable[str], app_id: str, selected: bool
) -> frozenset[str]:
    """Return the validated package selection after an application toggle."""
    catalog = {app.id: app for app in apps}
    app = catalog.get(app_id)
    if app is None:
        raise ValueError(f"Unknown catalogue application: {app_id}")
    if app.state == "builtin" or app.installed:
        return frozenset(selected_ids) - {app_id}

    updated = set(selected_ids)
    if selected:
        if not app.multi_select:
            updated = {app_id}
        else:
            updated.add(app_id)
    else:
        updated.discard(app_id)
    return frozenset(updated)


def installation_plan(
    apps: Iterable[App], selected_ids: Iterable[str], backend: str
) -> Transaction | None:
    """Plan only the selected, installable applications for the active backend."""
    return plan_install(apps, selected_ids, backend)


def selected_settings(mode_index: int, style_index: int) -> tuple[str, str]:
    """Map Hub dropdown positions to validated profile choices."""
    if mode_index < 0 or style_index < 0:
        raise ValueError("Unsupported Hub settings selection")
    try:
        return MODE_CHOICES[mode_index], STYLE_CHOICES[style_index]
    except IndexError as error:
        raise ValueError("Unsupported Hub settings selection") from error


def profile_after_settings_apply(
    current: Profile, mode: str, style: str, succeeded: bool, high_contrast: bool | None = None
) -> Profile:
    """Keep the current profile when desktop application fails; otherwise update it."""
    if not succeeded:
        return current
    values = {"user_type": mode, "desktop_style": style}
    if high_contrast is not None:
        values["high_contrast"] = high_contrast
    return replace(current, **values)
