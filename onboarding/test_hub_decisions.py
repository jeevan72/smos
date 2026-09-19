from pathlib import Path

import pytest

from .hub_decisions import (
    installation_plan,
    profile_after_settings_apply,
    selected_settings,
    toggle_selection,
)
from .profile import Profile
from .software import load_catalog


def _catalogue() -> tuple:
    return load_catalog(Path(__file__).with_name("catalog.toml"))


def test_package_selection_ignores_builtin_apps_and_can_be_cleared() -> None:
    apps = _catalogue()
    selected = toggle_selection(apps, {"thunderbird"}, "firefox", True)
    assert selected == frozenset({"thunderbird"})
    assert toggle_selection(apps, selected, "thunderbird", False) == frozenset()


def test_package_selection_rejects_unknown_catalogue_ids() -> None:
    with pytest.raises(ValueError, match="Unknown catalogue application"):
        toggle_selection(_catalogue(), (), "unreviewed-package", True)


def test_installation_plan_uses_only_selected_optional_apps_for_active_backend() -> None:
    transaction = installation_plan(_catalogue(), {"thunderbird", "firefox"}, "apt")
    assert transaction is not None
    assert transaction.packages == ("thunderbird",)


def test_settings_selection_and_profile_update_preserve_existing_choices() -> None:
    profile = Profile("beginner", "linux", ("thunderbird",))
    mode, style = selected_settings(0, 1)
    assert (mode, style) == ("elder", "macos")
    assert profile_after_settings_apply(profile, mode, style, True) == Profile(
        "elder", "macos", ("thunderbird",)
    )


def test_failed_settings_apply_keeps_existing_profile() -> None:
    profile = Profile("beginner", "linux", ("thunderbird",))
    assert profile_after_settings_apply(profile, "elder", "windows", False) is profile


def test_successful_settings_apply_updates_high_contrast() -> None:
    profile = Profile("beginner", "linux")
    updated = profile_after_settings_apply(profile, "elder", "macos", True, high_contrast=True)
    assert updated.high_contrast is True


def test_failed_settings_apply_keeps_high_contrast() -> None:
    profile = Profile("beginner", "linux", high_contrast=True)
    assert profile_after_settings_apply(profile, "elder", "macos", False, high_contrast=False) is profile


def test_invalid_settings_dropdown_position_is_rejected() -> None:
    with pytest.raises(ValueError, match="Unsupported Hub settings selection"):
        selected_settings(3, 0)
    with pytest.raises(ValueError, match="Unsupported Hub settings selection"):
        selected_settings(-1, 0)
