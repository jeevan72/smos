#!/usr/bin/env python3
"""Offline working-tree audit. Writes only to a new result directory and temp files.

No installs, downloads, model generation, compositor changes, or generated commands.
Each subprocess has a deadline; failures remain visible in logs and JSON.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import importlib.util
import json
import math
import os
from pathlib import Path
import platform
import resource
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def distribution(samples):
    ordered = sorted(samples)
    return {"n": len(samples), "median_ms": statistics.median(samples),
            "p95_ms": ordered[math.ceil(.95 * len(samples)) - 1],
            "max_ms": max(samples), "serial_ops_per_second": len(samples) * 1000 / sum(samples),
            "samples_ms": samples}


def fingerprints():
    paths = []
    for folder in ("assistant", "onboarding", "native", "crates", "knowledge", "tools", "vendor/aie/src", "vendor/aie/tests"):
        paths.extend(p for p in (ROOT / folder).rglob("*") if p.is_file()
                     and p.suffix in {".py", ".rs", ".cpp", ".toml", ".md", ".json", ".so"}
                     and (folder != "tools" or p.suffix == ".py")
                     and "target" not in p.parts and "__pycache__" not in p.parts)
    paths.extend(ROOT.glob("*.sh"))
    paths.extend([ROOT / "aie", ROOT / "simplemode-mcp"])
    paths.extend(ROOT.glob("requirements*.txt"))
    paths.extend((ROOT / "tests").glob("*.sh"))
    paths.extend((ROOT / "tests").glob("*.py"))
    paths.extend((ROOT / "vendor/aie/scripts").glob("*.py"))
    paths.append(ROOT / "training/rag_relevance.json")
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}


def worker():
    from assistant.intents import classify_request
    from assistant.safety import evaluate_argv
    from assistant.rag import LocalRag
    from assistant.system_context import SystemContextCollector
    from onboarding.profile import Profile, save_profile, load_profile
    result = {"kind": "real CPU; synthetic inputs; no generative model", "retrieval": {}}
    with tempfile.TemporaryDirectory(prefix="smos-audit-worker-") as directory:
        base = Path(directory)
        for count in (100, 1000):
            root = base / str(count)
            root.mkdir()
            for i in range(count):
                (root / f"device{i}.md").write_text(f"# Device{i}\n\nConfigure device{i} network settings.\n\n" + "Review configuration guide. " * 40)
            backends = ["python"] + (["rust"] if LocalRag._native_module() else [])
            for backend in backends:
                start = time.perf_counter()
                rag = LocalRag([root], backend=backend, cache_path=False)
                build = (time.perf_counter() - start) * 1000
                # One untimed warmup; exact filename oracle, not semantic relevance.
                rag.search("device0")
                samples, correct = [], 0
                for i in range(200):
                    target = i % count
                    start = time.perf_counter()
                    matches = rag.search(f"device{target}")
                    samples.append((time.perf_counter() - start) * 1000)
                    correct += bool(matches and matches[0].source.name == f"device{target}.md")
                result["retrieval"][f"{backend}_{count}"] = {"actual_backend": rag.backend,
                    "documents": rag.document_count, "chunks": len(rag._chunks), "index_ms": build,
                    "top1_correct": correct, "total": 200, **distribution(samples)}
        for name, call in (
            ("intent_route", lambda: classify_request("can you install cmake")),
            ("safety_gate", lambda: evaluate_argv(("nmcli", "device", "wifi", "list"))),
        ):
            samples = []
            for _ in range(1000):
                start = time.perf_counter()
                call()
                samples.append((time.perf_counter() - start) * 1000)
            result[name] = distribution(samples)
        samples = []
        for _ in range(20):
            start = time.perf_counter()
            save_profile(Profile("beginner", "linux"), home=base)
            assert load_profile(home=base).user_type == "beginner"
            samples.append((time.perf_counter() - start) * 1000)
        result["profile_write_read"] = distribution(samples)
    collector = SystemContextCollector()
    start = time.perf_counter()
    facts = collector.collect("system status", "general")
    result["real_read_only_diagnostics"] = {"ms": (time.perf_counter() - start) * 1000,
        "facts": [{"name": f.name, "unavailable": f.value == "unavailable"} for f in facts],
        "note": "Real uname/df/os-release; raw system outputs deliberately omitted"}
    result["process_peak_rss_mib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    result["memory_scope"] = "Linux process high-water RSS over all worker workloads, not per subsystem; excludes children/GPU"
    print(json.dumps(result, indent=2))


def ocr_worker():
    from PIL import Image, ImageDraw, ImageFont
    from assistant import ocr
    with tempfile.TemporaryDirectory(prefix="smos-ocr-audit-") as directory:
        image = Image.new("RGB", (800, 150), "white")
        ImageDraw.Draw(image).text((25, 35), "SIMPLEMODE 42", fill="black", font=ImageFont.load_default(size=48))
        path = Path(directory) / "fixture.png"
        image.save(path)
        samples, answers = [], []
        for _ in range(3):
            start = time.perf_counter()
            answers.append(ocr.extract_text(path, psm=6))
            samples.append((time.perf_counter() - start) * 1000)
        result = {"kind": "real local Tesseract, synthetic clean image; no scan/photo quality claim",
                  "adapter": "pytesseract" if ocr.pytesseract is not None else "system CLI",
                  "expected": "SIMPLEMODE 42", "answers": answers,
                  "correct": sum(answer.strip() == "SIMPLEMODE 42" for answer in answers),
                  **distribution(samples)}
        print(json.dumps(result, indent=2))
        return int(result["correct"] != 3)


def cli_worker():
    results = {}
    for query in ("How do I connect to Wi-Fi?", "How do I change display orientation?", "How do I extract text with OCR?"):
        samples, checks = [], []
        for _ in range(3):
            start = time.perf_counter()
            completed = subprocess.run([sys.executable, str(ROOT / "assistant/assistant.py"),
                "--knowledge", str(ROOT / "knowledge"), "--provider", "offline", "--ask", query],
                capture_output=True, text=True, timeout=20, check=False)
            samples.append((time.perf_counter() - start) * 1000)
            checks.append({"exit_code": completed.returncode, "nonempty": bool(completed.stdout.strip()),
                           "stderr": completed.stderr, "output_sha256": hashlib.sha256(completed.stdout.encode()).hexdigest()})
        results[query] = {**distribution(samples), "checks": checks}
    print(json.dumps({"kind": "real fresh CLI processes, offline extractive provider, warm OS caches; no factuality claim",
                      "queries": results}, indent=2))
    return int(any(c["exit_code"] != 0 or not c["nonempty"] for r in results.values() for c in r["checks"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--ocr-worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--cli-worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--ocr-python", help="Explicit alternate Python with Pillow for the optional OCR fixture")
    args = parser.parse_args()
    if args.worker:
        worker()
        return 0
    if args.ocr_worker:
        return ocr_worker()
    if args.cli_worker:
        return cli_worker()
    if args.output is None:
        parser.error("--output NEW_DIRECTORY is required")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    before = fingerprints()
    report = {"schema": 1, "started_utc": datetime.now(timezone.utc).isoformat(),
        "label": "working-tree snapshot, not a pristine baseline", "python": sys.version,
        "executable": sys.executable, "platform": platform.platform(), "cpu_count": os.cpu_count(),
        "cpu": next((s.split(':', 1)[1].strip() for s in Path('/proc/cpuinfo').read_text().splitlines() if s.startswith('model name')), "unknown"),
        "source_sha256_before": before, "commands": [], "packages": {}, "unmeasured": {}}
    for package in ("pytest", "rich", "rapidfuzz", "mcp", "haystack-ai", "fastembed", "pytesseract", "Pillow"):
        try:
            report["packages"][package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            report["packages"][package] = None

    def save():
        (output / "audit.json").write_text(json.dumps(report, indent=2) + "\n")

    with tempfile.TemporaryDirectory(prefix="smos-audit-") as temporary:
        env = dict(os.environ, XDG_CACHE_HOME=temporary + "/cache", CARGO_TARGET_DIR=temporary + "/target",
                   PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=str(ROOT / "vendor/aie/src") + os.pathsep + str(ROOT))
        env.update(SIMPLEMODE_RAG_BACKEND="auto", SIMPLEMODE_RETRIEVAL="lexical")
        env.pop("SIMPLEMODE_RAG_POLICY", None)
        report["benchmark_configuration"] = {"rag_backend": "auto", "retrieval": "lexical",
            "learned_policy": "unset", "cache": "fresh temporary XDG_CACHE_HOME per audit, shared within run",
            "native_artifact": "pre-existing binary; build check separate; no artifact rebuild"}

        def run(name, argv, timeout=120, cwd=ROOT):
            start = time.perf_counter()
            entry = {"name": name, "argv": list(map(str, argv)), "cwd": str(cwd), "timeout_s": timeout,
                     "started_utc": datetime.now(timezone.utc).isoformat(), "log": name + ".log"}
            print(f"Running {name}", flush=True)
            with (output / entry["log"]).open("w") as log:
                try:
                    process = subprocess.Popen(entry["argv"], cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
                    try:
                        entry["exit_code"] = process.wait(timeout=timeout)
                        entry["status"] = "passed" if process.returncode == 0 else "failed"
                    except subprocess.TimeoutExpired:
                        os.killpg(process.pid, signal.SIGKILL)
                        process.wait()
                        entry.update(status="timeout", exit_code=process.returncode)
                except OSError as error:
                    entry.update(status="unavailable", error=str(error), exit_code=None)
            entry["wall_s"] = time.perf_counter() - start
            report["commands"].append(entry)
            save()
            print(f"{name}: {entry['status']} ({entry['wall_s']:.2f}s)", flush=True)

        run("git_head", ["git", "rev-parse", "HEAD"])
        run("git_status", ["git", "status", "--short"])
        for name, path in (("assistant_tests", "assistant"), ("onboarding_tests", "onboarding"), ("tool_tests", "tools")):
            run(name, [sys.executable, "-m", "pytest", path, "-q", "-ra", "-p", "no:cacheprovider", f"--junitxml={output / (name + '.xml')}"])
        run("launcher_python_tests", [sys.executable, "-m", "pytest", "tests", "-q", "-ra", "-p", "no:cacheprovider", f"--junitxml={output / 'launcher_python_tests.xml'}"])
        run("vendored_aie_tests", [sys.executable, "-m", "pytest", "tests", "-q", "-ra", "-p", "no:cacheprovider", f"--junitxml={output / 'vendored_aie_tests.xml'}"], 180, ROOT / "vendor/aie")
        for test in ("test_install", "test_generated_launchers"):
            run(test, ["sh", f"tests/{test}.sh"])
        for crate in ("aie-daemon", "rag-native"):
            run("rust_" + crate, ["cargo", "test", "--locked", "--offline", "--manifest-path", f"crates/{crate}/Cargo.toml"], 120)
        run("cpp_syntax", ["g++", "-std=c++17", "-Wall", "-Wextra", "-fsyntax-only", "native/aie_cli.cpp", "native/aie_core.cpp", "native/smos_fetch.cpp"])
        for shell in sorted({*ROOT.glob("*.sh"), *(ROOT / "tests").glob("*.sh"), ROOT / "aie", ROOT / "simplemode-mcp"}):
            run("shell_syntax_" + shell.name, ["bash", "-n", shell])
        run("metrics", [sys.executable, __file__, "--worker"])
        run("product_cli", [sys.executable, __file__, "--cli-worker"])
        run("existing_performance", [sys.executable, "tools/benchmark_performance.py", "--documents", "1000", "--queries", "100"])
        run("vendored_delay", [sys.executable, "vendor/aie/scripts/benchmark_delay.py"], 120)
        run("existing_native", [sys.executable, "tools/benchmark_rag_native.py", "--documents", "100", "1000", "--repeats", "3", "--queries", "30", "--output", output / "native.json"], 180)
        run("retrieval_quality", [sys.executable, "tools/compare_retrieval.py", "--knowledge", "knowledge", "--data", "training/rag_relevance.json", "--output", output / "quality.json"])
        run("mcp_import", [sys.executable, "-c", "import assistant.mcp_server"])
        run("ocr_capability", ["tesseract", "--version"])
        if shutil.which("tesseract") and (args.ocr_python or importlib.util.find_spec("PIL")):
            run("ocr_smoke", [args.ocr_python or sys.executable, __file__, "--ocr-worker"])
        else:
            report["unmeasured"]["ocr_smoke"] = "Requires system Tesseract and optional Pillow fixture generator"
    # Probe only the local service. Never pull, unload, or run a model implicitly.
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=3) as response:
            report["ollama_probe"] = {"status": "available", "models": [m.get("name") for m in json.load(response).get("models", [])]}
    except Exception as error:
        report["ollama_probe"] = {"status": "unavailable", "reason": str(error)}
    report["unmeasured"].update({
        "model_inference": "No real model run in this runner; see vendor/aie/scripts/benchmark_models.py explicit opt-in command",
        "desktop": "No live compositor actions: benchmark_desktop.py opens windows and changes floating state; GUI unit tests are mocks",
        "ocr_accuracy": "Clean synthetic-image smoke only when available; no scanned document/photo dataset",
        "mcp_transport": "Import probe only, no client/server protocol round trip",
        "boot_gpu_idle_memory": "Requires booted target OS/hardware; worker RSS is not idle OS memory",
        "dictation": "Owned by separate agent; no microphone/model run",
        "usability": "No human participant study"})
    after = fingerprints()
    report["source_sha256_after"] = after
    report["sources_changed_during_run"] = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
    report["finished_utc"] = datetime.now(timezone.utc).isoformat()
    save()
    print(f"Evidence: {output / 'audit.json'}", flush=True)
    return int(any(c["status"] != "passed" for c in report["commands"]))


if __name__ == "__main__":
    raise SystemExit(main())
