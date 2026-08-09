#!/usr/bin/env python3
import re
import shlex
import shutil
import subprocess
import sys
import time

# Mapping from recognized command keywords to the actual command(s) to run.
# Keys are single words with no spaces (so Levenshtein matching stays sane),
# and we only auto-execute commands that are SAFE to run non-interactively.
# Anything requiring interactivity (install) goes through its own handler.
SAFE_COMMANDS = {
    "wifi": ["nmcli", "device", "wifi", "list"],
    "wlan": ["nmcli", "device", "wifi", "list"],
    "network": ["nmcli", "connection", "show"],
    "files": ["nautilus"],
    "file": ["nautilus"],
    "clear": ["clear"],
    "help": ["simplemode-assistant"],
}

CONFIRM_COMMANDS = {
    "clean": ["sudo", "apt", "autoremove", "-y"],
    "reboot": ["sudo", "reboot"],
    "restart": ["sudo", "reboot"],
    "shutdown": ["sudo", "poweroff"],
    "poweroff": ["sudo", "poweroff"],
}

# Install-type keywords routed through the interactive package handler.
INSTALL_COMMANDS = {"install", "remove", "uninstall"}

# Commands that take extra arguments from the user.
ARG_COMMANDS = {"install", "remove", "uninstall"}

# Misspelling rules (command name -> canonical keyword in the maps above)
CORRECTIONS = {
    "updat": "update",
    "updte": "update",
    "upadte": "update",
    "udpate": "update",
    "instal": "install",
    "intall": "install",
    "istall": "install",
    "wfi": "wifi",
    "wif": "wifi",
    "cleer": "clear",
    "cler": "clear",
    "rebot": "reboot",
    "shudown": "shutdown",
    "shtdown": "shutdown",
}

# update / upgrade are intentionally NOT auto-run: they would silently run
# "sudo apt upgrade -y" with no password prompt available and no confirmation,
# which is surprising and risky from a typo interceptor. They can still be
# launched manually (see note below).
HANDLED_KEYWORDS = tuple(dict.fromkeys(
    tuple(SAFE_COMMANDS)
    + tuple(CONFIRM_COMMANDS)
    + tuple(INSTALL_COMMANDS)
    + tuple(CORRECTIONS.values())
    + ("update", "upgrade")
))


def levenshtein(a: str, b: str) -> int:
    """Compute Levenshtein distance between two strings."""
    m, n = len(a), len(b)
    dp = [[0] * (n + 1) for _ in range(m + 1)]
    for i in range(m + 1):
        dp[i][0] = i
    for j in range(n + 1):
        dp[0][j] = j
    for i in range(1, m + 1):
        for j in range(1, n + 1):
            if a[i - 1] == b[j - 1]:
                dp[i][j] = dp[i - 1][j - 1]
            else:
                dp[i][j] = 1 + min(dp[i - 1][j], dp[i][j - 1], dp[i - 1][j - 1])
    return dp[m][n]


def find_match(cmd_name: str):
    """Return the canonical keyword for a (possibly misspelled) command, or None."""
    # Direct typo override
    if cmd_name in CORRECTIONS:
        return CORRECTIONS[cmd_name]

    # Levenshtein match against known keywords (distance <= 2)
    best_match = None
    best_dist = 999
    for key in HANDLED_KEYWORDS:
        if " " in key:
            continue
        dist = levenshtein(cmd_name, key)
        if dist <= 2 and dist < best_dist:
            best_match = key
            best_dist = dist
    return best_match


def run_interactive_install(operation: str, cmd_args):
    """Interactive multi-manager package search and transaction."""
    if len(cmd_args) != 1:
        print("\033[1;31m[!] Usage: instal <single-package-name>\033[0m")
        sys.exit(127)

    pkg_name = cmd_args[0]
    if not re.fullmatch(r"[A-Za-z0-9._+-]+", pkg_name):
        print("\033[1;31m[!] Invalid package name.\033[0m")
        sys.exit(127)

    # Search/install commands are built with argv lists (no shell), and
    # package names are validated to contain only safe characters.
    apt_action = "install" if operation == "install" else "remove"
    snap_action = "install" if operation == "install" else "remove"
    flatpak_action = "install" if operation == "install" else "uninstall"

    print(f"\n\033[1;36m[*] Searching for '{pkg_name}' across package managers...\033[0m")
    options = []

    # 1. APT exact search
    if shutil.which("apt-cache"):
        try:
            res = subprocess.run(["apt-cache", "search", f"^{pkg_name}$"],
                                 capture_output=True, text=True, timeout=15)
            if res.returncode == 0 and res.stdout.strip():
                line = res.stdout.strip().splitlines()[0]
                name, _, desc = line.partition(" - ")
                options.append({"mgr": "apt", "argv": ["sudo", "apt", apt_action, "-y", name],
                                "display": f"[APT] {name} - {desc}"})
        except (OSError, subprocess.SubprocessError):
            pass

    # 2. APT broad search
    if not options and shutil.which("apt-cache"):
        try:
            res = subprocess.run(["apt-cache", "search", pkg_name],
                                 capture_output=True, text=True, timeout=15)
            line = res.stdout.strip().splitlines()[0] if res.returncode == 0 and res.stdout.strip() else ""
            if line:
                name, _, desc = line.partition(" - ")
                options.append({"mgr": "apt", "argv": ["sudo", "apt", apt_action, "-y", name],
                                "display": f"[APT] {name} - {desc}"})
        except (OSError, subprocess.SubprocessError):
            pass

    # 3. Snap search
    if shutil.which("snap"):
        try:
            res = subprocess.run(["snap", "find", pkg_name], capture_output=True, text=True, timeout=15)
            lines = [line for line in res.stdout.strip().splitlines() if line.strip()]
            if res.returncode == 0 and len(lines) > 1:
                parts = lines[1].split()
                if parts:
                    name = parts[0]
                    desc = " ".join(parts[1:]) if len(parts) > 1 else "Snap Package"
                    options.append({"mgr": "snap", "argv": ["sudo", "snap", snap_action, name],
                                    "display": f"[SNAP] {name} - {desc}"})
        except (OSError, subprocess.SubprocessError):
            pass

    # 4. Flatpak search. A remote must be configured by the system owner.
    if shutil.which("flatpak"):
        try:
            res = subprocess.run(
                ["flatpak", "search", "--columns=name,application", pkg_name],
                capture_output=True,
                text=True,
                timeout=15,
            )
            for line in res.stdout.splitlines() if res.returncode == 0 else ():
                name, separator, app_id = line.partition("\t")
                if not separator or not re.fullmatch(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)+", app_id):
                    continue
                options.append({"mgr": "flatpak", "argv": ["flatpak", flatpak_action, "-y", app_id],
                                "display": f"[FLATPAK] {name} ({app_id})"})
                break
        except (OSError, subprocess.SubprocessError):
            pass

    if not options:
        print(f"\033[1;31m[!] No packages found for '{pkg_name}'.\033[0m")
        sys.exit(1)

    print("\n\033[1;32mFound the following options:\033[0m")
    for i, opt in enumerate(options, 1):
        print(f"  {i}. {opt['display']}")
    print("  c. Cancel")

    while True:
        try:
            choice = input("\n\033[1;33mShall I install? Select a number (or 'c' to cancel): \033[0m").strip().lower()
            if choice == "c":
                print("\033[1;31mCancelled.\033[0m")
                sys.exit(130)

            idx = int(choice) - 1
            if 0 <= idx < len(options):
                exec_argv = options[idx]["argv"]
                print(f"\n\033[1;32mExecuting: {shlex.join(exec_argv)}\033[0m\n")
                res = subprocess.run(exec_argv)
                sys.exit(res.returncode)
            else:
                print("Invalid selection.")
        except ValueError:
            print("Invalid input. Enter a number or 'c'.")
        except KeyboardInterrupt:
            print("\n\033[1;31mCancelled.\033[0m")
            sys.exit(130)


def confirm_command(exec_argv: list[str], input_fn=input) -> bool:
    try:
        answer = input_fn(f"\nConfirm execution of '{shlex.join(exec_argv)}'? [y/N] ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print("\n\033[1;31mCancelled.\033[0m")
        return False
    return answer in {"y", "yes"}


def main():
    if len(sys.argv) < 2:
        sys.exit(127)

    args = sys.argv[1:]
    cmd_name = args[0]
    cmd_args = args[1:]

    corrected_name = find_match(cmd_name)
    if not corrected_name:
        # Not a command we know or can correct — fall through to bash's own handler.
        print(f"bash: {cmd_name}: command not found")
        sys.exit(127)

    # Interactive package management
    if corrected_name in INSTALL_COMMANDS:
        run_interactive_install(corrected_name, cmd_args)

    # update / upgrade are handled (typo-corrected) but NOT auto-executed:
    # running "sudo apt upgrade -y" with zero confirmation is a bad default.
    if corrected_name in ("update", "upgrade"):
        print(f"\033[1;33m[!] Did you mean: 'sudo apt update && sudo apt upgrade'?\033[0m")
        print("\033[1;32m[+] Run it yourself:  sudo apt update && sudo apt upgrade\033[0m")
        sys.exit(127)

    command_map = SAFE_COMMANDS | CONFIRM_COMMANDS
    if corrected_name not in command_map:
        print(f"bash: {cmd_name}: command not found")
        sys.exit(127)

    if cmd_args and corrected_name not in ARG_COMMANDS:
        print(f"\033[1;31m[!] '{corrected_name}' does not accept arguments.\033[0m")
        sys.exit(127)

    exec_argv = list(command_map[corrected_name])
    if corrected_name in ARG_COMMANDS:
        exec_argv.extend(cmd_args)

    print(f"\n\033[1;33m[!] Command not found: '{cmd_name}'\033[0m")
    print(f"\033[1;32m[+] Did you mean: '{shlex.join(exec_argv)}'?\033[0m")
    if corrected_name in CONFIRM_COMMANDS:
        if not confirm_command(exec_argv):
            print("\033[1;31mCancelled.\033[0m")
            sys.exit(130)
    else:
        print("\033[1;36mPress Ctrl+C to cancel...\033[0m")
        try:
            for i in range(3, 0, -1):
                print(f"Executing in {i} seconds...", end="\r", flush=True)
                time.sleep(1)
        except KeyboardInterrupt:
            print("\n\033[1;31mCancelled.\033[0m")
            sys.exit(130)

    print("\n\033[1;32mExecuting...\033[0m\n")
    try:
        res = subprocess.run(exec_argv)
    except (OSError, subprocess.SubprocessError):
        print(f"\033[1;31m[!] Could not run: {shlex.join(exec_argv)}\033[0m")
        sys.exit(127)
    sys.exit(res.returncode)


if __name__ == "__main__":
    main()
