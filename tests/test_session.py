"""Tests for multi-turn conversation sessions, history pruning, and REPL commands."""

from __future__ import annotations

import json
from pathlib import Path
import pytest

from aie.session import ChatMessage, Session, SessionManager, default_sessions_dir
from aie.assistant import SimpleModeAssistant, run_repl
from aie.providers import ExtractiveProvider, format_prompt

KNOWLEDGE_DIR = Path(__file__).resolve().parent.parent / "src" / "aie" / "knowledge"


def test_session_message_serialization() -> None:
    msg = ChatMessage(role="user", content="hello", timestamp=12345.0)
    data = msg.to_dict()
    assert data == {"role": "user", "content": "hello", "timestamp": 12345.0}

    reconstructed = ChatMessage.from_dict(data)
    assert reconstructed.role == "user"
    assert reconstructed.content == "hello"
    assert reconstructed.timestamp == 12345.0


def test_session_manager_validation() -> None:
    mgr = SessionManager()
    assert mgr.validate_session_id("chat-1") == "chat-1"
    assert mgr.validate_session_id("my_session_2") == "my_session_2"

    with pytest.raises(ValueError):
        mgr.validate_session_id("../escape")
    with pytest.raises(ValueError):
        mgr.validate_session_id("invalid/char")
    with pytest.raises(ValueError):
        mgr.validate_session_id("")
    with pytest.raises(ValueError):
        mgr.validate_session_id("bad space")


def test_session_lifecycle_and_persistence(tmp_path: Path) -> None:
    mgr = SessionManager(sessions_dir=tmp_path)
    session = mgr.get_or_create("demo")
    assert session.session_id == "demo"
    assert session.messages == []

    session.add_user_message("how do I connect to wifi?")
    session.add_assistant_message("use nmcli dev wifi connect <SSID>")
    session.save()

    assert session.file_path.is_file()

    # Reload session from disk
    reloaded = mgr.get_or_create("demo")
    assert len(reloaded.messages) == 2
    assert reloaded.messages[0].role == "user"
    assert reloaded.messages[0].content == "how do I connect to wifi?"
    assert reloaded.messages[1].role == "assistant"
    assert reloaded.messages[1].content == "use nmcli dev wifi connect <SSID>"


def test_session_sliding_window_pruning(tmp_path: Path) -> None:
    session = Session(session_id="sliding", file_path=tmp_path / "sliding.json")
    for i in range(10):
        session.add_user_message(f"user query {i}")
        session.add_assistant_message(f"assistant answer {i}")

    assert len(session.messages) == 20

    # Default sliding window of 6 messages
    history = session.get_history(max_messages=6)
    assert len(history) == 6
    assert history[0]["content"] == "user query 7"
    assert history[-1]["content"] == "assistant answer 9"

    context = session.format_history_context(max_messages=4)
    assert "User: user query 8" in context
    assert "Assistant: assistant answer 9" in context


def test_session_listing_and_deletion(tmp_path: Path) -> None:
    mgr = SessionManager(sessions_dir=tmp_path)
    s1 = mgr.get_or_create("session_a")
    s1.add_user_message("First message in session A")
    s1.save()

    s2 = mgr.get_or_create("session_b")
    s2.add_user_message("First message in session B")
    s2.save()

    listing = mgr.list_sessions()
    assert len(listing) == 2
    ids = {item["session_id"] for item in listing}
    assert ids == {"session_a", "session_b"}

    assert mgr.delete_session("session_a") is True
    assert mgr.delete_session("non_existent") is False
    assert len(mgr.list_sessions()) == 1


def test_format_prompt_incorporates_history() -> None:
    history = [
        {"role": "user", "content": "how do I list files?"},
        {"role": "assistant", "content": "use ls -la"},
    ]
    prompt = format_prompt("what about sorting by size?", "local data", mode="beginner", history=history)
    assert "Conversation history:" in prompt
    assert "User: how do I list files?" in prompt
    assert "Assistant: use ls -la" in prompt
    assert "what about sorting by size?" in prompt


def test_assistant_process_records_turns_in_session(tmp_path: Path) -> None:
    mgr = SessionManager(sessions_dir=tmp_path)
    session = mgr.get_or_create("test_chat")

    class MockHistoryProvider:
        def __init__(self) -> None:
            self.seen_histories: list[list[dict[str, str]]] = []

        def answer(self, question: str, context: str, mode: str, history=None) -> str:
            if history:
                self.seen_histories.append(list(history))
            return f"Answer to: {question}"

        def stream_answer(self, question: str, context: str, mode: str, history=None):
            yield self.answer(question, context, mode, history=history)

    provider = MockHistoryProvider()
    assistant = SimpleModeAssistant(
        knowledge_dir=str(KNOWLEDGE_DIR),
        provider=provider,
        mode="beginner",
        stream=False,
    )

    # First turn
    assistant.process("what is an SSID?", session=session)
    assert len(session.messages) == 2
    assert session.messages[0].content == "what is an SSID?"
    assert session.messages[1].content == "Answer to: what is an SSID?"

    # Second turn (should receive history from turn 1)
    assistant.process("can it be hidden?", session=session)
    assert len(session.messages) == 4
    assert len(provider.seen_histories) == 1
    assert provider.seen_histories[0][0]["content"] == "what is an SSID?"


def test_repl_commands_and_exit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    session = Session(session_id="repl_test", file_path=tmp_path / "repl.json")
    session.add_user_message("initial question")
    session.add_assistant_message("initial answer")

    assistant = SimpleModeAssistant(
        knowledge_dir=str(KNOWLEDGE_DIR),
        provider=ExtractiveProvider(),
        mode="beginner",
    )

    inputs = iter([":help", ":history", ":session", ":mode advanced", ":clear", ":quit"])
    monkeypatch.setattr("builtins.input", lambda _prompt: next(inputs))

    exit_code = run_repl(assistant, session)
    assert exit_code == 0
    assert assistant.mode == "advanced"
    assert len(session.messages) == 0  # Cleared by :clear
