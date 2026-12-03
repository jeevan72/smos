#!/usr/bin/env python3
"""Compare Flatpak storage predictions with uninstalls in disposable copies."""

from __future__ import annotations

import argparse
import configparser
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    from .flatpak_space import PreviewError, UserInstallation, allocated_bytes, check_repository, default_root, files_in
except ImportError:
    from flatpak_space import PreviewError, UserInstallation, allocated_bytes, check_repository, default_root, files_in


def run(argv: list[str], *, env: dict[str, str] | None = None, cwd: Path | None = None) -> str:
    result = subprocess.run(argv, env=env, cwd=cwd, capture_output=True, text=True, check=False, timeout=600)
    if result.returncode:
        detail = result.stderr.strip() or result.stdout.strip()
        raise PreviewError(f"{argv[0]} exited with status {result.returncode}: {detail}")
    return result.stdout.strip()


def available_bytes(path: Path) -> int:
    entry = os.statvfs(path)
    return entry.f_bavail * entry.f_frsize


def benchmark_case(source: Path, scratch: Path, requested: list[str], include_unused: bool) -> dict:
    with tempfile.TemporaryDirectory(prefix="smos-flatpak-space-", dir=scratch) as work:
        sandbox = Path(work).resolve()
        copy = sandbox / "installation"
        home = sandbox / "home"
        home.mkdir()
        # Copy the whole installation in one invocation to preserve internal hard links.
        run(["cp", "-a", "--reflink=never", "--", str(source), str(copy)])
        check_repository(copy)
        # Flatpak writes through these control paths. Reject external links there;
        # symlinks inside application payloads are removed as entries by Flatpak.
        for member in ("repo", "exports", "app", "runtime", "appstream", ".removed"):
            base = copy / member
            if base.is_symlink():
                raise PreviewError(f"A cloned Flatpak control directory is a link: {member}")
            if not base.exists():
                continue
            for folder, directories, files in os.walk(base, followlinks=False):
                relative = Path(folder).relative_to(base)
                if relative.parts and relative.parts[-1] == "files" and member in {"app", "runtime"}:
                    directories.clear()
                    continue
                for name in (*directories, *files):
                    path = Path(folder) / name
                    # An object symlink may point to a directory; os.walk lists
                    # that entry among directories but never follows it here.
                    if (member == "repo" and len(relative.parts) == 2 and relative.parts[0] == "objects"
                            and re.fullmatch(r"[a-f0-9]{2}", relative.parts[1])
                            and re.fullmatch(r"[a-f0-9]{62}\.file", name)):
                        continue
                    if path.is_symlink() and not path.resolve().is_relative_to(copy):
                        raise PreviewError(f"A cloned Flatpak control path points outside the copy: {path.relative_to(copy)}")
        env = {
            **os.environ, "HOME": str(home), "FLATPAK_USER_DIR": str(copy),
            "XDG_DATA_HOME": str(home / "share"), "XDG_CACHE_HOME": str(home / "cache"),
            "XDG_CONFIG_HOME": str(home / "config"), "XDG_STATE_HOME": str(home / "state"),
            "XDG_RUNTIME_DIR": str(sandbox / "run"), "LC_ALL": "C",
        }
        (sandbox / "run").mkdir(mode=0o700)
        # ext4 can assign blocks after cp exits. Measure the settled copy so
        # two paths to one inode report the same allocated size during preview.
        os.sync()
        # Run the predictor in the same environment, since Flatpak uses GLib’s cached user directories.
        preview_cli = Path(__file__).with_name("flatpak_space.py").resolve()
        preview_flags = ["--include-unused"] if include_unused else []
        prediction = json.loads(run([sys.executable, str(preview_cli), "--root", str(copy), "--json",
                                     *preview_flags, "--", *requested], env=env, cwd=sandbox))
        # Confirm that Flatpak resolves the requested refs inside the disposable copy.
        expected = {*prediction["apps"], *prediction["remove_runtimes"]}
        for ref in sorted(expected):
            location = run(["flatpak", "--user", "info", "--show-location", "--", ref], env=env, cwd=sandbox)
            if not location or not Path(location).resolve().is_relative_to(copy):
                raise PreviewError(f"Flatpak did not resolve {ref} to the disposable installation.")
        inventory = UserInstallation(copy).installed()
        before_storage = allocated_bytes(files_in(copy), all_links=False)
        os.sync()
        before_free = available_bytes(copy)
        uninstall = ["flatpak", "--user", "uninstall", "--assumeyes", "--noninteractive", "--no-related", "--"]
        run([*uninstall, *prediction["apps"]], env=env, cwd=sandbox)
        if prediction["remove_runtimes"]:
            run([*uninstall, *prediction["remove_runtimes"]], env=env, cwd=sandbox)
        os.sync()
        change_free = available_bytes(copy) - before_free
        change_storage = before_storage - allocated_bytes(files_in(copy), all_links=False)
        after_refs = set(UserInstallation(copy).installed())
        before_refs = set(inventory)
        if before_refs - after_refs != expected or after_refs - before_refs:
            raise PreviewError("Flatpak’s actual removals differed from the plan. This case cannot be compared.")
        return {
            **prediction,
            "planned_ref_commits": {ref: inventory[ref].commit for ref in sorted(expected)},
            "actual_allocated_file_bytes_recovered": change_storage,
            "observed_filesystem_free_bytes_delta": change_free,
            "installed_size_signed_error_bytes": prediction["planned_installed_bytes"] - change_storage,
            "prediction_signed_error_bytes": prediction["estimated_reclaimed_bytes"] - change_storage,
        }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=default_root(), help="per-user installation to copy")
    parser.add_argument("--scratch", type=Path, default=Path(tempfile.gettempdir()), help="directory for disposable copies")
    parser.add_argument("--case", nargs="+", action="append", required=True, metavar="APP", help="removal plan, repeatable")
    parser.add_argument("--include-unused", action="store_true", help="also remove runtimes newly unused in each plan")
    args = parser.parse_args()
    try:
        if sys.platform != "linux":
            raise PreviewError("The uninstall benchmark requires Linux and a populated Flatpak installation.")
        source, scratch = args.source.resolve(strict=True), args.scratch.resolve(strict=True)
        if not scratch.is_dir() or scratch.is_relative_to(source):
            raise PreviewError("The scratch directory must be a directory outside the source installation.")
        check_repository(source)
        version = run(["flatpak", "--version"])
        filesystem = run(["findmnt", "-n", "-o", "FSTYPE", "--target", str(scratch)])
        records = [benchmark_case(source, scratch, case, args.include_unused) for case in args.case]
    except (PreviewError, OSError, ValueError, configparser.Error, subprocess.TimeoutExpired) as error:
        print(f"Flatpak benchmark: {error}", file=sys.stderr)
        return 1
    print(json.dumps({"flatpak": version, "kernel": platform.release(), "filesystem": filesystem,
                      "filesystem_bytes_per_block": os.statvfs(scratch).f_frsize,
                      "include_newly_unused": args.include_unused, "cases": records}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
