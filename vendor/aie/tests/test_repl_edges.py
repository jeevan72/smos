"""Assistant-first routing at the input boundary, without runtime side effects."""

import io
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest
from rich.console import Console

from aie import config, repl, shell


@pytest.fixture(params=[False, True], ids=["repl", "interactive"])
def terminal(monkeypatch, request):
    output = io.StringIO()
    console = Console(file=output, width=120, color_system=None)
    monkeypatch.setattr(console, "clear", Mock())
    engine = SimpleNamespace(
        mode="beginner", model="test", greet=Mock(), process=Mock(return_value=True),
        set_model=Mock(),
    )
    session = SimpleNamespace(
        session_id="edge-test", messages=[], clear=Mock(), get_history=Mock(return_value=[]),
    )
    state = SimpleNamespace(
        engine=engine, session=session, output=output, console=console,
        setup_history=Mock(return_value=None), execute=Mock(return_value=0), cd=Mock(),
        choose_model=Mock(return_value=None), confirm=Mock(return_value=False), save_model=Mock(),
    )
    monkeypatch.setattr(repl, "confirm", state.confirm)
    monkeypatch.setattr(config, "set_configured_model", state.save_model)

    def run(*lines, session=session):
        # Exhaustion is a test failure, not StopIteration repeatedly swallowed by the REPL.
        state.input = Mock(side_effect=[*lines, EOFError(), pytest.fail.Exception("Input exhausted")])
        monkeypatch.setattr("builtins.input", state.input)
        assert repl.run_repl(
            engine, session, console=console, setup_history=state.setup_history,
            format_prompt=lambda cwd: "aie> ", handle_shell_command=state.execute,
            handle_cd=state.cd, choose_model=state.choose_model, interactive=request.param,
        ) == 0
        state.setup_history.assert_called_once_with("history")
        assert engine.greet.call_count == int(request.param)

    state.run = run
    return state


@pytest.mark.parametrize("text", [
    "hi", "ls -la", "install cmake", "rm -rf /", "$ ls", "echo a; date",
    "true && false || pwd", "cat < input > output &", "echo $(whoami)",
    "echo `id`", "NAME=value command", "*.txt", "./script", "../script", "/usr/bin/id",
    "~/script", "echo 'unterminated", "[bold]not markup[/bold]", "hello\x00world",
    "\u4f60\u597d", "caf\u00e9", "cafe\u0301", "\U0001f916", "\u202eecho hi",
    "\uff01echo hi", "\uff1amode code", "\u200b!echo hi", "aieish !id", "askew !id",
    "cdrom", "modelish test", "question\twith\ttabs", "question\nwith newline",
])
def test_ordinary_input_never_reaches_shell(terminal, text):
    terminal.run(" \t" + text + "\t ")
    terminal.engine.process.assert_called_once_with(text, session=terminal.session)
    terminal.execute.assert_not_called()
    terminal.confirm.assert_not_called()
    terminal.cd.assert_not_called()
    terminal.choose_model.assert_not_called()
    terminal.engine.set_model.assert_not_called()
    assert terminal.engine.mode == "beginner"


@pytest.mark.parametrize("text", ["", " ", "\t\r", "\u00a0\u2003", "?", "? \t"])
def test_empty_input_is_ignored(terminal, text):
    terminal.run(text, "next question")
    terminal.engine.process.assert_called_once_with("next question", session=terminal.session)
    terminal.confirm.assert_not_called()
    terminal.execute.assert_not_called()
    assert "Error:" not in terminal.output.getvalue()


@pytest.mark.parametrize("prefix", ["?", "? ", "aie ", "ask ", "aie\t", "ask\u2003"])
@pytest.mark.parametrize("payload", ["!echo hi", "exit", ":mode code", "cd /tmp", "/model test"])
def test_forced_assistant_bypasses_controls(terminal, prefix, payload):
    terminal.run(prefix + payload, "next question")
    assert terminal.engine.process.call_args_list == [
        call(payload, session=terminal.session), call("next question", session=terminal.session),
    ]
    terminal.execute.assert_not_called()
    terminal.confirm.assert_not_called()
    terminal.cd.assert_not_called()
    terminal.choose_model.assert_not_called()
    terminal.engine.set_model.assert_not_called()
    assert terminal.engine.mode == "beginner"


@pytest.mark.parametrize("text", ["explain !id", "explain\t:mode code", "? ask !id", "aie ? exit"])
def test_assistant_prefix_is_removed_only_once(terminal, text):
    terminal.run(text)
    expected = text if text.startswith("explain") else text.split(maxsplit=1)[1]
    terminal.engine.process.assert_called_once_with(expected, session=terminal.session)
    terminal.execute.assert_not_called()
    terminal.confirm.assert_not_called()


@pytest.mark.parametrize("text", [
    ":modeXYZ", ":modeXYZ code", "/modeXYZ advanced", ":mode=code", "/mode/code",
    ":modelXYZ test", "/models test", ":cdrom /tmp", "/cd=tmp", ":pwd extra",
    "/help extra", ":exit now", ":", "/typo",
])
def test_malformed_controls_do_not_mutate_state(terminal, text):
    terminal.run(text)
    if text == "/mode/code":
        terminal.engine.process.assert_called_once_with(text, session=terminal.session)
    else:
        terminal.engine.process.assert_not_called()
        assert "Unknown AIE command" in terminal.output.getvalue()
    assert terminal.engine.mode == "beginner"
    terminal.engine.set_model.assert_not_called()
    terminal.choose_model.assert_not_called()
    terminal.cd.assert_not_called()
    terminal.execute.assert_not_called()
    terminal.confirm.assert_not_called()


@pytest.mark.parametrize("text, target", [
    ("cd", "~"), (":CD", "~"), ("/cd   ", "~"), ("cd -", "-"),
    ("cd\t/tmp", "/tmp"), (":cd\u2003~/My Files", "~/My Files"),
    ("/CD\t../relative path", "../relative path"),
    ("cd /tmp; echo nope", "/tmp; echo nope"),
])
def test_cd_dispatches_literal_argument_only(terminal, text, target):
    terminal.run(text)
    terminal.cd.assert_called_once_with(target)
    terminal.engine.process.assert_not_called()
    terminal.execute.assert_not_called()
    terminal.confirm.assert_not_called()


@pytest.mark.parametrize("text", ["pwd", ":PWD", "/pwd"])
def test_pwd_is_a_control_not_a_shell_command(terminal, monkeypatch, text):
    monkeypatch.setattr(repl.os, "getcwd", lambda: "/virtual/workspace")
    terminal.run(text)
    assert "/virtual/workspace" in terminal.output.getvalue()
    terminal.engine.process.assert_not_called()
    terminal.execute.assert_not_called()
    terminal.confirm.assert_not_called()


@pytest.mark.parametrize("text", [":model", "/MODEL", "model", ":models", "/models", "models"])
def test_model_picker_is_injected(terminal, text):
    terminal.run(text)
    terminal.choose_model.assert_called_once_with(terminal.engine)
    terminal.engine.process.assert_not_called()
    terminal.engine.set_model.assert_not_called()


@pytest.mark.parametrize("text", [":model Test:2B", "/MODEL\tTest:2B", "model\u2003Test:2B"])
def test_direct_model_preserves_name(terminal, text):
    terminal.run(text)
    terminal.engine.set_model.assert_called_once_with("Test:2B")
    terminal.save_model.assert_called_once_with("Test:2B")
    terminal.choose_model.assert_not_called()
    terminal.engine.process.assert_not_called()


@pytest.mark.parametrize("failure_at", ["set_model", "save_model"])
def test_model_failure_is_reported_and_loop_continues(terminal, failure_at):
    failing = terminal.engine.set_model if failure_at == "set_model" else terminal.save_model
    failing.side_effect = ValueError("model unavailable")
    terminal.run("/model missing", "next question")
    assert "Failed to switch model: model unavailable" in terminal.output.getvalue()
    terminal.engine.process.assert_called_once_with("next question", session=terminal.session)
    if failure_at == "set_model":
        terminal.save_model.assert_not_called()


@pytest.mark.parametrize("text, expected", [
    (":mode", "beginner"), ("/MODE\tCODE", "code"), (":mode elder", "elder"),
    ("/mode advanced", "advanced"), (":mode beginner", "beginner"),
    (":mode unknown", "beginner"), ("/mode code extra", "beginner"),
])
def test_mode_controls_validate_entire_argument(terminal, text, expected):
    terminal.run(text)
    assert terminal.engine.mode == expected
    terminal.engine.process.assert_not_called()
    terminal.execute.assert_not_called()
    if text.endswith(("unknown", "extra")):
        assert "Invalid mode" in terminal.output.getvalue()


def test_session_absent_is_supported(terminal):
    terminal.run(":clear", ":history", ":session", "hello", session=None)
    assert terminal.output.getvalue().count("enable a conversation session") == 3
    terminal.engine.process.assert_called_once_with("hello", session=None)
    terminal.session.clear.assert_not_called()
    terminal.session.get_history.assert_not_called()


def test_session_controls_and_console_clear_are_distinct(terminal):
    terminal.session.messages = [object(), object()]
    terminal.session.get_history.return_value = [
        {"role": "user", "content": "first question"},
        {"role": "assistant", "content": "first answer"},
    ]
    terminal.run("clear", ":history", ":session", ":clear")
    terminal.console.clear.assert_called_once_with()
    terminal.session.clear.assert_called_once_with()
    terminal.session.get_history.assert_called_once_with(max_messages=10)
    assert "first question" in terminal.output.getvalue()
    assert "first answer" in terminal.output.getvalue()
    assert "2 messages stored" in terminal.output.getvalue()
    terminal.engine.process.assert_not_called()


@pytest.mark.parametrize("approved", [False, True])
@pytest.mark.parametrize("command", ["!echo a; date", "!echo $(id) | cat > out", "!cd /tmp", "!!", "! [bold]x[/bold]"])
def test_explicit_shell_requires_confirmation_each_time(terminal, approved, command):
    terminal.confirm.side_effect = [approved, False]
    terminal.run(" \t" + command + " ", "!second", "next question")
    assert terminal.confirm.call_args_list == [call("Run this shell command? [y/N]")] * 2
    assert terminal.execute.call_args_list == ([call(command)] if approved else [])
    terminal.cd.assert_not_called()
    terminal.engine.process.assert_called_once_with("next question", session=terminal.session)
    assert "Cancelled. Nothing ran." in terminal.output.getvalue()


@pytest.mark.parametrize("text", ["!", "! \t"])
def test_empty_shell_escape_does_not_prompt(terminal, text):
    terminal.run(text)
    terminal.confirm.assert_not_called()
    terminal.execute.assert_not_called()
    terminal.engine.process.assert_not_called()
    assert "Usage: !command" in terminal.output.getvalue()


@pytest.mark.parametrize("status", [0, 1, 127, 130])
def test_shell_status_does_not_end_loop(terminal, status):
    terminal.confirm.return_value = True
    terminal.execute.return_value = status
    terminal.run("!example", "next question")
    terminal.execute.assert_called_once_with("!example")
    terminal.engine.process.assert_called_once_with("next question", session=terminal.session)
    assert ("Shell command exited with status" in terminal.output.getvalue()) == bool(status)


@pytest.mark.parametrize("error", [RuntimeError("broken [literal]"), KeyboardInterrupt()])
@pytest.mark.parametrize("operation, text", [
    ("process", "question"), ("process", "? !id"), ("cd", "cd /missing"),
    ("choose_model", "/model"), ("confirm", "!example"), ("execute", "!example"),
])
def test_operation_errors_do_not_break_next_turn(terminal, error, operation, text):
    target = terminal.engine.process if operation == "process" else getattr(terminal, operation)
    terminal.confirm.return_value = True
    target.side_effect = [error, True]
    terminal.run(text, "next question")
    assert terminal.engine.process.call_args_list[-1] == call("next question", session=terminal.session)
    expected = "Operation cancelled" if isinstance(error, KeyboardInterrupt) else "Error: broken [literal]"
    assert expected in terminal.output.getvalue()
    if operation != "execute":
        terminal.execute.assert_not_called()


@pytest.mark.parametrize("text", ["question", "? exit"])
def test_assistant_can_end_loop(terminal, text):
    terminal.engine.process.return_value = False
    terminal.run(text, "must not be read")
    assert terminal.input.call_count == 1
    assert terminal.engine.process.call_count == 1


@pytest.mark.parametrize("text", ["exit", "QUIT", "bye", ":exit", ":quit", ":Q"])
def test_exit_controls_stop_before_next_input(terminal, text):
    terminal.run(" \t" + text + " ", "must not be read")
    assert terminal.input.call_count == 1
    terminal.engine.process.assert_not_called()
    terminal.execute.assert_not_called()


@pytest.mark.parametrize("error", [EOFError(), KeyboardInterrupt()])
@pytest.mark.parametrize("lines", [[], ["!echo \\"], ["? question \\", "continued \\"]])
def test_input_cancellation_never_dispatches_partial_command(terminal, error, lines):
    assert repl.read_command is shell.read_command
    terminal.run(*lines, error, "must not be read")
    assert terminal.input.call_count == len(lines) + 1
    assert "Session ended" in terminal.output.getvalue()
    terminal.engine.process.assert_not_called()
    terminal.execute.assert_not_called()
    terminal.confirm.assert_not_called()


@pytest.mark.parametrize("lines, expected", [
    (["question \\", "part two \\", "part three"], "question part two part three"),
    (["? \\", "!echo hi"], "!echo hi"),
    (["aie \\", ":mode code"], ":mode code"),
])
def test_complete_multiline_input_is_dispatched_once(terminal, lines, expected):
    terminal.run(*lines)
    terminal.engine.process.assert_called_once_with(expected, session=terminal.session)
    terminal.execute.assert_not_called()
    terminal.confirm.assert_not_called()
    assert terminal.engine.mode == "beginner"


def test_multiline_shell_denial_discards_whole_command(terminal):
    terminal.run("!echo one \\", "&& echo two", "next question")
    terminal.confirm.assert_called_once_with("Run this shell command? [y/N]")
    terminal.execute.assert_not_called()
    terminal.engine.process.assert_called_once_with("next question", session=terminal.session)


def test_empty_multiline_input_is_ignored(terminal):
    terminal.run("\\", "   ", "next question")
    terminal.engine.process.assert_called_once_with("next question", session=terminal.session)
    assert "Error:" not in terminal.output.getvalue()
