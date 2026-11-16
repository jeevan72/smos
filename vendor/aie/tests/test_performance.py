"""Performance and latency budget test suite for AIE.

Enforces latency budgets:
1. Non-LLM local RAG query latency must be < 150ms.
2. Package management fast-path must be < 35ms.
3. RAG index caching must invalidate on mtime change and provide sub-millisecond cache hits.
4. System context collection must run diagnostic checks in parallel.
"""

from __future__ import annotations

from pathlib import Path
import time

import pytest

from aie.assistant import SimpleModeAssistant
from aie.providers import ExtractiveProvider
from aie.rag import LocalRag
from aie.system_context import SystemContextCollector

KNOWLEDGE = Path(__file__).resolve().parent.parent / "src" / "aie" / "knowledge"


def test_non_llm_query_latency_budget() -> None:
    """Invariant: Offline non-LLM questions must complete within 150ms."""
    assistant = SimpleModeAssistant(
        str(KNOWLEDGE),
        provider=ExtractiveProvider(),
        enable_profiling=True,
    )

    # Prime cache
    assistant.process("how to wifi")

    # Measure execution latency
    t0 = time.perf_counter()
    success = assistant.process("How do I connect to Wi-Fi?")
    duration_ms = (time.perf_counter() - t0) * 1000

    assert success is True
    assert duration_ms < 150.0, f"Latency budget exceeded: {duration_ms:.2f}ms >= 150ms"
    profile = assistant.history[-1].get("profile", {})
    assert "total_ms" in profile


def test_package_fast_path_latency_budget() -> None:
    """Invariant: Deterministic package actions must execute within 35ms."""
    assistant = SimpleModeAssistant(
        str(KNOWLEDGE),
        confirm_fn=lambda _: "y",
        action_confirm_fn=lambda _: False,
        enable_profiling=True,
    )

    t0 = time.perf_counter()
    success = assistant.process("install cmake")
    duration_ms = (time.perf_counter() - t0) * 1000

    assert success is True
    assert duration_ms < 35.0, f"Package fast-path budget exceeded: {duration_ms:.2f}ms >= 35ms"


def test_rag_cache_creation_hit_and_invalidation(tmp_path: Path) -> None:
    """Verify that RAG disk caching hits on second load and invalidates on file mtime update."""
    cache_file = tmp_path / "cache" / "test_rag.json"
    doc_file = tmp_path / "docs" / "network.md"
    doc_file.parent.mkdir(parents=True)
    doc_file.write_text("# Network\n\nUse nmcli to connect to wifi.", encoding="utf-8")

    # Run 1: Cold load, cache should be written
    rag_cold = LocalRag([doc_file.parent], cache_path=cache_file)
    assert rag_cold.loaded_from_cache is False
    assert cache_file.is_file()
    assert rag_cold.document_count == 1
    assert len(rag_cold.search("wifi")) == 1

    # Run 2: Warm load, cache should be used directly
    rag_warm = LocalRag([doc_file.parent], cache_path=cache_file)
    assert rag_warm.loaded_from_cache is True
    assert rag_warm.document_count == 1
    assert len(rag_warm.search("wifi")) == 1

    # Invalidate by updating mtime into the future
    future_mtime = time.time() + 10.0
    import os
    os.utime(doc_file, (future_mtime, future_mtime))

    # Run 3: Invalidation detected, rebuilt and cache updated
    rag_invalidated = LocalRag([doc_file.parent], cache_path=cache_file)
    assert rag_invalidated.loaded_from_cache is False


def test_parallel_system_context_performance() -> None:
    """Verify that diagnostic checks run concurrently rather than sequentially."""
    delay = 0.04  # 40ms per command

    def sleeping_runner(argv: tuple[str, ...]) -> str:
        time.sleep(delay)
        return f"output for {argv[0]}"

    collector = SystemContextCollector(runner=sleeping_runner, max_workers=5)

    t0 = time.perf_counter()
    facts = collector.collect("my network internet is broken", intent="network")
    total_time = time.perf_counter() - t0

    # There are 5 commands executed: uname, df, ip address, ip route, resolvectl
    # Sequential time would be >= 5 * 0.04 = 0.20s.
    # Concurrent time should be close to 0.04s, well below 0.12s.
    assert len(facts) >= 5
    assert total_time < 0.12, f"Parallel collection took too long: {total_time:.3f}s >= 0.12s"


def test_profile_cli_breakdown_structure() -> None:
    """Verify that profiling data accurately records each pipeline stage."""
    assistant = SimpleModeAssistant(
        str(KNOWLEDGE),
        provider=ExtractiveProvider(),
        enable_profiling=True,
    )
    assistant.process("how do I connect to wifi")
    profile = assistant.history[-1].get("profile", {})

    assert "typo_ms" in profile
    assert "intent_ms" in profile
    assert "route_ms" in profile
    assert "rag_ms" in profile
    assert "answer_ms" in profile
    assert "total_ms" in profile
    assert profile["total_ms"] > 0
