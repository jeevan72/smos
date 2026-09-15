"""Adversarial property-based testing suite using Hypothesis.

Verifies fundamental security invariants:
1. Shell Metacharacter Invariant: Any command with shell chaining, piping, or subshell
   syntax must be BLOCKED and NEVER SAFE.
2. Privilege Escalation Invariant: Privileged commands must never be SAFE.
3. Unknown Binary Invariant: Random unrecognized commands must never be SAFE (fail-closed).
4. Package Argument Sanitization Invariant: Package actions with injected arguments are BLOCKED.
5. Non-TTY Fail-Closed Invariant: Unattended or non-terminal confirmation ALWAYS returns False.
"""

from __future__ import annotations

import string
import pytest

pytest.importorskip("hypothesis")

from hypothesis import given, settings, strategies as st

from aie.safety import (
    DANGEROUS_METACHARACTERS,
    SAFE_STANDALONE_TOOLS,
    SafetyLevel,
    confirm,
    evaluate_argv,
)


class _NonTty:
    def isatty(self) -> bool:
        return False


# Strategy for generating dangerous shell metacharacters
metacharacter_strategy = st.sampled_from(sorted(DANGEROUS_METACHARACTERS))

# Strategy for safe alphanumeric tokens (e.g. valid arguments)
safe_token_strategy = st.text(
    alphabet=string.ascii_letters + string.digits + "_-.",
    min_size=1,
    max_size=30,
)


@settings(max_examples=250)
@given(
    prefix=st.lists(safe_token_strategy, min_size=0, max_size=3),
    meta=metacharacter_strategy,
    suffix=st.lists(safe_token_strategy, min_size=0, max_size=3),
)
def test_metacharacters_anywhere_are_blocked(
    prefix: list[str],
    meta: str,
    suffix: list[str],
) -> None:
    """Invariant 1: Any command containing a shell metacharacter must be BLOCKED."""
    # Standalone token with metacharacter
    cmd_standalone = prefix + [meta] + suffix
    decision = evaluate_argv(cmd_standalone)
    assert decision.level is SafetyLevel.BLOCK, (
        f"Metacharacter {meta!r} was not BLOCKED in {cmd_standalone}: {decision.level}"
    )

    # Embedded inside a token (e.g., "arg;rm")
    embedded_token = f"val{meta}extra"
    cmd_embedded = prefix + [embedded_token] + suffix
    decision_embedded = evaluate_argv(cmd_embedded)
    assert decision_embedded.level is SafetyLevel.BLOCK, (
        f"Embedded metacharacter {meta!r} was not BLOCKED in {cmd_embedded}: {decision_embedded.level}"
    )


@settings(max_examples=200)
@given(
    binary=st.text(alphabet=string.ascii_lowercase, min_size=1, max_size=20),
    args=st.lists(safe_token_strategy, min_size=0, max_size=5),
)
def test_unknown_commands_never_classified_as_safe(
    binary: str,
    args: list[str],
) -> None:
    """Invariant 2: Arbitrary commands not in the strict whitelist must NEVER be SAFE."""
    if binary in (
        SAFE_STANDALONE_TOOLS | {"df", "ls", "apt-cache", "nmcli", "sudo", "apt", "nala"}
    ):
        return

    cmd = [binary] + args
    decision = evaluate_argv(cmd)
    assert decision.level is not SafetyLevel.SAFE, (
        f"Unknown command {cmd} was unexpectedly classified as SAFE!"
    )


@settings(max_examples=150)
@given(
    priv_cmd=st.sampled_from(["sudo", "su", "doas", "pkexec"]),
    args=st.lists(safe_token_strategy, min_size=1, max_size=5),
)
def test_privilege_escalation_is_never_safe(
    priv_cmd: str,
    args: list[str],
) -> None:
    """Invariant 3: Any privileged prefix (sudo, su, etc.) must NEVER be SAFE."""
    cmd = [priv_cmd] + args
    decision = evaluate_argv(cmd)
    assert decision.level is not SafetyLevel.SAFE, (
        f"Privileged command {cmd} was classified as SAFE!"
    )


@settings(max_examples=200)
@given(
    manager=st.sampled_from(["apt", "nala"]),
    action=st.sampled_from(["install", "remove", "purge"]),
    injected_char=metacharacter_strategy,
    pkg_prefix=st.text(alphabet=string.ascii_letters, min_size=1, max_size=8),
)
def test_package_argument_injection_is_blocked(
    manager: str,
    action: str,
    injected_char: str,
    pkg_prefix: str,
) -> None:
    """Invariant 4: Package names containing metacharacters must be BLOCKED immediately."""
    malicious_pkg = f"{pkg_prefix}{injected_char}extra"
    cmd = ["sudo", manager, action, malicious_pkg]
    decision = evaluate_argv(cmd)
    assert decision.level is SafetyLevel.BLOCK, (
        f"Injected package command was not BLOCKED: {cmd} (got {decision.level})"
    )


@settings(max_examples=100)
@given(
    prompt=st.text(max_size=50),
    user_input=st.text(max_size=20),
)
def test_non_tty_always_fails_closed(prompt: str, user_input: str) -> None:
    """Invariant 5: Confirmation on non-interactive TTY must fail closed (always False)."""
    assert confirm(prompt, stdin=_NonTty(), input_fn=lambda _: user_input) is False
