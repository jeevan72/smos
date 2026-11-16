"""Regression checks for retrieval work, lazy startup, and slow diagnostics."""

from pathlib import Path
from threading import Barrier

import pytest

from . import rag as rag_module
from .assistant import SimpleModeAssistant
from .providers import ExtractiveProvider
from .rag import LocalRag, RagChunk, tokenize
from .system_context import SystemContextCollector

KNOWLEDGE = Path(__file__).resolve().parents[1] / "knowledge"


def full_scan(rag: LocalRag, query: str, limit: int) -> tuple[RagChunk, ...]:
    """Original scorer, as an oracle for scores and stable ordering."""
    tokens = tokenize(query)
    vector = rag._vector(tokens)
    if limit <= 0 or not vector:
        return ()
    ranked = []
    for chunk in rag._chunks:
        values = rag._vector(tokenize(chunk.content))
        score = sum(vector.get(token, 0) * values.get(token, 0) for token in vector)
        score += .2 * len(set(tokens) & set(tokenize(chunk.source.stem)))
        if score > 0:
            if "learned" in str(chunk.source).lower():
                score += .35
            ranked.append(RagChunk(chunk.document, chunk.source, chunk.content, round(score, 4)))
    ordered = sorted(ranked, key=lambda chunk: (-chunk.score, str(chunk.source)))
    cutoff = max(.08, ordered[0].score * .35) if ordered else .08
    return tuple(chunk for chunk in ordered if chunk.score >= cutoff)[:limit]


@pytest.mark.parametrize("query", ["wifi", "wifi wifi", "printer cups", "file permissions", "What is Qwen?", "", "zzzzunknown"])
@pytest.mark.parametrize("limit", [1, 3, 0, -1])
def test_index_preserves_search_results(query: str, limit: int) -> None:
    rag = LocalRag([KNOWLEDGE])
    assert rag.search(query, limit) == full_scan(rag, query, limit)


def test_filename_only_matches_and_learning_survive_reload(tmp_path: Path) -> None:
    (tmp_path / "wifi.md").write_text("radio settings", encoding="utf-8")
    (tmp_path / "network.md").write_text("wifi connection configuration radio storage printer settings keyboard display backup", encoding="utf-8")
    learned = tmp_path / "learned"
    learned.mkdir()
    rag = LocalRag([tmp_path])
    assert rag.search("wifi", 5) == full_scan(rag, "wifi", 5)
    assert any(chunk.source.name == "wifi.md" for chunk in rag.search("wifi", 5))
    (learned / "radio.md").write_text("wifi radio solution", encoding="utf-8")
    rag.reload()
    assert rag.search("wifi", 5) == full_scan(rag, "wifi", 5)
    assert any("Learned" in chunk.document for chunk in rag.search("wifi", 5))


def test_queries_do_not_reprocess_document_text(tmp_path: Path, monkeypatch) -> None:
    for i in range(100):
        (tmp_path / f"device{i}.md").write_text(f"device{i} network instructions", encoding="utf-8")
    rag = LocalRag([tmp_path])
    calls = []
    original = rag_module.tokenize
    monkeypatch.setattr(rag_module, "tokenize", lambda text: calls.append(text) or original(text))
    assert rag.search("device42")[0].source.name == "device42.md"
    assert rag.search("unknown987654") == ()
    assert calls == ["device42", "unknown987654"]


def test_social_and_package_turns_do_not_load_rag(tmp_path: Path) -> None:
    assistant = SimpleModeAssistant(str(KNOWLEDGE), provider=ExtractiveProvider(),
        action_confirm_fn=lambda _: False, learned_dir=tmp_path / "learned")
    assert assistant._rag is None
    assistant.process("hello")
    assistant.process("install cmake")
    assert assistant._rag is None
    assert not assistant.learned_dir.exists()
    assistant.process("How do I connect to Wi-Fi?")
    assert assistant._rag is not None


def test_learning_refreshes_an_existing_index(tmp_path: Path) -> None:
    assistant = SimpleModeAssistant(str(KNOWLEDGE), provider=ExtractiveProvider(), learned_dir=tmp_path / "learned")
    rag = assistant.rag
    assert rag.search("widget9876") == ()
    assistant.learn("widget9876: use the local widget settings")
    assert assistant.rag is rag
    assert rag.search("widget9876")


def test_diagnostics_run_concurrently_and_preserve_order() -> None:
    barrier = Barrier(5, timeout=3)

    def runner(argv):
        barrier.wait()
        return argv[0]

    facts = SystemContextCollector(runner=runner).collect("wifi not working", "network")
    assert [fact.name for fact in facts if fact.name != "operating system"] == [
        "kernel", "disk usage", "network addresses", "network routes", "DNS status",
    ]
    assert all(fact.value != "unavailable" for fact in facts)


def test_targeted_diagnostics_skip_unrequested_commands() -> None:
    calls = []
    collector = SystemContextCollector(runner=lambda argv: calls.append(argv) or "ok")
    facts = collector.collect("service failed", "general", fact_names=frozenset({"failed services"}))
    assert calls == [("systemctl", "--failed", "--no-pager")]
    assert [fact.name for fact in facts] == ["failed services"]


def test_diagnostic_failure_does_not_discard_other_facts() -> None:
    def runner(argv):
        if argv[0] == "df":
            raise OSError("unavailable")
        return "ok"

    facts = SystemContextCollector(runner=runner).collect("status", "general")
    assert facts[0].value == "ok"
    assert facts[1].value == "unavailable"


def test_invalid_worker_limit_is_rejected() -> None:
    with pytest.raises(ValueError, match="positive"):
        SystemContextCollector(max_workers=0)
