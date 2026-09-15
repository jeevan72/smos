from pathlib import Path

import pytest

from aie import providers as providers_module
from aie.assistant import (
    COMMON_APPS,
    PageTree,
    SimpleModeAssistant,
    _extract_package_target,
    _lookup_unsupported_app,
    _resolve_package_name,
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


def test_is_shell_command_vs_prompt() -> None:
    from aie.assistant import is_shell_command
    # Shell commands
    assert is_shell_command("record -p") is True
    assert is_shell_command("s") is True
    assert is_shell_command("ls -la") is True
    assert is_shell_command("export FOO=bar") is True
    assert is_shell_command("pwd") is True
    assert is_shell_command("cd ..") is True
    assert is_shell_command("arecord -f cd test.wav") is True
    assert is_shell_command("cat file.txt | grep foo") is True
    assert is_shell_command("!echo hi") is True
    assert is_shell_command("$ ls") is True

    # Prompts / Questions
    assert is_shell_command("how install chrome") is False
    assert is_shell_command("how to screen record in ubuntu command") is False
    assert is_shell_command("what is mandb") is False
    assert is_shell_command("explain chrome") is False
    assert is_shell_command("why is my internet slow") is False
    assert is_shell_command("topics") is False
    assert is_shell_command("quit") is False
    assert is_shell_command("wifi") is False
    assert is_shell_command("install cmake") is False  # package plan handled separately
    assert is_shell_command("make a simple web page using html") is False
    assert is_shell_command("write a python script to download files") is False
    assert is_shell_command("create a new file") is False
    assert is_shell_command("build a calculator in c") is False
    assert is_shell_command("test if port 80 is open") is False
    assert is_shell_command("make clean") is True
    assert is_shell_command("make -j4") is True
    assert is_shell_command("test -f /etc/passwd") is True


def test_how_install_chrome_answers_without_blocking() -> None:
    assistant = SimpleModeAssistant(str(KNOWLEDGE), provider=ExtractiveProvider())
    result = assistant.process("how install chrome")
    assert result is True
    assert len(assistant.history) >= 1
    last_turn = assistant.history[-1]
    assert last_turn["status"] == "answer"
    assert last_turn["topic"] == "software"
    assert "software.md" in str(last_turn.get("rag_sources", []))


def test_make_prompt_reaches_model_fallback() -> None:
    class Model:
        def answer(self, question: str, context: str, mode: str) -> str:
            return "<!DOCTYPE html><html><body><h1>Hello</h1></body></html>"

    assistant = SimpleModeAssistant(str(KNOWLEDGE), provider=Model(), stream=False)
    result = assistant.process("make a simple web page using html")
    assert result is True
    assert assistant.history[-1]["status"] == "answer"
    assert assistant.history[-1]["topic"] == "model"



def test_format_prompt_readline_safe(monkeypatch: pytest.MonkeyPatch) -> None:
    from aie.assistant import format_prompt, format_continuation_prompt, setup_readline_history
    import sys

    # Under TTY, all ANSI escapes must be wrapped in \001 and \002 so backspace doesn't delete the prompt
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    monkeypatch.delenv("TERM", raising=False)
    p = format_prompt("~")
    assert "\001\033[1;36m\002[aie]" in p
    assert "\001\033[0m\002" in p
    assert "\001\033[1;34m\002~" in p
    assert p.endswith(" > ")

    cont = format_continuation_prompt()
    assert "\001\033[2m\002... \001\033[0m\002" == cont

    # Under dumb terminal, non-ANSI plain text is returned
    monkeypatch.setenv("TERM", "dumb")
    p_dumb = format_prompt("~/docs")
    assert p_dumb == "[aie] ~/docs > "
    assert format_continuation_prompt() == "... "

    # Verify readline bindings
    setup_readline_history()


def test_resolve_package_name_common_apps() -> None:
    """COMMON_APPS alias map resolves popular app names to package names."""
    assert _resolve_package_name("chrome") == "google-chrome-stable"
    assert _resolve_package_name("libreoffice") == "libreoffice"
    assert _resolve_package_name("vs code") == "code"
    assert _resolve_package_name("vscode") == "code"
    assert _resolve_package_name("visual studio code") == "code"
    assert _resolve_package_name("obs studio") == "obs-studio"
    assert _resolve_package_name("google chrome") == "google-chrome-stable"
    assert _resolve_package_name("libre office") == "libreoffice"
    assert _resolve_package_name("build essential") == "build-essential"
    assert _resolve_package_name("gnome tweaks") == "gnome-tweaks"
    assert _resolve_package_name("midnight commander") == "mc"


def test_resolve_package_name_returns_none_for_unknown() -> None:
    assert _resolve_package_name("super editor pro") is None
    assert _resolve_package_name("nonexistent app") is None


def test_package_plan_multi_word_via_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    """Multi-word package names are resolved through COMMON_APPS."""
    monkeypatch.setattr("aie.assistant.shutil.which", lambda command: None)
    plan = package_plan("install libre office")
    assert plan is not None
    assert plan.package == "libreoffice"
    assert plan.action == "install"
    assert plan.argv == ("sudo", "apt", "install", "libreoffice")


def test_package_plan_multi_word_vs_code(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("aie.assistant.shutil.which", lambda command: None)
    plan = package_plan("install vs code")
    assert plan is not None
    assert plan.package == "code"
    assert plan.argv == ("sudo", "apt", "install", "code")


def test_package_plan_multi_word_unknown_returns_none(monkeypatch: pytest.MonkeyPatch) -> None:
    """Multi-word names not in COMMON_APPS return None (don't guess)."""
    monkeypatch.setattr("aie.assistant.shutil.which", lambda command: None)
    assert package_plan("install super editor pro") is None


def test_package_plan_single_word_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    """Single-word aliases still work through COMMON_APPS."""
    monkeypatch.setattr("aie.assistant.shutil.which", lambda command: None)
    plan = package_plan("install chrome")
    assert plan is not None
    assert plan.package == "google-chrome-stable"


def test_is_shell_command_multi_word_install(monkeypatch: pytest.MonkeyPatch) -> None:
    """'install libre office' and 'can u install ms word' should NOT be treated as shell commands."""
    from aie.assistant import is_shell_command
    assert is_shell_command("install libre office") is False
    assert is_shell_command("remove some package") is False
    assert is_shell_command("can u install ms word") is False
    assert is_shell_command("can you install word") is False


def test_lookup_unsupported_app() -> None:
    """Unsupported apps (MS Word, Photoshop, etc.) are recognized with alternatives."""
    app = _lookup_unsupported_app("ms word")
    assert app is not None
    assert app["name"] == "Microsoft Word"
    assert any("LibreOffice" in alt[0] for alt in app["alternatives"])

    assert _lookup_unsupported_app("word") is not None
    assert _lookup_unsupported_app("photoshop")["name"] == "Adobe Photoshop"
    assert _lookup_unsupported_app("excel")["name"] == "Microsoft Excel"
    assert _lookup_unsupported_app("itunes")["name"] == "Apple iTunes"
    assert _lookup_unsupported_app("autocad")["name"] == "Autodesk AutoCAD"
    assert _lookup_unsupported_app("fl studio")["name"] == "FL Studio (FruityLoops)"
    assert _lookup_unsupported_app("ms paint")["name"] == "Microsoft Paint (MS Paint)"
    assert _lookup_unsupported_app("winrar")["name"] == "WinRAR"
    assert _lookup_unsupported_app("ccleaner")["name"] == "CCleaner"
    assert _lookup_unsupported_app("utorrent")["name"] == "uTorrent / BitTorrent"
    assert _lookup_unsupported_app("after effects")["name"] == "Adobe After Effects"
    assert _lookup_unsupported_app("garageband")["name"] == "Apple GarageBand"
    assert _lookup_unsupported_app("visio")["name"] == "Microsoft Visio"
    assert _lookup_unsupported_app("unknown_app_xyz") is None


def test_extract_package_target() -> None:
    assert _extract_package_target("can u install ms word") == ("install", "ms word")
    assert _extract_package_target("can you install cmake for me") == ("install", "cmake")
    assert _extract_package_target("install libre office") == ("install", "libre office")
    assert _extract_package_target("sudo apt remove vim") == ("remove", "vim")


def test_unsupported_app_explains_and_does_not_block() -> None:
    """Asking for MS Word or Photoshop explains it is unsupported without ugly errors."""
    assistant = SimpleModeAssistant(str(KNOWLEDGE), provider=ExtractiveProvider(), action_confirm_fn=lambda _: False)
    result = assistant.process("can u install ms word")
    assert result is True
    assert len(assistant.history) >= 1
    last_turn = assistant.history[-1]
    assert last_turn["status"] == "package_request_needs_clarification"
    assert last_turn.get("unsupported_app") == "Microsoft Word"

    result = assistant.process("install photoshop")
    assert result is True
    last_turn = assistant.history[-1]
    assert last_turn["status"] == "package_request_needs_clarification"
    assert last_turn.get("unsupported_app") == "Adobe Photoshop"

    result = assistant.process("can u install winrar")
    assert result is True
    last_turn = assistant.history[-1]
    assert last_turn["status"] == "package_request_needs_clarification"
    assert last_turn.get("unsupported_app") == "WinRAR"


def test_creation_or_code_request_detection() -> None:
    from aie.assistant import _is_creation_or_code_request

    assert _is_creation_or_code_request("make a simple web page using html") is True
    assert _is_creation_or_code_request("write a python script to download files") is True
    assert _is_creation_or_code_request("create a bash script for backup") is True
    assert _is_creation_or_code_request("build a react counter") is True
    assert _is_creation_or_code_request("generate a basic html template") is True
    assert _is_creation_or_code_request("how do I use grep") is False
    assert _is_creation_or_code_request("tar extract archive") is False
    assert _is_creation_or_code_request("what is neofetch") is False


def test_kb_result_relevance() -> None:
    from aie.assistant import _is_kb_result_relevant

    assert _is_kb_result_relevant("tar extract archive", "tar (1)") is True
    assert _is_kb_result_relevant("git commit amend", "git-commit (1)") is True
    assert _is_kb_result_relevant("how to use curl", "curl (1)") is True
    assert _is_kb_result_relevant("what is neofetch", "nala-install (8)") is False
    assert _is_kb_result_relevant("make a simple web page using html", "lwptut (3pm)") is False
    assert _is_kb_result_relevant("make a simple web page using html", "Mail::Mailer (3pm)") is False
    assert _is_kb_result_relevant("how do I search for text in files", "zenity (1)") is False


def test_creation_query_routes_directly_to_model_provider() -> None:
    class MockModelProvider:
        def __init__(self) -> None:
            self.model = "mock-model"
            self.last_question = ""

        def answer(self, question: str, context: str, mode: str, history=None) -> str:
            self.last_question = question
            return "<!DOCTYPE html><html><body><h1>Hello</h1></body></html>"

        def stream_answer(self, question: str, context: str, mode: str, history=None):
            self.last_question = question
            yield "<!DOCTYPE html><html><body><h1>Hello</h1></body></html>"

    provider = MockModelProvider()
    assistant = SimpleModeAssistant(
        str(KNOWLEDGE),
        mode="beginner",
        provider=provider,
    )
    result = assistant.process("make a simple web page using html")
    assert result is True
    last_turn = assistant.history[-1]
    assert last_turn["status"] == "answer"
    assert last_turn["topic"] == "model"
    assert provider.last_question == "make a simple web page using html"



