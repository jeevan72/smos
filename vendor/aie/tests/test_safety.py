from aie.safety import SafetyLevel, confirm, evaluate_argv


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


def test_package_flags_and_standalone_tools() -> None:
    # Packages with -y flag
    assert evaluate_argv(["sudo", "apt", "install", "-y", "vlc"]).level is SafetyLevel.CONFIRM
    assert evaluate_argv(["sudo", "nala", "install", "--yes", "vlc"]).level is SafetyLevel.CONFIRM

    # Standalone tools
    for tool in ("pwd", "clear", "nautilus", "simplemode-assistant", "linutil"):
        assert evaluate_argv([tool]).level is SafetyLevel.SAFE
        assert evaluate_argv([tool, "unexpected_arg"]).level is SafetyLevel.BLOCK


def test_whitelisted_inspection_commands() -> None:
    # df commands
    assert evaluate_argv(["df", "-h"]).level is SafetyLevel.SAFE
    assert evaluate_argv(["df", "/home"]).level is SafetyLevel.SAFE
    assert evaluate_argv(["df", "not_an_option_or_path"]).level is SafetyLevel.BLOCK

    # ls commands
    assert evaluate_argv(["ls"]).level is SafetyLevel.SAFE
    assert evaluate_argv(["ls", "-la", "/home"]).level is SafetyLevel.SAFE

    # apt-cache commands
    assert evaluate_argv(["apt-cache", "search", "vlc"]).level is SafetyLevel.SAFE
    assert evaluate_argv(["apt-cache", "show", "vlc"]).level is SafetyLevel.SAFE
    assert evaluate_argv(["apt-cache", "policy", "vlc"]).level is SafetyLevel.SAFE
    assert evaluate_argv(["apt-cache", "unsupported_verb"]).level is SafetyLevel.BLOCK

    # nmcli commands
    assert evaluate_argv(["nmcli", "device", "wifi", "list"]).level is SafetyLevel.SAFE
    assert evaluate_argv(["nmcli", "device", "status"]).level is SafetyLevel.SAFE
    assert evaluate_argv(["nmcli", "general", "status"]).level is SafetyLevel.SAFE
    assert evaluate_argv(["nmcli", "device", "wifi", "connect", "evil"]).level is SafetyLevel.BLOCK


def test_confirm_handles_interrupt_and_eof() -> None:
    def raise_interrupt(_: str) -> str:
        raise KeyboardInterrupt

    def raise_eof(_: str) -> str:
        raise EOFError

    assert confirm("Run?", stdin=_Tty(), input_fn=raise_interrupt) is False
    assert confirm("Run?", stdin=_Tty(), input_fn=raise_eof) is False


def test_handle_shell_command_destructive_with_sudo_asks_confirmation() -> None:
    from unittest.mock import MagicMock, patch
    from rich.console import Console
    from aie.shell import handle_shell_command

    console = Console(quiet=True)
    cd_mock = MagicMock()
    for cmd in ("sudo rm -rf /", "sudo dd if=/dev/zero of=/dev/sda", "pkexec shred -u file", "sudo mkfs.ext4 /dev/sda1"):
        with patch("rich.prompt.Prompt.ask", return_value="n"):
            with patch("subprocess.run") as mock_run:
                code = handle_shell_command(cmd, console=console, change_directory=cd_mock)
                assert code == 130
                mock_run.assert_not_called()


