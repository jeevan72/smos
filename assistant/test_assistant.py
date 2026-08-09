from pathlib import Path

import pytest

from .assistant import (
    PageTree,
    SimpleModeAssistant,
    correction_candidate,
    correction_candidates,
    detect_intent,
    parse_control_command,
)


KNOWLEDGE = Path(__file__).resolve().parent.parent / "knowledge"


def test_control_commands_are_explicit() -> None:
    assert parse_control_command("quit") == "quit"
    assert parse_control_command("list topics") == "topics"
    assert parse_control_command("How do I exit fullscreen?") is None
    assert parse_control_command("Can you help with my printer?") is None
    assert parse_control_command("Show all Wi-Fi options") is None


def test_intent_does_not_treat_generic_verbs_as_install() -> None:
    assert detect_intent("How do I get internet access?") == "network"
    assert detect_intent("How do I add a network connection?") == "network"
    assert detect_intent("How do I delete a file?") == "files"
    assert detect_intent("How do I install a printer?") == "printer"


def test_typo_candidates_are_conservative() -> None:
    candidate = correction_candidate("wfi")
    assert candidate is not None
    assert candidate.replacement == "wifi"
    assert correction_candidate("https://example.com") is None
    assert correction_candidate("my-file.txt") is None
    assert correction_candidates('connect to "My Wfi Network"') == ()
    assert correction_candidates("What's wfi")[-1].replacement == "wifi"
    assert correction_candidates("user's wfi")[-1].replacement == "wifi"


def test_correction_preserves_quoted_values() -> None:
    assistant = SimpleModeAssistant(str(KNOWLEDGE), confirm_fn=lambda _prompt: "y")
    assistant.process('wfi "wfi"')
    assert assistant.history[-1]["corrected"] == 'wifi "wfi"'


def test_correction_can_be_accepted_or_declined() -> None:
    accepted = SimpleModeAssistant(str(KNOWLEDGE), confirm_fn=lambda _prompt: "y")
    accepted.process("wfi")
    assert accepted.history[-1]["corrected"] == "wifi"
    assert accepted.history[-1]["correction_accepted"] is True

    declined = SimpleModeAssistant(str(KNOWLEDGE), confirm_fn=lambda _prompt: "n")
    declined.process("wfi")
    assert declined.history[-1]["corrected"] == "wfi"
    assert declined.history[-1]["correction_accepted"] is False


def test_page_tree_normalizes_and_ranks_queries() -> None:
    tree = PageTree(str(KNOWLEDGE))
    result = tree.lookup_detailed("How do I connect to Wi-Fi?", "network")
    assert result is not None
    assert result.topic == "wifi"
    assert result.confidence in {"high", "medium"}


def test_page_tree_rejects_missing_index(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Knowledge index not found"):
        PageTree(str(tmp_path))


def test_page_tree_ignores_missing_document(tmp_path: Path) -> None:
    (tmp_path / "index.json").write_text('{"wifi": ["wifi"]}', encoding="utf-8")
    (tmp_path / "files.md").write_text("# Files\n\nfile help", encoding="utf-8")
    tree = PageTree(str(tmp_path))
    assert any("no document" in item.message for item in tree.diagnostics)
    assert tree.lookup_detailed("wifi") is None


def test_history_records_control_and_normal_turns() -> None:
    assistant = SimpleModeAssistant(str(KNOWLEDGE), confirm_fn=lambda _prompt: "n")
    assert assistant.process("topics") is True
    assert assistant.process("quit") is False
    assert [turn["status"] for turn in assistant.history] == ["topics", "quit"]


def test_request_errors_are_recoverable(monkeypatch: pytest.MonkeyPatch) -> None:
    assistant = SimpleModeAssistant(str(KNOWLEDGE), confirm_fn=lambda _prompt: "n")
    monkeypatch.setattr(assistant.pagetree, "lookup_detailed", lambda *_args: (_ for _ in ()).throw(RuntimeError("broken lookup")))

    with pytest.raises(RuntimeError, match="broken lookup"):
        assistant.process("wifi")

    assert assistant.history == []
