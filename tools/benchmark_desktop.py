#!/usr/bin/env python3
"""Measure Hyprland app mapping and Quickshell launcher settlement.

Uses a hidden, unused workspace and closes only the test's terminal windows.
Mapping and dispatcher timings are not screen presentation measurements.
"""

import argparse
import json
import os
from pathlib import Path
import shlex
import socket
import statistics
import subprocess
import time
import uuid


def hypr(command):
    signature = os.environ["HYPRLAND_INSTANCE_SIGNATURE"]
    path = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")) / "hypr" / signature / ".socket.sock"
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(5)
        client.connect(str(path))
        client.sendall(command.encode())
        chunks = []
        while chunk := client.recv(65536):
            chunks.append(chunk)
    return b"".join(chunks).decode()


def qs(shell, method):
    return subprocess.check_output(
        ["qs", "-p", str(shell), "ipc", "call", "search", method],
        text=True, timeout=5).strip()


def summary(values):
    return {"samples_ms": values, "median_ms": statistics.median(values),
            "min_ms": min(values), "max_ms": max(values)}


def benchmark(shell, repetitions, renderer=None, launcher_enabled=True, disable_vulkan=False, reuse_instance=False, terminal_binary=None):
    status = json.loads(qs(shell, "performanceStatus"))
    if status["open"]:
        raise RuntimeError("Close the app launcher before benchmarking")
    launcher = []
    try:
        for _ in range(repetitions if launcher_enabled else 0):
            qs(shell, "close")
            time.sleep(0.45)
            start = time.perf_counter()
            qs(shell, "open")
            deadline = start + 5
            while time.perf_counter() < deadline:
                state = json.loads(qs(shell, "performanceStatus"))
                if state["open"] and state["opacity"] >= 0.9999 and abs(state["scale"] - 1) < 0.0001:
                    launcher.append((time.perf_counter() - start) * 1000)
                    break
                time.sleep(0.01)
            else:
                raise RuntimeError("Launcher did not settle in five seconds")
    finally:
        qs(shell, "close")

    # No focus/workspace changes; no commands execute in the user's terminals.
    prefix = "smos-perf-" + uuid.uuid4().hex[:10]
    used = {w["id"] for w in json.loads(hypr("j/workspaces"))}
    workspace = next(n for n in range(98, 198) if n not in used)
    launch, move, memory = [], [], []
    try:
        for index in range(repetitions):
            title = f"{prefix}-{index}"
            if terminal_binary:
                argv = [str(terminal_binary), "--title", title, "-e", "/bin/sleep", "15"]
            else:
                argv = ["ptyxis", "--new-window" if reuse_instance else "--standalone", "--title", title,
                        "--", "/bin/sleep", "15"]
            command = shlex.join(argv)
            overrides = ([f"GSK_RENDERER={renderer}"] if renderer else [])
            if disable_vulkan:
                overrides.append("GDK_DISABLE=vulkan")
            if overrides:
                command = shlex.join(["env", *overrides]) + " " + command
            start = time.perf_counter()
            response = hypr(f"dispatch exec [workspace {workspace} silent; nofocus] {command}")
            if response.strip() != "ok":
                raise RuntimeError(response)
            deadline = start + 10
            while time.perf_counter() < deadline:
                client = next((c for c in json.loads(hypr("j/clients")) if c["title"] == title), None)
                if client:
                    launch.append((time.perf_counter() - start) * 1000)
                    break
                time.sleep(0.005)
            else:
                raise RuntimeError("Test terminal did not map within ten seconds")
            address = client["address"]
            time.sleep(0.3)
            process_status = Path(f"/proc/{client['pid']}/status").read_text()
            rss = next(line for line in process_status.splitlines() if line.startswith("VmRSS:"))
            memory.append(int(rss.split()[1]) / 1024)
            for _ in range(4):
                start = time.perf_counter()
                response = hypr(f"dispatch togglefloating address:{address}")
                if response.strip() != "ok":
                    raise RuntimeError(response)
                move.append((time.perf_counter() - start) * 1000)
            hypr(f"dispatch closewindow address:{address}")
            time.sleep(0.3)
    finally:
        for client in json.loads(hypr("j/clients")):
            if client["title"].startswith(prefix):
                hypr(f"dispatch closewindow address:{client['address']}")
    return {
        "launcher_settlement": summary(launcher) if launcher else None,
        "terminal_process_to_map": summary(launch),
        "tiling_dispatch_round_trip": summary(move),
        "terminal_main_process_rss": {"samples_mib": memory, "median_mib": statistics.median(memory)},
        "applications": status["apps"],
        "renderer_override": renderer,
        "disable_vulkan": disable_vulkan,
        "reuse_instance": reuse_instance,
        "terminal_binary": str(terminal_binary) if terminal_binary else "ptyxis",
        "limits": "Launcher includes IPC and polling overhead; excludes compositor layer animation. "
                  "Terminal uses warm OS caches and a hidden workspace; normally a fresh process "
                  "unless reuse_instance is true and an instance is already active. "
                  "Tiling records command acknowledgement, not displayed frames. "
                  "Memory samples the main process 300 ms after mapping, excluding helpers and GPU memory.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shell", type=Path, default=Path.home() / ".config/quickshell/end4-pC")
    parser.add_argument("--repetitions", type=int, default=7)
    parser.add_argument("--renderer", choices=["gl", "vulkan"])
    parser.add_argument("--skip-launcher", action="store_true")
    parser.add_argument("--disable-vulkan", action="store_true")
    parser.add_argument("--reuse-instance", action="store_true")
    parser.add_argument("--terminal-binary", type=Path, help="Path to an Alacritty binary for comparison")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if not 1 <= args.repetitions <= 30:
        parser.error("repetitions must be between 1 and 30")
    result = benchmark(args.shell, args.repetitions, args.renderer, not args.skip_launcher, args.disable_vulkan, args.reuse_instance, args.terminal_binary)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
