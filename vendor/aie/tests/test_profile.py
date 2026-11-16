from pathlib import Path

import pytest

from aie.profile import Profile, has_valid_profile, load_profile, save_profile


def test_profile_round_trip(tmp_path: Path) -> None:
    profile = Profile("elder", "macos", ("vlc", "obs-studio"))
    save_profile(profile, tmp_path)
    assert load_profile(tmp_path).user_type == "elder"
    assert load_profile(tmp_path).selected_software == ("vlc", "obs-studio")
    assert "USER_TYPE=elder" in (tmp_path / ".simplemode-profile").read_text()
    assert has_valid_profile(tmp_path)


def test_profile_round_trip_preserves_high_contrast(tmp_path: Path) -> None:
    profile = Profile("elder", "linux", high_contrast=True)
    save_profile(profile, tmp_path)
    loaded = load_profile(tmp_path)
    assert loaded is not None
    assert loaded.high_contrast is True
    assert loaded.user_type == profile.user_type


def test_profile_rejects_invalid_values() -> None:
    with pytest.raises(ValueError):
        Profile("root", "linux")


def test_profile_rejects_invalid_app_id() -> None:
    with pytest.raises(ValueError):
        Profile("beginner", "linux", ("apt install vlc",))


def test_legacy_profile_is_parsed_as_data(tmp_path: Path) -> None:
    legacy = tmp_path / ".simplemode-profile"
    legacy.write_text(
        'USER_TYPE=elder\nDESKTOP_STYLE=linux\n$(touch "should-not-run")\n',
        encoding="utf-8",
    )

    from aie.profile import read_legacy_profile, read_user_type

    assert read_legacy_profile(tmp_path) == {"USER_TYPE": "elder", "DESKTOP_STYLE": "linux"}
    assert read_user_type(tmp_path) == "elder"
    assert not (tmp_path / "should-not-run").exists()


def test_legacy_profile_rejects_invalid_values(tmp_path: Path) -> None:
    (tmp_path / ".simplemode-profile").write_text(
        "USER_TYPE=__import__('os').system('bad')\nDESKTOP_STYLE=linux\n",
        encoding="utf-8",
    )

    from aie.profile import read_legacy_profile

    assert read_legacy_profile(tmp_path) == {"DESKTOP_STYLE": "linux"}
    assert not has_valid_profile(tmp_path)

def test_legacy_profile_is_valid_when_complete(tmp_path: Path) -> None:
    (tmp_path / ".simplemode-profile").write_text(
        "USER_TYPE=beginner\nDESKTOP_STYLE=linux\n",
        encoding="utf-8",
    )
    assert has_valid_profile(tmp_path)

def test_run_wizard_creates_profile(tmp_path: Path) -> None:
    from aie.profile import run_wizard

    inputs = iter(["2", "3"])  # elder, windows
    outputs: list[str] = []

    profile = run_wizard(
        home=tmp_path,
        input_fn=lambda prompt: next(inputs),
        output_fn=outputs.append,
    )
    assert profile.user_type == "elder"
    assert profile.desktop_style == "windows"
    assert has_valid_profile(tmp_path)
    assert any("Welcome to AIE" in o for o in outputs)

