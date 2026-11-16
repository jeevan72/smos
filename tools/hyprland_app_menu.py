#!/usr/bin/env python3
"""Toggle the original Fuzzel app menu, preserving separate dmenu dialogs."""

import fcntl
import os
from pathlib import Path
import signal
import subprocess


def main() -> int:
    runtime = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
    with (runtime / "simplemode-app-menu.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        result = subprocess.run(
            ["pgrep", "-u", str(os.getuid()), "-x", "fuzzel"],
            capture_output=True, text=True, check=False,
        )
        closed = False
        for value in result.stdout.split():
            pid = int(value)
            try:
                args = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
                if not args[0]:
                    continue  # Exited processes may remain unreaped briefly.
                if b"--dmenu" in args or b"-d" in args or any(arg.startswith(b"--dmenu=") for arg in args):
                    continue
                os.kill(pid, signal.SIGTERM)
                closed = True
            except (ProcessLookupError, FileNotFoundError):
                continue
        if not closed:
            subprocess.Popen(["fuzzel"], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
