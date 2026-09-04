from types import SimpleNamespace

import pytest

from aie import interceptor


def test_find_match_is_deterministic() -> None:
    assert interceptor.find_match("wif") == "wifi"
    assert interceptor.find_match("rebot") == "reboot"


def test_toolbox_aliases_open_linutil() -> None:
    assert interceptor.find_match("toolbox") == "toolbox"
    assert interceptor.find_match("linutil") == "linutil"


def test_confirm_command_defaults_to_declined() -> None:
    assert not interceptor.confirm_command(["sudo", "reboot"], input_fn=lambda _prompt: "")
    assert interceptor.confirm_command(["sudo", "reboot"], input_fn=lambda _prompt: "yes")


def test_install_rejects_multiple_packages(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(SystemExit) as error:
        interceptor.run_interactive_install("install", ["vlc", "gimp"])
    assert error.value.code == 127


def test_flatpak_probe_uses_executable_lookup(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def fake_run(argv: list[str], **_kwargs: object) -> SimpleNamespace:
        calls.append(argv)
        if argv[:2] == ["apt-cache", "search"]:
            return SimpleNamespace(returncode=1, stdout="", stderr="")
        if argv[:2] == ["flatpak", "search"]:
            return SimpleNamespace(returncode=0, stdout="VLC\torg.videolan.VLC\n", stderr="")
        raise AssertionError(argv)

    monkeypatch.setattr(interceptor.shutil, "which", lambda name: name in {"apt-cache", "flatpak"})
    monkeypatch.setattr(interceptor.subprocess, "run", fake_run)
    monkeypatch.setattr("builtins.input", lambda _prompt: "c")

    with pytest.raises(SystemExit) as error:
        interceptor.run_interactive_install("install", ["vlc"])

    assert error.value.code == 130
    assert ["flatpak", "search", "--columns=name,application", "vlc"] in calls


def test_uninstall_uses_remove_transaction(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def fake_run(argv: list[str], **_kwargs: object) -> SimpleNamespace:
        calls.append(argv)
        if argv[:2] == ["apt-cache", "search"]:
            return SimpleNamespace(returncode=0, stdout="vlc - media player\n", stderr="")
        if argv == ["sudo", "apt", "remove", "-y", "vlc"]:
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        raise AssertionError(argv)

    monkeypatch.setattr(interceptor.shutil, "which", lambda name: name == "apt-cache")
    monkeypatch.setattr(interceptor.subprocess, "run", fake_run)
    answers = iter(("1", "yes"))
    monkeypatch.setattr("builtins.input", lambda _prompt: next(answers))

    with pytest.raises(SystemExit) as error:
        interceptor.run_interactive_install("uninstall", ["vlc"])

    assert error.value.code == 0
    assert ["sudo", "apt", "remove", "-y", "vlc"] in calls


def test_flatpak_invalid_application_id_is_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run(argv: list[str], **_kwargs: object) -> SimpleNamespace:
        if argv[:2] == ["apt-cache", "search"]:
            return SimpleNamespace(returncode=1, stdout="", stderr="")
        if argv[:2] == ["flatpak", "search"]:
            return SimpleNamespace(returncode=0, stdout="Bad\t--exec=bad\n", stderr="")
        raise AssertionError(argv)

    monkeypatch.setattr(interceptor.shutil, "which", lambda name: name in {"apt-cache", "flatpak"})
    monkeypatch.setattr(interceptor.subprocess, "run", fake_run)

    with pytest.raises(SystemExit) as error:
        interceptor.run_interactive_install("install", ["vlc"])
    assert error.value.code == 1
