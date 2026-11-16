"""Regression coverage for lazy startup, bounded rendering and provider controls."""

import io
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
from rich.console import Console

from aie import assistant, rendering
from aie.providers import OllamaHTTPProvider


def test_import_keeps_renderers_and_providers_unloaded():
    code = """
import sys
import aie.assistant
assert 'rich.markdown' not in sys.modules
assert 'rich.syntax' not in sys.modules
assert 'aie.providers' not in sys.modules
assert 'aie.profile' not in sys.modules
"""
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1] / "src"))
    subprocess.run([sys.executable, "-c", code], check=True, env=env, timeout=10)


def test_stream_batches_microtokens_and_flushes(monkeypatch):
    monkeypatch.setattr(rendering.time, "perf_counter", lambda: 1.0)
    rendered = []

    def render(text):
        rendered.append(text)
        return text

    answer = rendering.stream_answer(
        iter(["x"] * 1000), "start", console=Console(file=io.StringIO()), render=render,
    )
    assert answer == "start" + "x" * 1000
    assert rendered == ["start", answer]


def test_stream_answer_only_provider_on_terminal(monkeypatch):
    class LegacyProvider:
        def answer(self, question, context, mode):
            return "legacy answer"

    monkeypatch.setattr(assistant, "console", Console(file=io.StringIO(), force_terminal=True))
    engine = assistant.SimpleModeAssistant("", provider=LegacyProvider())
    assert engine._fetch_answer("question", "context", "header", "title") == "legacy answer"


@pytest.mark.parametrize("stream", [False, True])
def test_ollama_token_limits_apply_to_both_request_paths(monkeypatch, stream):
    provider = OllamaHTTPProvider(num_predict=400, code_num_predict=72, keep_alive="15m")
    captured = []

    class Response(io.BytesIO):
        pass

    def open_request(request, **kwargs):
        captured.append(json.loads(request.data))
        return Response(b'{"response":"command", "done":true}\n')

    monkeypatch.setattr("urllib.request.urlopen", open_request)
    for mode, limit in (("code", 72), ("beginner", 400)):
        if stream:
            assert "".join(provider.stream_answer("q", "c", mode)) == "command"
        else:
            assert provider.answer("q", "c", mode) == "command"
        assert captured[-1]["options"]["num_predict"] == limit
        assert captured[-1]["keep_alive"] == "15m"
        assert captured[-1]["stream"] == stream


def test_ollama_environment_settings(monkeypatch):
    monkeypatch.setenv("AIE_NUM_PREDICT", "600")
    monkeypatch.setenv("AIE_CODE_NUM_PREDICT", "250")
    monkeypatch.setenv("AIE_KEEP_ALIVE", "30m")
    provider = OllamaHTTPProvider()
    assert (provider.num_predict, provider.code_num_predict, provider.keep_alive) == (600, 250, "30m")
    assert OllamaHTTPProvider(keep_alive=0).keep_alive == 0
    with pytest.raises(ValueError):
        OllamaHTTPProvider(code_num_predict=0)


def test_disabled_database_ignores_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("AIE_KNOWLEDGE_DB", str(tmp_path / "host.db"))
    engine = assistant.SimpleModeAssistant("", use_knowledge_db=False, extended_knowledge_db_path=tmp_path / "pack.db")
    assert engine.knowledge_db_path is None
    assert engine.extended_knowledge_db_path is None


def test_optimize_cli_missing_database(monkeypatch, tmp_path, capsys):
    target = tmp_path / "missing.db"
    monkeypatch.setattr(sys, "argv", ["aie", "--optimize-db", "--knowledge-db", str(target)])
    assert assistant.main() == 0
    assert not target.exists()
    assert "No knowledge database" in capsys.readouterr().out


def test_download_cli_reports_unconfigured_pack(monkeypatch, capsys):
    monkeypatch.delenv("AIE_KNOWLEDGE_PACK_URL", raising=False)
    monkeypatch.setattr(sys, "argv", ["aie", "--download-knowledge"])
    assert assistant.main() == 1
    assert "AIE_KNOWLEDGE_PACK_URL" in capsys.readouterr().out


def test_history_honors_xdg_state_home(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    legacy = tmp_path / ".config/aie/history"
    legacy.parent.mkdir(parents=True)
    legacy.write_text("previous command\n")
    history = assistant.setup_readline_history()
    assert history == tmp_path / "state/aie/history"
    assert history.read_text() == "previous command\n"


@pytest.mark.parametrize("greeting", ["hi", "Hi!", "hi there", "hello", "hello aie", "hey", "Good morning!"])
def test_greetings_are_not_shell_commands(monkeypatch, greeting):
    # Conversation wins even when a command happens to have the same name.
    monkeypatch.setattr(assistant.shutil, "which", lambda name: "/usr/bin/" + name)
    assert not assistant.is_shell_command(greeting)


@pytest.mark.parametrize("command", ["!hi", "$ hi", "ls -la", "echo hi"])
def test_greeting_routing_preserves_explicit_commands(command):
    assert assistant.is_shell_command(command)


@pytest.mark.parametrize("text, expected", [
    ("hi", "hi"), ("ok", "ok"), ("ls -la", "ls -la"),
    ("echo hi; date", "echo hi; date"), ("$ ls", "$ ls"),
    ("ask !ls", "!ls"), ("? !ls", "!ls"), ("aie !ls", "!ls"),
    ("explain !ls", "explain !ls"), ("? cd /tmp", "cd /tmp"),
])
def test_repl_routes_ordinary_text_to_assistant(monkeypatch, text, expected):
    from aie import repl

    class Engine:
        mode = "beginner"
        model = "test"

        def greet(self):
            pass

        def process(self, query, session=None):
            received.append(query)
            return True

    received = []
    inputs = iter([text, "exit"])
    monkeypatch.setattr(repl, "read_command", lambda prompt: next(inputs))
    monkeypatch.setattr(assistant, "setup_readline_history", lambda name: None)
    monkeypatch.setattr(assistant, "console", Console(file=io.StringIO()))
    monkeypatch.setattr(assistant, "handle_shell_command", lambda command: pytest.fail(f"Greeting reached Bash: {command}"))
    assert assistant.run_repl(Engine(), session=None, interactive=True) == 0
    assert received == [expected]


@pytest.mark.parametrize("approved", [False, True])
def test_repl_shell_escape_requires_confirmation(monkeypatch, approved):
    from aie import repl
    from types import SimpleNamespace

    calls = []
    prompts = []
    inputs = iter(["!echo hi", "exit"])
    engine = SimpleNamespace(mode="beginner", model="test", greet=lambda: None)
    monkeypatch.setattr(repl, "read_command", lambda prompt: next(inputs))
    monkeypatch.setattr(assistant, "setup_readline_history", lambda name: None)
    monkeypatch.setattr(assistant, "console", Console(file=io.StringIO()))
    monkeypatch.setattr(repl, "confirm", lambda prompt: prompts.append(prompt) or approved)
    monkeypatch.setattr(assistant, "handle_shell_command", lambda command: calls.append(command) or 0)
    assert assistant.run_repl(engine, session=None, interactive=True) == 0
    assert len(prompts) == 1
    assert calls == (["!echo hi"] if approved else [])


def test_shell_escape_non_tty_fails_closed(monkeypatch):
    from aie import repl
    from types import SimpleNamespace

    inputs = iter(["!echo hi", "!", "/typo", "exit"])
    output = io.StringIO()
    engine = SimpleNamespace(mode="beginner", model="test", greet=lambda: None)
    monkeypatch.setattr(sys, "stdin", io.StringIO())
    monkeypatch.setattr(repl, "read_command", lambda prompt: next(inputs))
    monkeypatch.setattr(assistant, "setup_readline_history", lambda name: None)
    monkeypatch.setattr(assistant, "console", Console(file=output))
    monkeypatch.setattr(assistant, "handle_shell_command", lambda command: pytest.fail("Non-TTY execution"))
    assert assistant.run_repl(engine, session=None, interactive=True) == 0
    assert "Cancelled. Nothing ran." in output.getvalue()
    assert "Usage: !command" in output.getvalue()
    assert "Unknown AIE command" in output.getvalue()


@pytest.mark.parametrize("text, status", [("Hi!", "greeting"), ("Good afternoon", "greeting"), ("thanks a lot", "thanks")])
def test_social_replies_need_no_model_or_retrieval(monkeypatch, tmp_path, text, status):
    from aie.session import Session

    engine = assistant.SimpleModeAssistant(str(tmp_path / "absent"))
    session = Session("social", tmp_path / "social.json")
    assert engine.process(text, session=session)
    assert engine.history[-1]["status"] == status
    assert engine._provider is None
    assert engine._rag is None
    assert engine._pagetree is None
    assert session.messages[0].content == text
    assert len(session.messages) == 2


@pytest.mark.parametrize("text", ["hi, how do I configure wifi?", "thanks, how do I fix wifi?"])
def test_greeting_does_not_swallow_question(text):
    assert assistant.detect_intent(text) == "network"
