#!/usr/bin/env python3
"""Repeatable local retrieval and slow-diagnostic benchmarks (no model required)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from assistant.rag import LocalRag
from assistant.system_context import SystemContextCollector


def summarize(samples: list[float]) -> dict[str, float | int]:
    values = sorted(samples)
    return {
        "samples": len(values),
        "median_ms": round(values[len(values) // 2], 3),
        "p95_ms": round(values[min(len(values) - 1, int(len(values) * .95))], 3),
        "max_ms": round(values[-1], 3),
    }


def benchmark(documents: int = 1000, queries: int = 100) -> dict[str, object]:
    if documents < 1 or queries < 1:
        raise ValueError("documents and queries must be positive")
    result: dict[str, object] = {"documents": documents, "python": sys.version.split()[0]}
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        for i in range(documents):
            (root / f"device{i}.md").write_text(
                f"# Device{i}\n\nConfigure device{i} with the network settings.\n\n"
                + "Review configuration guide and documentation. " * 40,
                encoding="utf-8",
            )
        start = time.perf_counter()
        rag = LocalRag([root], cache_path=False)
        result["index_build_ms"] = round((time.perf_counter() - start) * 1000, 3)
        samples = []
        for i in range(queries):
            start = time.perf_counter()
            matches = rag.search(f"device{i % documents}")
            if not matches or matches[0].source.name != f"device{i % documents}.md":
                raise AssertionError("Benchmark retrieval returned an incorrect document")
            samples.append((time.perf_counter() - start) * 1000)
        result["retrieval"] = summarize(samples)

    def slow_runner(_argv):
        time.sleep(.04)
        return "ok"

    collector = SystemContextCollector(runner=slow_runner)
    samples = []
    for _ in range(5):
        start = time.perf_counter()
        facts = collector.collect("wifi not working", "network")
        if not all(fact.value == "ok" for fact in facts if fact.name != "operating system"):
            raise AssertionError("A diagnostic failed")
        samples.append((time.perf_counter() - start) * 1000)
    result["five_40ms_diagnostics"] = summarize(samples)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--documents", type=int, default=1000)
    parser.add_argument("--queries", type=int, default=100)
    args = parser.parse_args()
    print(json.dumps(benchmark(args.documents, args.queries), indent=2))


if __name__ == "__main__":
    main()
