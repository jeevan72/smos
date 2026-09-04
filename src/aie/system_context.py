"""Safe, ephemeral system facts for troubleshooting requests.

This module never changes the machine.  It collects only small, allow-listed
diagnostic command outputs and passes them to the model as current state.
"""

from __future__ import annotations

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
    def __init__(self, runner: Runner = _run) -> None:
        self.runner = runner

    def collect(self, query: str, intent: str) -> tuple[SystemFact, ...]:
        words = set(query.casefold().split())
        facts: list[SystemFact] = [
            SystemFact("kernel", self.runner(("uname", "-sr"))),
            SystemFact("disk usage", self.runner(("df", "-h", "/"))),
        ]
        os_release = Path("/etc/os-release")
        try:
            facts.append(SystemFact("operating system", os_release.read_text(encoding="utf-8")[:2000]))
        except OSError:
            pass
        if intent == "network" or words & {"internet", "network", "wifi", "wireless", "ethernet", "connection"}:
            facts.extend((
                SystemFact("network addresses", self.runner(("ip", "-brief", "address"))),
                SystemFact("network routes", self.runner(("ip", "route"))),
                SystemFact("DNS status", self.runner(("resolvectl", "status"))),
            ))
        if words & {"service", "ssh", "systemd", "daemon", "failed"}:
            facts.append(SystemFact("failed services", self.runner(("systemctl", "--failed", "--no-pager"))))
        return tuple(facts)
