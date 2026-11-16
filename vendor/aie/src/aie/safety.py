"""Shared, explainable safety policy for actions suggested by AIE."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import re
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


# Shell metacharacters and tokens that indicate command chaining, redirection,
# subshells, or environment injection. Any occurrence immediately disqualifies
# a command from being SAFE.
DANGEROUS_METACHARACTERS = frozenset({
    ";", "&", "|", "<", ">", "$", "`", "\n", "\r", "\0", "(", ")", "{", "}"
})

# Package name format: standard Debian/Ubuntu package name specification
PACKAGE_NAME_REGEX = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9+._:-]*$")

# Whitelisted standalone tools that perform only local UI or non-modifying display
SAFE_STANDALONE_TOOLS = frozenset({
    "pwd", "clear", "nautilus", "simplemode-assistant", "linutil"
})

# Permitted package management action verbs
PACKAGE_ACTION_PREFIXES = frozenset({
    ("sudo", "apt", "install"),
    ("sudo", "apt", "remove"),
    ("sudo", "apt", "purge"),
    ("sudo", "apt", "update"),
    ("sudo", "apt", "upgrade"),
    ("sudo", "apt", "autoremove"),
    ("sudo", "nala", "install"),
    ("sudo", "nala", "remove"),
    ("sudo", "nala", "purge"),
    ("sudo", "nala", "update"),
    ("sudo", "nala", "upgrade"),
    ("sudo", "nala", "autoremove"),
})

# Destructive / partition / filesystem commands requiring explicit confirmation
DESTRUCTIVE_COMMANDS = frozenset({
    "rm", "dd", "wipefs", "shred", "fdisk", "parted", "truncate", "fallocate"
})

# System power/state changing commands requiring explicit confirmation
SYSTEM_STATE_COMMANDS = frozenset({
    "shutdown", "reboot", "poweroff", "halt"
})


def _contains_shell_metacharacters(token: str) -> bool:
    """Return True if any character in token matches shell metacharacters."""
    return any(char in DANGEROUS_METACHARACTERS for char in token)


def evaluate_argv(argv: Sequence[str]) -> SafetyDecision:
    """Classify a pre-tokenized command; unknown commands are never auto-run."""
    command = tuple(argv)
    if not command or not command[0].strip():
        return SafetyDecision(SafetyLevel.BLOCK, "No command was provided.")

    # 1. Immediate rejection: check for shell metacharacters in any token
    for token in command:
        if _contains_shell_metacharacters(token):
            return SafetyDecision(
                SafetyLevel.BLOCK,
                "AIE will not automatically run commands containing shell metacharacters or chaining.",
            )

    # 2. Check for destructive data removal or disk manipulation
    if any(
        token in DESTRUCTIVE_COMMANDS or token.startswith("mkfs")
        for token in command
    ):
        return SafetyDecision(
            SafetyLevel.CONFIRM,
            "This action can remove data or change the system state.",
        )

    # 3. Check for system state/power changes
    if any(token in SYSTEM_STATE_COMMANDS for token in command):
        return SafetyDecision(
            SafetyLevel.CONFIRM,
            "This action can change the system power state.",
        )

    # 4. Validated package management operations
    if command[:3] in PACKAGE_ACTION_PREFIXES:
        # Validate that all trailing arguments are legitimate package identifiers or flags
        extra_args = command[3:]
        for arg in extra_args:
            if arg in {"-y", "--yes"}:
                continue
            if not PACKAGE_NAME_REGEX.fullmatch(arg):
                return SafetyDecision(
                    SafetyLevel.BLOCK,
                    f"Unsafe or malformed package argument '{arg}' rejected by safety policy.",
                )
        return SafetyDecision(
            SafetyLevel.CONFIRM,
            "This action changes installed software.",
        )

    # 5. Whitelisted read-only inspection commands
    first = command[0]

    # Standalone tools
    if first in SAFE_STANDALONE_TOOLS and len(command) == 1:
        return SafetyDecision(
            SafetyLevel.SAFE,
            "This action only opens information or a local tool.",
        )

    # Read-only df (disk free)
    if first == "df":
        if all(arg.startswith("-") or arg.startswith("/") for arg in command[1:]):
            return SafetyDecision(
                SafetyLevel.SAFE,
                "This action only reads disk usage information.",
            )
        return SafetyDecision(
            SafetyLevel.BLOCK,
            "Unrecognized df arguments.",
        )

    # Read-only ls (list directory)
    if first == "ls":
        return SafetyDecision(
            SafetyLevel.SAFE,
            "This action only lists directory contents.",
        )

    # Read-only apt-cache queries
    if first == "apt-cache" and len(command) >= 2 and command[1] in {"search", "show", "policy"}:
        return SafetyDecision(
            SafetyLevel.SAFE,
            "This action only reads package information.",
        )

    # Read-only nmcli network queries
    if first == "nmcli" and len(command) >= 2:
        subcommand = command[1:]
        if subcommand in {
            ("device", "wifi", "list"),
            ("connection", "show"),
            ("device", "status"),
            ("general", "status"),
        }:
            return SafetyDecision(
                SafetyLevel.SAFE,
                "This action only opens network information.",
            )
        return SafetyDecision(
            SafetyLevel.BLOCK,
            "Non-whitelisted or state-changing nmcli operations are not auto-run.",
        )

    # 6. Privileged escalation attempts (sudo/su/doas/pkexec) not matching verified package/power operations
    if "sudo" in command or first in {"su", "doas", "pkexec"}:
        return SafetyDecision(
            SafetyLevel.BLOCK,
            "AIE will not automatically run an unrecognised privileged command.",
        )

    # 7. Fail closed: any unrecognized command is blocked
    return SafetyDecision(
        SafetyLevel.BLOCK,
        "AIE does not have a safety rule for this command yet.",
    )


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
