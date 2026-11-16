"""Unit-test the opt-in benchmark without contacting a model server."""

import importlib.util
import io
import json
from pathlib import Path

import pytest

from aie.providers import OllamaHTTPProvider

spec = importlib.util.spec_from_file_location("benchmark_models", Path(__file__).resolve().parents[1] / "scripts/benchmark_models.py")
benchmark = importlib.util.module_from_spec(spec)
spec.loader.exec_module(benchmark)


def test_benchmark_keeps_metrics_and_answer(monkeypatch):
    body = b'{"response":"pwd"}\n{"done":true,"eval_count":2,"eval_duration":100000000,"load_duration":1000000}\n'
    monkeypatch.setattr(benchmark.urllib.request, "urlopen", lambda *a, **kw: io.BytesIO(body))
    result = benchmark.run_case(OllamaHTTPProvider(), benchmark.CASES[0], 96)
    assert result["answer"] == "pwd"
    assert result["tokens_per_second"] == 20
    assert result["load_ms"] == 1
    assert result["ttft_ms"] <= result["total_ms"]
    assert result["heuristic_pass"]
    assert not result["hit_token_limit"]


@pytest.mark.parametrize("body", [b"", b'{"response":"partial"}\n', b'{"error":"OOM"}\n', b'[]\n', b'bad\n'])
def test_benchmark_records_failures(monkeypatch, body):
    monkeypatch.setattr(benchmark.urllib.request, "urlopen", lambda *a, **kw: io.BytesIO(body))
    result = benchmark.run_case(OllamaHTTPProvider(), benchmark.CASES[0], 96)
    assert result["error"]
    assert not result["heuristic_pass"]


def test_benchmark_refuses_remote_server(tmp_path):
    with pytest.raises(SystemExit):
        benchmark.main(["--models", "test", "--host", "https://example.com", "--output", str(tmp_path / "report.json")])
    assert not list(tmp_path.iterdir())


def test_benchmark_never_overwrites_report(tmp_path):
    path = tmp_path / "report.json"
    path.write_text("keep")
    with pytest.raises(FileExistsError):
        benchmark.main(["--models", "test", "--output", str(path)])
    assert path.read_text() == "keep"


@pytest.mark.parametrize("case, answer, expected", [
    (0, "pwd", True), (0, "export $PWD", False), (0, "cd /tmp", False),
    (0, "```bash\npwd\n```", True), (0, "pwd; echo surprise", False),
    (1, "df -h", True), (1, "sudo df -h /", False), (1, "du -h", False),
    (2, "nmcli device wifi list -q", False),
])
def test_quality_checks_reject_keyword_false_positives(case, answer, expected):
    assert benchmark.check_answer(benchmark.CASES[case], answer) is expected


def test_unload_waits_for_runner_to_exit(monkeypatch):
    responses = iter([b'{}', b'{"models":[{"name":"test"}]}', b'{"models":[]}'])
    sleeps = []
    monkeypatch.setattr(benchmark.urllib.request, "urlopen", lambda *a, **kw: io.BytesIO(next(responses)))
    monkeypatch.setattr(benchmark.time, "sleep", sleeps.append)
    benchmark.unload_model("http://localhost:11434", "test", 10)
    assert sleeps == [.2]
