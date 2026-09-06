from pathlib import Path

import pytest

from aie import providers as providers_module
from aie.assistant import (
    PageTree,
    SimpleModeAssistant,
    correction_candidate,
    correction_candidates,
    detect_intent,
    parse_control_command,
    package_plan,
)
from aie.providers import ExtractiveProvider, OllamaProvider, build_provider
from aie.rag import LocalRag, RagRouter
from aie.system_context import SystemContextCollector


KNOWLEDGE = Path(__file__).resolve().parent.parent / "src" / "aie" / "knowledge"


def test_control_commands_are_explicit() -> None:
    assert parse_control_command("quit") == "quit"
    assert parse_control_command("list topics") == "topics"
    assert parse_control_command("commands") == "commands"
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


def test_toolbox_requests_use_the_linutil_guide() -> None:
    assert detect_intent("open the system toolbox") == "toolbox"
    result = PageTree(str(KNOWLEDGE)).lookup_detailed("How do I open linutil?", "toolbox")
    assert result is not None
    assert result.topic == "toolbox"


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


def test_rag_retrieves_nested_custom_documentation(tmp_path: Path) -> None:
    custom = tmp_path / "distro"
    custom.mkdir()
    (custom / "ssh.md").write_text("# SSH policy\n\nEnable SSH only after confirming the firewall policy.", encoding="utf-8")
    result = LocalRag([custom]).search("How do I enable SSH with the firewall policy?")
    assert result
    assert result[0].source.name == "ssh.md"


def test_rag_normalizes_hyphenated_wifi_queries() -> None:
    result = LocalRag([KNOWLEDGE]).search("Explain Wi-Fi setup briefly")
    assert result
    assert result[0].source.name == "wifi.md"


def test_rag_answers_qwen_model_questions() -> None:
    result = LocalRag([KNOWLEDGE]).search("What is Qwen?")
    assert result
    assert result[0].source.name == "qwen.md"


def test_model_is_used_when_qwen_has_no_local_guide() -> None:
    class Model:
        def answer(self, question: str, context: str, mode: str) -> str:
            assert "No matching local guide" in context
            return "Qwen is a language model."

    assistant = SimpleModeAssistant(str(KNOWLEDGE), provider=Model())
    assistant.process("What is an LLM?")
    assert assistant.history[-1]["topic"] == "model"


def test_rag_router_only_collects_system_state_for_diagnostics() -> None:
    router = RagRouter()
    assert router.route("How do I enable SSH?") == "rag"
    assert router.route("Why is my WiFi not working?") == "system"
    assert router.route("wifi") == "simple"


def test_system_context_is_read_only_and_targeted() -> None:
    commands: list[tuple[str, ...]] = []
    collector = SystemContextCollector(runner=lambda argv: commands.append(tuple(argv)) or "ok")
    facts = collector.collect("my wifi is not working", "network")
    assert any(fact.name == "network routes" for fact in facts)
    assert all(command[0] in {"uname", "df", "ip", "resolvectl"} for command in commands)


def test_assistant_records_rag_route_for_knowledge_question() -> None:
    assistant = SimpleModeAssistant(str(KNOWLEDGE), confirm_fn=lambda _prompt: "n", provider=ExtractiveProvider())
    assistant.process("How do I connect to Wi-Fi?")
    assert assistant.history[-1]["route"] == "rag"
    assert assistant.history[-1]["rag_sources"]


def test_compact_qwen_is_the_default_local_model() -> None:
    provider = build_provider("ollama")
    assert isinstance(provider, OllamaProvider)
    assert provider.model == "qwen3.5:0.8b"


def test_package_plan_is_fast_and_requires_confirmation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("aie.assistant.shutil.which", lambda command: None)
    calls: list[tuple[str, ...]] = []
    assistant = SimpleModeAssistant(
        str(KNOWLEDGE),
        provider=ExtractiveProvider(),
        action_confirm_fn=lambda _prompt: "y",
        action_runner=lambda argv: calls.append(argv) or 0,
    )
    assistant.process("install cmake")
    assert calls == [("sudo", "apt", "install", "cmake")]
    assert assistant.history[-1]["status"] == "executed"


def test_package_plan_accepts_boolean_confirmation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("aie.assistant.shutil.which", lambda command: None)
    calls: list[tuple[str, ...]] = []
    assistant = SimpleModeAssistant(
        str(KNOWLEDGE),
        provider=ExtractiveProvider(),
        action_confirm_fn=lambda _prompt: True,
        action_runner=lambda argv: calls.append(argv) or 0,
    )
    assistant.process("install cmake")
    assert calls == [("sudo", "apt", "install", "cmake")]


def test_package_plan_prefers_nala_after_bootstrap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("aie.assistant.shutil.which", lambda command: "/usr/bin/nala" if command == "nala" else None)
    assert package_plan("install cmake").argv == ("sudo", "nala", "install", "cmake")
    assert package_plan("install nala").argv == ("sudo", "apt", "install", "nala")


def test_update_plan_runs_update_then_upgrade(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("aie.assistant.shutil.which", lambda command: "/usr/bin/nala" if command == "nala" else None)
    plan = package_plan("update")
    assert plan is not None
    assert plan.commands == (("sudo", "nala", "update"), ("sudo", "nala", "upgrade"))

    calls: list[tuple[str, ...]] = []
    assistant = SimpleModeAssistant(str(KNOWLEDGE), provider=ExtractiveProvider(), action_confirm_fn=lambda _: True, action_runner=lambda argv: calls.append(argv) or 0)
    assistant.process("update")
    assert calls == [("sudo", "nala", "update"), ("sudo", "nala", "upgrade")]


def test_package_plan_rejects_shell_syntax() -> None:
    assert package_plan("install cmake; reboot") is None


def test_non_tty_package_request_never_executes(monkeypatch: pytest.MonkeyPatch) -> None:
    class NonTty:
        def isatty(self) -> bool:
            return False

    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr("sys.stdin", NonTty())
    assistant = SimpleModeAssistant(
        str(KNOWLEDGE),
        provider=ExtractiveProvider(),
        action_runner=lambda argv: calls.append(argv) or 0,
    )
    assistant.process("install cmake")
    assert calls == []
    assert assistant.history[-1]["status"] == "cancelled"


def test_non_exact_package_language_never_reaches_model() -> None:
    class Model:
        def answer(self, *_args: object) -> str:
            raise AssertionError("Package language must not be sent to the model")

    assistant = SimpleModeAssistant(str(KNOWLEDGE), provider=Model())
    assistant.process("can you install cmake for me")
    assert assistant.history[-1]["status"] == "package_request_needs_clarification"


def test_ollama_provider_explains_missing_model(monkeypatch: pytest.MonkeyPatch) -> None:
    import io
    import urllib.error

    def fake_urlopen(*args: object, **kwargs: object) -> None:
        raise urllib.error.HTTPError(
            "http://127.0.0.1:11434/api/generate",
            404,
            "Not Found",
            hdrs=None,  # type: ignore[arg-type]
            fp=io.BytesIO(b"model 'qwen3.5:0.8b' not found"),
        )

    monkeypatch.setattr(providers_module.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(RuntimeError, match="ollama pull qwen3.5:0.8b"):
        OllamaProvider("qwen3.5:0.8b").answer("hello", "local guide", "beginner")


def test_ollama_http_provider_success(monkeypatch: pytest.MonkeyPatch) -> None:
    import io
    from unittest.mock import MagicMock
    from aie.providers import OllamaHTTPProvider

    mock_resp = MagicMock()
    mock_resp.read.return_value = b'{"model": "qwen3.5:0.8b", "response": "Network Manager helps you connect.", "done": true}'
    mock_resp.__enter__.return_value = mock_resp

    monkeypatch.setattr(providers_module.urllib.request, "urlopen", lambda *_, **__: mock_resp)
    provider = OllamaHTTPProvider("qwen3.5:0.8b")
    answer = provider.answer("how to wifi", "use nmcli", "beginner")
    assert answer == "Network Manager helps you connect."


def test_ollama_http_provider_connection_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    import urllib.error
    from aie.providers import OllamaHTTPProvider

    def fake_refused(*args: object, **kwargs: object) -> None:
        raise urllib.error.URLError(ConnectionRefusedError("Connection refused"))

    monkeypatch.setattr(providers_module.urllib.request, "urlopen", fake_refused)
    provider = OllamaHTTPProvider("qwen3.5:0.8b")
    with pytest.raises(RuntimeError, match="Cannot connect to Ollama"):
        provider.answer("how to wifi", "use nmcli", "beginner")


def test_ollama_http_provider_streaming(monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import MagicMock
    from aie.providers import OllamaHTTPProvider

    chunks = [
        b'{"response": "Hello", "done": false}\n',
        b'{"response": " world", "done": false}\n',
        b'{"response": "!", "done": true}\n',
    ]
    mock_resp = MagicMock()
    mock_resp.__iter__.return_value = iter(chunks)
    mock_resp.__enter__.return_value = mock_resp

    monkeypatch.setattr(providers_module.urllib.request, "urlopen", lambda *_, **__: mock_resp)
    provider = OllamaHTTPProvider("qwen3.5:0.8b")
    tokens = list(provider.stream_answer("hello", "context", "beginner"))
    assert tokens == ["Hello", " world", "!"]


def test_extractive_provider_streaming() -> None:
    from aie.providers import ExtractiveProvider

    provider = ExtractiveProvider()
    tokens = list(provider.stream_answer("hello", "reviewed guide", "beginner"))
    assert tokens == ["reviewed guide"]


def test_package_plan_fast_path_in_main(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys
    from aie.assistant import main

    monkeypatch.setattr(sys, "argv", ["aie", "--ask", "install cmake"])
    monkeypatch.setattr("aie.assistant.confirm", lambda _prompt: False)
    # Even if knowledge dir does not exist, the package fast-path should succeed and exit 0
    exit_code = main()
    assert exit_code == 0


def test_openai_compatible_provider_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import MagicMock
    from aie.providers import OpenAICompatibleProvider, build_provider

    mock_resp = MagicMock()
    mock_resp.read.return_value = b'{"choices": [{"message": {"content": "Use ip addr"}}]}'
    mock_resp.__enter__.return_value = mock_resp

    monkeypatch.setattr(providers_module.urllib.request, "urlopen", lambda *_, **__: mock_resp)
    provider = OpenAICompatibleProvider("gpt-4o-mini", api_key="sk-test")
    answer = provider.answer("check ip", "some context", "beginner")
    assert answer == "Use ip addr"

    built = build_provider("openai", model="gpt-4o-mini", api_key="sk-test")
    assert isinstance(built, OpenAICompatibleProvider)


def test_openai_compatible_provider_streaming(monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import MagicMock
    from aie.providers import OpenAICompatibleProvider

    lines = [
        b'data: {"choices": [{"delta": {"content": "ls "}}]}\n',
        b'data: {"choices": [{"delta": {"content": "-la"}}]}\n',
        b'data: [DONE]\n',
    ]
    mock_resp = MagicMock()
    mock_resp.__iter__.return_value = iter(lines)
    mock_resp.__enter__.return_value = mock_resp

    monkeypatch.setattr(providers_module.urllib.request, "urlopen", lambda *_, **__: mock_resp)
    provider = OpenAICompatibleProvider("gpt-4o-mini", api_key="sk-test")
    tokens = list(provider.stream_answer("list files", "context", "code"))
    assert tokens == ["ls ", "-la"]


def test_process_with_extra_context(monkeypatch: pytest.MonkeyPatch) -> None:
    from aie.assistant import SimpleModeAssistant
    from aie.providers import ExtractiveProvider

    assistant = SimpleModeAssistant(
        knowledge_dir=str(KNOWLEDGE),
        mode="beginner",
        provider=ExtractiveProvider(),
    )
    result = assistant.process("unknown query without match", extra_context="error: kernel panic")
    assert result is True
    assert assistant.history[-1]["status"] == "answer"


def test_shell_integration_install_and_uninstall(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from aie.assistant import install_shell_integration, uninstall_shell_integration

    fake_bashrc = tmp_path / ".bashrc"
    fake_bashrc.write_text("# existing bashrc content\nexport FOO=1\n", encoding="utf-8")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)

    # Install
    ret = install_shell_integration()
    assert ret == 0
    installed = fake_bashrc.read_text("utf-8")
    assert ">>> AIE SHELL INTEGRATION >>>" in installed
    assert "Alt+i" in installed
    assert "export FOO=1" in installed

    # Idempotent re-install
    ret = install_shell_integration()
    assert ret == 0
    assert installed.count(">>> AIE SHELL INTEGRATION >>>") == 1

    # Uninstall
    ret = uninstall_shell_integration()
    assert ret == 0
    uninstalled = fake_bashrc.read_text("utf-8")
    assert ">>> AIE SHELL INTEGRATION >>>" not in uninstalled
    assert "export FOO=1" in uninstalled


def test_rag_avoids_spurious_matches_for_scripting_queries() -> None:
    rag = LocalRag([KNOWLEDGE])
    assert rag.search("write bash script to change colour") == ()
    assert rag.search("bash script to print hello world in red text") == ()
    # Legitimate queries still resolve accurately
    wifi_results = rag.search("Explain Wi-Fi setup briefly")
    assert wifi_results and wifi_results[0].document == "wifi"
    printer_results = rag.search("how to configure network printer")
    assert printer_results and printer_results[0].document == "printer"


def test_code_mode_prefers_model_fallback() -> None:
    class DummyCodeModel:
        def __init__(self) -> None:
            self.called_with_mode = ""

        def answer(self, question: str, context: str, mode: str) -> str:
            self.called_with_mode = mode
            return "echo 'hello'"

    model = DummyCodeModel()
    assistant = SimpleModeAssistant(str(KNOWLEDGE), mode="code", provider=model)
    assistant.process("bash script with ANSI color codes")
    assert assistant.history[-1]["topic"] == "model"
    assert model.called_with_mode == "code"


