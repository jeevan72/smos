"""Safe, ephemeral system facts for troubleshooting requests.

This module never changes the machine. It collects only small, allow-listed
diagnostic command outputs concurrently and passes them to the model as current state.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
import subprocess
from typing import Callable, Sequence


@dataclass(frozen=True)
class SystemFact:
    name: str
    value: str


Runner = Callable[[Sequence[str]], str]


def _run(argv: Sequence[str]) -> str:
    try:
        result = subprocess.run(argv, capture_output=True, text=True, timeout=4, check=False)
    except (OSError, subprocess.SubprocessError):
        return "unavailable"
    output = (result.stdout or result.stderr).strip()
    return output[:4000] if output else "no output"


class SystemContextCollector:
    def __init__(self, runner: Runner = _run, max_workers: int = 6) -> None:
        self.runner = runner
        self.max_workers = max_workers

    def collect(self, query: str, intent: str) -> tuple[SystemFact, ...]:
        words = set(query.casefold().split())

        # Determine which diagnostic commands to run based on query intent
        commands: list[tuple[str, tuple[str, ...]]] = [
            ("kernel", ("uname", "-sr")),
            ("disk usage", ("df", "-h", "/")),
        ]

        if intent == "network" or words & {"internet", "network", "wifi", "wireless", "ethernet", "connection"}:
            commands.extend((
                ("network addresses", ("ip", "-brief", "address")),
                ("network routes", ("ip", "route")),
                ("DNS status", ("resolvectl", "status")),
            ))

        if words & {"service", "ssh", "systemd", "daemon", "failed"}:
            commands.append(
                ("failed services", ("systemctl", "--failed", "--no-pager"))
            )

        # Execute diagnostic checks in parallel
        results: dict[str, str] = {}
        if commands:
            with ThreadPoolExecutor(max_workers=min(len(commands), self.max_workers)) as executor:
                futures = {
                    executor.submit(self.runner, argv): name
                    for name, argv in commands
                }
                for future in futures:
                    name = futures[future]
                    try:
                        results[name] = future.result()
                    except Exception:
                        results[name] = "unavailable"

        facts: list[SystemFact] = []
        for name, _ in commands:
            facts.append(SystemFact(name, results.get(name, "unavailable")))

        # Read static OS release information
        os_release = Path("/etc/os-release")
        try:
            facts.insert(2, SystemFact("operating system", os_release.read_text(encoding="utf-8")[:2000]))
        except OSError:
            pass

        return tuple(facts)
