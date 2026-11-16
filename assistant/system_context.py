"""Safe, ephemeral system facts for troubleshooting requests.

This module never changes the machine.  It collects only small, allow-listed
diagnostic command outputs and passes them to the model as current state.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
import subprocess
import re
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
        if max_workers < 1:
            raise ValueError("max_workers must be positive")
        self.runner = runner
        self.max_workers = max_workers

    def collect(self, query: str, intent: str, *, fact_names: frozenset[str] | None = None) -> tuple[SystemFact, ...]:
        words = set(re.findall(r"[a-z0-9]+", query.casefold()))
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
            commands.append(("failed services", ("systemctl", "--failed", "--no-pager")))
        if words & {"slow", "sluggish", "lag", "lagging", "freeze", "freezing", "performance", "memory", "cpu"}:
            commands.extend((
                ("memory", ("free", "-h")),
                ("system load", ("uptime",)),
                ("CPU processes", ("ps", "-eo", "pid,comm,pcpu,pmem", "--sort=-pcpu")),
            ))
        if fact_names is not None:
            commands = [(name, argv) for name, argv in commands if name in fact_names]
        facts: list[SystemFact] = []
        if commands:
            with ThreadPoolExecutor(max_workers=min(len(commands), self.max_workers)) as executor:
                futures = [(name, executor.submit(self.runner, argv)) for name, argv in commands]
                for name, future in futures:
                    try:
                        value = future.result()
                    except Exception:
                        value = "unavailable"
                    facts.append(SystemFact(name, value))
        if fact_names is None or "operating system" in fact_names:
            try:
                value = Path("/etc/os-release").read_text(encoding="utf-8")[:2000]
                facts.insert(2, SystemFact("operating system", value))
            except OSError:
                pass
        return tuple(facts)
