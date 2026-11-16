#!/usr/bin/env python3
"""Curated software catalog and safe package transactions."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable


PopenFactory = Callable[..., subprocess.Popen[str]]
SUPPORTED_BACKENDS = frozenset({"apt", "pacman"})


def valid_package_name(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.+_-]*", value) is not None


def package_command(backend: str, packages: tuple[str, ...]) -> list[str]:
    """Build a fixed package-manager argv from validated catalogue values."""
    if any(not valid_package_name(package) for package in packages):
        raise ValueError("Invalid package name; package-manager options are not packages")
    if backend == "apt":
        return ["apt-get", "install", "-y", *packages]
    if backend == "pacman":
        return ["pacman", "-S", "--needed", "--noconfirm", *packages]
    raise ValueError(f"Unsupported package backend: {backend}")


def backend_executable(backend: str) -> str:
    if backend == "apt":
        return "apt-get"
    if backend == "pacman":
        return "pacman"
    raise ValueError(f"Unsupported package backend: {backend}")


@dataclass(frozen=True)
class App:
    id: str
    name: str
    group: str
    description: str
    backend: str
    package: str
    probe: str
    state: str
    requires_root: bool
    multi_select: bool

    @property
    def installed(self) -> bool:
        return shutil.which(self.probe) is not None


@dataclass(frozen=True)
class Transaction:
    backend: str
    packages: tuple[str, ...]
    requires_root: bool = True

    def argv(self, escalation: str | None = None) -> list[str]:
        command = package_command(self.backend, self.packages)
        if escalation:
            return [escalation, *command]
        return command


def load_catalog(path: Path) -> tuple[App, ...]:
    with path.open("rb") as handle:
        data = tomllib.load(handle)
    apps: list[App] = []
    seen: set[str] = set()
    for item in data.get("apps", []):
        app = App(
            id=str(item["id"]),
            name=str(item["name"]),
            group=str(item["group"]),
            description=str(item["description"]),
            backend=str(item["backend"]),
            package=str(item["package"]),
            probe=str(item["probe"]),
            state=str(item["state"]),
            requires_root=bool(item.get("requires_root", True)),
            multi_select=bool(item.get("multi_select", True)),
        )
        if app.id in seen or app.backend not in SUPPORTED_BACKENDS:
            raise ValueError(f"Invalid or duplicate catalog app: {app.id}")
        if not valid_package_name(app.package):
            raise ValueError(f"Invalid package name for {app.id}")
        seen.add(app.id)
        apps.append(app)
    return tuple(apps)


def plan_install(apps: Iterable[App], selected_ids: Iterable[str], backend: str = "apt") -> Transaction | None:
    if backend not in SUPPORTED_BACKENDS:
        raise ValueError(f"Unsupported package backend: {backend}")
    selected = set(selected_ids)
    packages = tuple(app.package for app in apps if app.id in selected and app.backend == backend and not app.installed and app.state != "builtin")
    return Transaction(backend, packages) if packages else None


def plan_apt(apps: Iterable[App], selected_ids: Iterable[str]) -> Transaction | None:
    """Compatibility wrapper for the current Ubuntu-based catalogue."""
    return plan_install(apps, selected_ids, "apt")


def run_transaction(transaction: Transaction, escalation: str | None = "pkexec", popen_factory: PopenFactory | None = None) -> int:
    if not transaction.packages:
        return 0
    executable = backend_executable(transaction.backend)
    if shutil.which(executable) is None:
        raise RuntimeError(f"{executable} is not available")
    if escalation and shutil.which(escalation) is None:
        if shutil.which("sudo") is not None:
            escalation = "sudo"
        elif os.geteuid() == 0:
            escalation = None
        else:
            raise RuntimeError("No supported authorization tool is available")
    popen = popen_factory or subprocess.Popen
    process = popen(transaction.argv(escalation), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    assert process.stdout is not None
    for line in process.stdout:
        print(line, end="")
    return process.wait()
