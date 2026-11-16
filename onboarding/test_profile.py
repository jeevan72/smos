from pathlib import Path
import json

import pytest

from .profile import Profile, has_valid_profile, load_profile, save_profile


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

    from .profile import read_legacy_profile, read_user_type

    assert read_legacy_profile(tmp_path) == {"USER_TYPE": "elder", "DESKTOP_STYLE": "linux"}
    assert read_user_type(tmp_path) == "elder"
    assert not (tmp_path / "should-not-run").exists()


def test_legacy_profile_rejects_invalid_values(tmp_path: Path) -> None:
    (tmp_path / ".simplemode-profile").write_text(
        "USER_TYPE=__import__('os').system('bad')\nDESKTOP_STYLE=linux\n",
        encoding="utf-8",
    )

    from .profile import read_legacy_profile

    assert read_legacy_profile(tmp_path) == {"DESKTOP_STYLE": "linux"}
    assert not has_valid_profile(tmp_path)


def test_legacy_profile_is_valid_when_complete(tmp_path: Path) -> None:
    (tmp_path / ".simplemode-profile").write_text(
        "USER_TYPE=beginner\nDESKTOP_STYLE=linux\n",
        encoding="utf-8",
    )

    assert has_valid_profile(tmp_path)


@pytest.mark.parametrize("field,value", [
    ("high_contrast", "false"), ("high_contrast", 1),
    ("schema_version", True), ("schema_version", "1"),
    ("selected_software", "vlc"), ("selected_software", [None]),
    ("selected_software", [123]),
])
def test_profile_rejects_mistyped_json_fields(tmp_path, field, value):
    path = tmp_path / ".config/simplemode/profile.json"
    path.parent.mkdir(parents=True)
    data = {"user_type": "beginner", "desktop_style": "linux", field: value}
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        load_profile(tmp_path)
    assert not has_valid_profile(tmp_path)


@pytest.mark.parametrize("data", [[], None, "beginner"])
def test_profile_rejects_non_object_json(tmp_path, data):
    path = tmp_path / ".config/simplemode/profile.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="JSON object"):
        load_profile(tmp_path)
    assert not has_valid_profile(tmp_path)
