"""Synthetic model transport failures, no daemon or model downloads required."""

import io
import json
import urllib.error

import pytest

from aie.providers import OllamaHTTPProvider


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("payload", [{"error": "out of memory"}, [], None, "unexpected"])
def test_ollama_invalid_objects_and_error_frames(monkeypatch, stream, payload):
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **kw: io.BytesIO(json.dumps(payload).encode() + b"\n"))
    provider = OllamaHTTPProvider()
    with pytest.raises(RuntimeError, match="Ollama"):
        if stream:
            list(provider.stream_answer("q", "", "code"))
        else:
            provider.answer("q", "", "code")


def test_ollama_partial_stream_error_is_not_success(monkeypatch):
    body = b'{"response":"partial"}\n{"error":"model crashed"}\n'
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **kw: io.BytesIO(body))
    stream = OllamaHTTPProvider().stream_answer("q", "", "code")
    assert next(stream) == "partial"
    with pytest.raises(RuntimeError, match="model crashed"):
        next(stream)


def test_invalid_complete_json_is_actionable(monkeypatch):
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **kw: io.BytesIO(b"not json"))
    with pytest.raises(RuntimeError, match="invalid JSON"):
        OllamaHTTPProvider().answer("q", "", "code")


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("error", [TimeoutError("slow"), urllib.error.URLError(ConnectionRefusedError("refused"))])
def test_transport_failures_in_both_modes(monkeypatch, stream, error):
    def fail(*args, **kwargs):
        raise error
    monkeypatch.setattr("urllib.request.urlopen", fail)
    provider = OllamaHTTPProvider()
    with pytest.raises(RuntimeError):
        if stream:
            list(provider.stream_answer("q", "", "code"))
        else:
            provider.answer("q", "", "code")


def test_stream_ignores_malformed_lines_and_stops_at_done(monkeypatch):
    body = b'bad json\n\n{"response":"ok","done":true}\n{"response":"ignored"}\n'
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **kw: io.BytesIO(body))
    assert list(OllamaHTTPProvider().stream_answer("q", "", "code")) == ["ok"]
