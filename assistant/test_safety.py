from .safety import SafetyLevel, confirm, evaluate_argv
import pytest


def test_read_only_commands_are_safe() -> None:
    assert evaluate_argv(["nmcli", "connection", "show"]).level is SafetyLevel.SAFE


def test_system_changes_need_confirmation() -> None:
    assert evaluate_argv(["sudo", "apt", "install", "vlc"]).level is SafetyLevel.CONFIRM
    assert evaluate_argv(["sudo", "reboot"]).level is SafetyLevel.CONFIRM
    assert evaluate_argv(["sudo", "apt", "purge", "firefox"]).level is SafetyLevel.CONFIRM
    assert evaluate_argv(["sudo", "nala", "install", "vlc"]).level is SafetyLevel.CONFIRM
    assert evaluate_argv(["sudo", "nala", "update"]).level is SafetyLevel.CONFIRM


class _NonTty:
    def isatty(self) -> bool:
        return False


class _Tty:
    def isatty(self) -> bool:
        return True


def test_confirmation_fails_closed_for_non_tty_or_non_yes_input() -> None:
    assert confirm("Run?", stdin=_NonTty(), input_fn=lambda _: "y") is False
    assert confirm("Run?", stdin=_Tty(), input_fn=lambda _: "") is False
    assert confirm("Run?", stdin=_Tty(), input_fn=lambda _: "garbage") is False
    assert confirm("Run?", stdin=_Tty(), input_fn=lambda _: "yes") is True


def test_confirmation_prompt_does_not_duplicate_the_default_marker() -> None:
    seen: list[str] = []
    assert confirm("Run this command? [y/N]", stdin=_Tty(), input_fn=lambda prompt: seen.append(prompt) or "y") is True
    assert seen == ["Run this command? [y/N] "]


def test_unknown_privileged_commands_are_blocked() -> None:
    assert evaluate_argv(["sudo", "sh", "-c", "something"]).level is SafetyLevel.BLOCK


@pytest.mark.parametrize("argv", [
    ["nmcli", "connection", "delete", "home"],
    ["nmcli", "networking", "off"],
    ["nmcli", "device", "disconnect", "wlan0"],
    ["nmcli", "networking", "connectivity", "check"],
    ["apt-cache", "gencaches"],
    ["ls", "|", "sh"],
    ["sudo", "apt", "install", "vlc", ";", "reboot"],
    ["ls", "\x00"],
])
def test_mutations_and_composed_commands_are_not_auto_safe(argv):
    assert evaluate_argv(argv).level is SafetyLevel.BLOCK


@pytest.mark.parametrize("argv", [
    ["nmcli", "general", "status"],
    ["nmcli", "device", "wifi", "list"],
    ["apt-cache", "search", "vlc"],
])
def test_reviewed_information_queries_remain_safe(argv):
    assert evaluate_argv(argv).level is SafetyLevel.SAFE
