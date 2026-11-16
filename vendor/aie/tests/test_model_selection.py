"""Unit and regression tests for dynamic model selection and configuration."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch
import pytest

from aie.assistant import SimpleModeAssistant, main
from aie.config import (
    get_config_dir,
    get_config_file,
    load_config,
    save_config,
    get_configured_model,
    set_configured_model,
)
from aie.providers import (
    DEFAULT_MODEL,
    ExtractiveProvider,
    OllamaHTTPProvider,
    list_ollama_models,
)


def test_config_persistence_and_precedence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config_dir = tmp_path / "aie"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv("AIE_MODEL", raising=False)
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)

    # Empty initially
    assert load_config() == {}
    assert get_configured_model() is None

    # Set and read model
    set_configured_model("llama3.2:3b")
    assert get_configured_model() == "llama3.2:3b"
    cfg = load_config()
    assert cfg.get("model") == "llama3.2:3b"

    # Validation
    with pytest.raises(ValueError, match="cannot be empty"):
        set_configured_model("   ")

    # OLLAMA_MODEL fallback when config is empty
    save_config({"model": ""})
    monkeypatch.setenv("OLLAMA_MODEL", "mistral:7b")
    assert get_configured_model() == "mistral:7b"

    # AIE_MODEL env overrides config.json
    save_config({"model": "phi3:mini"})
    monkeypatch.setenv("AIE_MODEL", "deepseek-r1:1.5b")
    assert get_configured_model() == "deepseek-r1:1.5b"


def test_assistant_model_property_and_set_model(tmp_path: Path) -> None:
    provider = OllamaHTTPProvider(model="initial_model")
    assistant = SimpleModeAssistant(str(tmp_path), provider=provider)

    assert assistant.model == "initial_model"

    # Dynamically change model
    assistant.set_model("switched_model:latest")
    assert assistant.model == "switched_model:latest"
    assert provider.model == "switched_model:latest"

    # Empty validation
    with pytest.raises(ValueError, match="cannot be empty"):
        assistant.set_model("")

    # Unsupported provider
    dummy_provider = object()
    assistant._provider = dummy_provider
    assert assistant.model == "unknown"
    with pytest.raises(AttributeError, match="does not support changing models"):
        assistant.set_model("new")


def test_list_ollama_models_success() -> None:
    fake_response = json.dumps({
        "models": [
            {
                "name": "qwen3.5:0.8b",
                "size": 1073741824,
                "details": {
                    "parameter_size": "873M",
                    "quantization_level": "Q8_0",
                    "family": "qwen",
                },
                "modified_at": "2026-09-01T00:00:00Z",
            },
            {
                "name": "llama3.2:3b",
                "size": 2147483648,
                "details": {
                    "parameter_size": "3.2B",
                    "quantization_level": "Q4_K_M",
                    "family": "llama",
                },
                "modified_at": "2026-09-02T00:00:00Z",
            },
        ]
    }).encode("utf-8")

    mock_resp = MagicMock()
    mock_resp.read.return_value = fake_response
    mock_resp.__enter__.return_value = mock_resp

    with patch("urllib.request.urlopen", return_value=mock_resp):
        models = list_ollama_models()
        assert len(models) == 2
        assert models[0]["name"] == "qwen3.5:0.8b"
        assert models[0]["size"] == "1.0 GB"
        assert models[0]["parameter_size"] == "873M"
        assert models[1]["name"] == "llama3.2:3b"
        assert models[1]["size"] == "2.0 GB"


def test_list_ollama_models_offline_or_error() -> None:
    with patch("urllib.request.urlopen", side_effect=OSError("Connection refused")):
        models = list_ollama_models()
        assert models == []


def test_cli_set_model_flag(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr("sys.argv", ["aie", "--set-model", "mistral:7b"])

    exit_code = main()
    assert exit_code == 0

    assert get_configured_model() == "mistral:7b"


def test_cli_list_models_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.argv", ["aie", "--list-models"])
    exit_code = main()
    assert exit_code == 0


def test_choose_model_interactive_selection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from aie.assistant import choose_model_interactive

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    provider = OllamaHTTPProvider(model="qwen3.5:2b")
    assistant = SimpleModeAssistant(knowledge_dir="", provider=provider)

    mock_models = [
        {"name": "qwen3.5:2b", "size": "1.2 GB", "parameter_size": "1.9B"},
        {"name": "llama3.2:3b", "size": "2.0 GB", "parameter_size": "3.2B"},
    ]

    with patch("aie.providers.list_ollama_models", return_value=mock_models):
        with patch("rich.prompt.Prompt.ask", return_value="2"):
            chosen = choose_model_interactive(assistant)

    assert chosen == "llama3.2:3b"
    assert assistant.model == "llama3.2:3b"
    assert get_configured_model() == "llama3.2:3b"


def test_cli_slash_model_direct(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr("sys.argv", ["aie", "/model", "llama3.2:3b"])

    exit_code = main()
    assert exit_code == 0
    assert get_configured_model() == "llama3.2:3b"


def test_is_shell_command_model_commands() -> None:
    from aie.assistant import is_shell_command

    assert is_shell_command("/model") is False
    assert is_shell_command("/models") is False
    assert is_shell_command("/model qwen3.5:2b") is False
    assert is_shell_command(":model") is False
    assert is_shell_command(":models") is False
    assert is_shell_command("model") is False
    assert is_shell_command("models") is False


def test_detect_system_memory_gb() -> None:
    from unittest.mock import mock_open
    from aie.repl import _detect_system_memory_gb

    fake_meminfo = "MemTotal:       16304128 kB\nMemFree:         8123456 kB\n"
    with patch("builtins.open", mock_open(read_data=fake_meminfo)):
        mem = _detect_system_memory_gb()
        assert mem == 15.5

    with patch("builtins.open", side_effect=OSError("No /proc/meminfo")):
        assert _detect_system_memory_gb() is None


