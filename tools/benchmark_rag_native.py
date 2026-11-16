#!/usr/bin/env python3
"""Compare original, optimized Python, Rust, and shared-cache retrieval paths.

Every sample runs in a fresh process, sequentially, in shuffled order. This is
an indexing benchmark with warm filesystem pages, not an OS boot/model test.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import platform
import random
import resource
import statistics
import subprocess
import sys
import tempfile
import time

PROJECT = Path(__file__).resolve().parents[1]
CASES = ("original", "python_uncached", "rust_uncached", "python_cache_miss",
         "rust_cache_miss", "python_cache_hit", "rust_cache_hit")


def summary(values: list[float]) -> dict:
    ordered = sorted(values)
    return {"median": round(statistics.median(values), 4),
            "p95": round(ordered[math.ceil(.95 * len(ordered)) - 1], 4),
            "min": round(ordered[0], 4), "max": round(ordered[-1], 4)}


def worker(case: str, root: Path, cache: Path, queries: int, startup_only: bool) -> dict:
    sys.path.insert(0, str(PROJECT))
    if case == "original":
        spec = importlib.util.spec_from_file_location("rag_before_native", PROJECT / "tools/benchmarks/rag_before_native.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        create = lambda: module.LocalRag([root])
    else:
        from assistant.rag import LocalRag
        backend = case.split("_")[0]
        create = lambda: LocalRag([root], backend=backend, cache_path=False if case.endswith("uncached") else cache)
    start = time.perf_counter()
    rag = create()
    build_ms = (time.perf_counter() - start) * 1000
    loaded = getattr(rag, "loaded_from_cache", False)
    if loaded != case.endswith("cache_hit"):
        raise AssertionError(f"Unexpected cache state for {case}: {loaded}")
    result = {"index_ms": build_ms, "peak_rss_mib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
              "documents": rag.document_count, "chunks": len(rag._chunks), "cache_hit": loaded}
    if startup_only:
        return result
    digest = hashlib.sha256()
    names = sorted({chunk.source.stem for chunk in rag._chunks})
    for workload, texts in (
        ("specific", [names[i % len(names)] for i in range(queries)]),
        ("broad", ["network", "configuration guide", "wifi settings", "printer cups"] * 10),
    ):
        samples = []
        for query in texts:
            start = time.perf_counter()
            matches = rag.search(query)
            samples.append((time.perf_counter() - start) * 1000)
            digest.update(json.dumps([(str(c.source), c.content, c.score) for c in matches],
                                     ensure_ascii=False).encode())
        result[f"{workload}_query_ms"] = summary(samples)
    result["result_sha256"] = digest.hexdigest()
    result["cache_bytes"] = cache.stat().st_size if cache.exists() and case != "original" else 0
    return result


def run_worker(case, root, cache, queries, startup_only=False):
    argv = [sys.executable, str(Path(__file__).resolve()), "--worker", case,
            "--root", str(root), "--cache", str(cache), "--queries", str(queries)]
    if startup_only:
        argv.append("--startup-only")
    start = time.perf_counter()
    completed = subprocess.run(argv, text=True, capture_output=True, check=True)
    wall_ms = (time.perf_counter() - start) * 1000
    data = json.loads(completed.stdout)
    if startup_only:
        data["process_wall_ms"] = wall_ms
    return data


def compare(label, root, cache_dir, repeats, queries):
    print(f"Measuring {label}...", file=sys.stderr, flush=True)
    samples = {case: [] for case in CASES}
    startups = {case: [] for case in CASES}
    shared_cache = cache_dir / "shared.json"
    run_worker("python_cache_miss", root, shared_cache, queries, startup_only=True)
    tasks = [(case, repeat) for repeat in range(repeats) for case in CASES]
    random.Random(42).shuffle(tasks)
    for number, (case, repeat) in enumerate(tasks, 1):
        cache = shared_cache if case.endswith("cache_hit") else cache_dir / f"{case}-{repeat}.json"
        sample = run_worker(case, root, cache, queries)
        samples[case].append(sample)
        # Measure process launch/import/index/exit independently of search work.
        if case.endswith("cache_miss"):
            cache.unlink(missing_ok=True)
        startups[case].append(run_worker(case, root, cache, queries, startup_only=True))
        if number % 14 == 0:
            print(f"  {number}/{len(tasks)} cases complete", file=sys.stderr, flush=True)
    hashes = {s["result_sha256"] for group in samples.values() for s in group}
    if len(hashes) != 1:
        raise AssertionError("Backends returned different documents, scores or ordering")
    aggregate = {}
    for case in CASES:
        group = samples[case]
        aggregate[case] = {"index_ms": summary([s["index_ms"] for s in group]),
                           "process_startup_ms": summary([s["process_wall_ms"] for s in startups[case]]),
                           "peak_rss_mib": summary([s["peak_rss_mib"] for s in group]),
                           "specific_query_median_ms": summary([s["specific_query_ms"]["median"] for s in group]),
                           "broad_query_median_ms": summary([s["broad_query_ms"]["median"] for s in group])}
    return {"documents": group[0]["documents"], "chunks": group[0]["chunks"],
            "results_identical": True, "cache_bytes": shared_cache.stat().st_size,
            "summary": aggregate, "samples": samples, "startup_samples": startups}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--documents", type=int, nargs="+", default=[1000, 10000])
    parser.add_argument("--repeats", type=int, default=7)
    parser.add_argument("--queries", type=int, default=200)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--worker", choices=CASES, help=argparse.SUPPRESS)
    parser.add_argument("--root", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--cache", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--startup-only", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if min([args.repeats, args.queries, *args.documents]) < 1:
        parser.error("Counts must be positive")
    if args.worker:
        print(json.dumps(worker(args.worker, args.root, args.cache, args.queries, args.startup_only)))
        return
    cpu = next((line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                if line.startswith("model name")), platform.processor())
    result = {"python": sys.version, "platform": platform.platform(), "cpu": cpu,
              "native_library_sha256": hashlib.sha256((PROJECT / "assistant/smos_rag_native.abi3.so").read_bytes()).hexdigest(),
              "python_index_source_sha256": hashlib.sha256((PROJECT / "assistant/rag.py").read_bytes()).hexdigest(),
              "repeats": args.repeats, "specific_queries_per_sample": args.queries,
              "method": "Sequential fresh processes in shuffled order; warm OS filesystem cache; release Rust; no model or OS boot measurement",
              "corpora": {}}
    with tempfile.TemporaryDirectory(prefix="smos-rag-bench-") as directory:
        base = Path(directory)
        cases = [("real_os_guides", PROJECT / "knowledge")]
        for count in args.documents:
            root = base / f"guides-{count}"
            root.mkdir()
            for i in range(count):
                (root / f"device{i}.md").write_text(
                    f"# Device{i}\n\nConfigure device{i} with the network settings.\n\n"
                    + "Review configuration guide and documentation. " * 40, encoding="utf-8")
            cases.append((f"synthetic_{count}", root))
        for label, root in cases:
            cache_dir = base / f"cache-{label}"
            cache_dir.mkdir()
            result["corpora"][label] = compare(label, root, cache_dir, args.repeats, args.queries)
            if args.output:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(json.dumps(result, indent=2) + "\n")
    if args.output:
        print(json.dumps({"output": str(args.output), "corpora": {
            label: {"documents": data["documents"], "results_identical": data["results_identical"],
                    "summary": {case: {"index_ms": s["index_ms"]["median"],
                                       "process_startup_ms": s["process_startup_ms"]["median"],
                                       "peak_rss_mib": s["peak_rss_mib"]["median"]}
                                for case, s in data["summary"].items()}}
            for label, data in result["corpora"].items()
        }}, indent=2))
    else:
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
