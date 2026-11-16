"""Shared, explainable safety policy for actions suggested by SimpleMode."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import sys
from typing import Sequence


class SafetyLevel(str, Enum):
    SAFE = "safe"
    CONFIRM = "confirm"
    BLOCK = "block"


@dataclass(frozen=True)
class SafetyDecision:
    level: SafetyLevel
    explanation: str


def evaluate_argv(argv: Sequence[str]) -> SafetyDecision:
    """Classify a pre-tokenized command; unknown commands are never auto-run."""
    command = tuple(argv)
    if not command:
        return SafetyDecision(SafetyLevel.BLOCK, "No command was provided.")
    if any(not isinstance(token, str) or not token or "\x00" in token for token in command):
        return SafetyDecision(SafetyLevel.BLOCK, "Command arguments must be non-empty text.")
    if any(token in {";", "&&", "||", "|", ">", ">>", "<"} for token in command):
        return SafetyDecision(SafetyLevel.BLOCK, "Shell-composed commands are not supported.")
    if any(token in {"rm", "dd", "mkfs", "wipefs", "shutdown", "reboot", "poweroff"} for token in command):
        return SafetyDecision(SafetyLevel.CONFIRM, "This action can remove data or change the system state.")
    if command[:3] in {
        ("sudo", "apt", "install"), ("sudo", "apt", "remove"), ("sudo", "apt", "purge"), ("sudo", "apt", "update"), ("sudo", "apt", "upgrade"), ("sudo", "apt", "autoremove"),
        ("sudo", "nala", "install"), ("sudo", "nala", "remove"), ("sudo", "nala", "purge"), ("sudo", "nala", "update"), ("sudo", "nala", "upgrade"), ("sudo", "nala", "autoremove"),
    }:
        return SafetyDecision(SafetyLevel.CONFIRM, "This action changes installed software.")
    # NetworkManager also accepts mutating actions without sudo (via polkit).
    # Allow reviewed read operations, never an executable's entire namespace.
    if command[0] == "nmcli":
        read_operations = {
            ("general", "status"), ("general", "permissions"),
            ("connection", "show"), ("device", "status"),
            ("device", "show"), ("device", "wifi", "list"),
            ("networking", "connectivity"),
        }
        if command[1:] in read_operations:
            return SafetyDecision(SafetyLevel.SAFE, "This action only reads network information.")
        return SafetyDecision(SafetyLevel.BLOCK, "Only reviewed NetworkManager read operations are supported.")
    if command[0] == "apt-cache":
        if len(command) >= 2 and command[1] in {"search", "show", "policy", "depends", "rdepends"}:
            return SafetyDecision(SafetyLevel.SAFE, "This action reads package information.")
        return SafetyDecision(SafetyLevel.BLOCK, "Only package information queries are supported.")
    if command[0] in {"df", "ls", "pwd", "clear", "nautilus", "simplemode-assistant"}:
        return SafetyDecision(SafetyLevel.SAFE, "This action only opens information or a local tool.")
    if "sudo" in command:
        return SafetyDecision(SafetyLevel.BLOCK, "SimpleMode will not automatically run an unrecognised privileged or shell-composed command.")
    return SafetyDecision(SafetyLevel.BLOCK, "SimpleMode does not have a safety rule for this command yet.")


def confirm(prompt: str, input_fn=input, stdin=None) -> bool:
    """Ask for explicit consent; no terminal or malformed input always means no."""
    stream = sys.stdin if stdin is None else stdin
    if not stream.isatty():
        return False
    try:
        # Callers include the visible [y/N] default in their prompt so it is
        # shown exactly once. A positive response remains the only consent.
        return input_fn(f"{prompt} ").strip().casefold() in {"y", "yes"}
    except (EOFError, KeyboardInterrupt):
        return False
