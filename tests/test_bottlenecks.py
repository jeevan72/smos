"""Ensure hot-path optimizations remove work without changing retrieval results."""

import json
import time
from pathlib import Path

import pytest
from rich.console import Console

from aie import assistant, rag as rag_module
from aie.rag import LocalRag, RagChunk, tokenize

KNOWLEDGE = Path(__file__).resolve().parents[1] / "src/aie/knowledge"


def reference_search(rag, query, limit=3):
    """Original full-scan scoring, kept here as a ranking equivalence oracle."""
    query_tokens = tokenize(query)
    vector = rag._vector(query_tokens)
    query_set = set(query_tokens)
    ranked = []
    for chunk in rag._chunks:
        tokens = tokenize(chunk.content)
        common = query_set & set(tokens)
        stems = set(tokenize(chunk.source.stem))
        if not common or (len(query_tokens) >= 3 and len(common) < 2 and not query_set & stems):
            continue
        chunk_vector = rag._vector(tokens)
        score = sum(vector.get(token, 0) * chunk_vector.get(token, 0) for token in vector)
        if query_set & stems:
            score += .2 * len(query_set & stems)
        if score > 0:
            ranked.append(RagChunk(chunk.document, chunk.source, chunk.content, round(score, 4)))
    ordered = sorted(ranked, key=lambda item: (-item.score, str(item.source)))
    cutoff = max(.20, ordered[0].score * .35) if ordered else .20
    return tuple(item for item in ordered if item.score >= cutoff)[:limit]


@pytest.mark.parametrize("query", ["wifi", "wifi wifi wifi", "network wifi connection", "permissions chmod file",
    "software package installation", "print printer cups", "terminal shortcuts", "", "the and", "unknown98765"])
@pytest.mark.parametrize("cached", [False, True])
def test_indexed_rag_preserves_scores_and_order(tmp_path, query, cached):
    path = tmp_path / "cache.json"
    rag = LocalRag(KNOWLEDGE, cache_path=path)
    if cached:
        rag = LocalRag(KNOWLEDGE, cache_path=path)
        assert rag.loaded_from_cache
    assert rag.search(query) == reference_search(rag, query)


def test_queries_never_retokenize_documents(monkeypatch, tmp_path):
    rag = LocalRag(KNOWLEDGE, cache_path=tmp_path / "cache.json")
    calls = []
    original = rag_module.tokenize

    def track(text):
        calls.append(text)
        return original(text)

    monkeypatch.setattr(rag_module, "tokenize", track)
    for query in ("wifi", "printer", "nonexistent"):
        rag.search(query)
    assert calls == ["wifi", "printer", "nonexistent"]
    assert rag.search("wifi", limit=-1) == ()


def test_stale_tokenizer_cache_is_rebuilt(tmp_path):
    path = tmp_path / "cache.json"
    LocalRag(KNOWLEDGE, cache_path=path)
    data = json.loads(path.read_text())
    del data["version"]
    data["idf"] = {}
    path.write_text(json.dumps(data))
    rag = LocalRag(KNOWLEDGE, cache_path=path)
    assert not rag.loaded_from_cache
    assert rag.search("wifi")


@pytest.mark.parametrize("approve", ["y", "n"])
def test_typo_scan_runs_once_per_turn(monkeypatch, tmp_path, approve):
    calls = []
    scan = assistant._correction_spans

    def track(text):
        calls.append(text)
        return scan(text)

    monkeypatch.setattr(assistant, "_correction_spans", track)
    monkeypatch.setattr(assistant, "console", Console(quiet=True))
    engine = assistant.SimpleModeAssistant(str(KNOWLEDGE), confirm_fn=lambda _: approve,
        action_confirm_fn=lambda _: False)
    engine.process("instal cmake")
    assert calls == ["instal cmake"]
    assert engine.history[-1]["correction_accepted"] == (approve == "y")


def test_duplicate_package_search_not_repeated(monkeypatch):
    calls = []
    monkeypatch.setattr(assistant, "console", Console(quiet=True))
    monkeypatch.setattr(assistant, "package_plan", lambda _: None)
    monkeypatch.setattr(assistant, "_resolve_package_name", lambda _: None)
    monkeypatch.setattr(assistant, "_apt_search_package", lambda query: calls.append(query))
    engine = assistant.SimpleModeAssistant("", confirm_fn=lambda _: "n")
    engine.process("install zzzzqqqq")
    assert calls == ["zzzzqqqq"]
    calls.clear()
    engine.process("install zzzz qqqq")
    assert calls == ["zzzzqqqq", "zzzz qqqq"]


def test_indexed_rag_p95_budget(tmp_path):
    rag = LocalRag(KNOWLEDGE, cache_path=tmp_path / "cache.json")
    durations = []
    for i in range(200):
        start = time.perf_counter()
        assert rag.search(("wifi", "printer", "file permissions")[i % 3])
        durations.append((time.perf_counter() - start) * 1000)
    assert sorted(durations)[189] < .5, "Indexed core RAG search exceeded 0.5 ms p95"
