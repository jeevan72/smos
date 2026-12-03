#!/usr/bin/env python3
"""Estimate the allocated file bytes reclaimed by a per-user Flatpak removal plan."""

from __future__ import annotations

import argparse
import configparser
import json
import os
import re
import stat
import sys
import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import asdict, dataclass
from itertools import chain
from pathlib import Path


APP_REF = re.compile(r"(?:app|runtime)/[\w.-]+/[\w.-]+/[\w.-]+", re.ASCII)
CHECKSUM = re.compile(r"[a-f0-9]{64}")


class PreviewError(RuntimeError):
    pass


@dataclass(frozen=True)
class InstalledRef:
    ref: str
    origin: str
    commit: str
    installed_bytes: int


@dataclass(frozen=True)
class Preview:
    apps: tuple[str, ...]
    newly_unused_runtimes: tuple[str, ...]
    remove_runtimes: tuple[str, ...]
    app_installed_bytes: int
    planned_installed_bytes: int
    estimated_reclaimed_bytes: int
    estimated_summary_cache_bytes_reclaimed: int
    estimate_seconds: float


def default_root() -> Path:
    override = os.environ.get("FLATPAK_USER_DIR")
    if override:
        return Path(override).expanduser()
    data = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local/share"))
    return data / "flatpak"


def resolve_apps(requests: Iterable[str], installed: Mapping[str, InstalledRef]) -> tuple[str, ...]:
    apps = [ref for ref in installed if ref.startswith("app/")]
    selected: dict[str, None] = {}
    for request in requests:
        matches = [ref for ref in apps if request in (ref, ref.split("/")[1])]
        if not matches:
            raise PreviewError(f"No installed user app matches {request!r}. Use --list to see installed refs.")
        if len(matches) > 1:
            raise PreviewError(f"More than one app ref matches {request!r}. Use one full ref: {', '.join(sorted(matches))}")
        selected[matches[0]] = None
    return tuple(selected)


def newly_unreachable(refs: Mapping[str, str], dropped: set[str], protected_commits: Iterable[str],
                      reachable: Callable[[str], set[tuple[str, str]]]) -> set[tuple[str, str]]:
    """Count only objects made unreachable by this plan, excluding unrelated garbage."""
    retained_commits = {commit for ref, commit in refs.items() if ref not in dropped}
    retained_commits.update(protected_commits)
    removed_commits = {refs[ref] for ref in dropped if ref in refs} - retained_commits
    candidates: set[tuple[str, str]] = set()
    for commit in sorted(removed_commits):
        candidates.update(reachable(commit))
    for commit in sorted(retained_commits):
        if not candidates:
            break
        candidates.difference_update(reachable(commit))
    return candidates


def files_in(directory: Path) -> Iterator[Path]:
    def handle_error(error: OSError) -> None:
        raise error

    for folder, children, files in os.walk(directory, onerror=handle_error, followlinks=False):
        base = Path(folder)
        yield from (base / name for name in files)
        yield from (base / name for name in children if (base / name).is_symlink())


def allocated_bytes(paths: Iterable[Path], *, all_links: bool) -> int:
    """Count allocated bytes once per inode and optionally require every hard link."""
    counts: dict[tuple[int, int], tuple[int, int, int]] = {}
    for path in dict.fromkeys(paths):
        info = path.lstat()
        if not (stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode)):
            continue
        key = (info.st_dev, info.st_ino)
        count, size, links = counts.get(key, (0, info.st_blocks * 512, info.st_nlink))
        if info.st_nlink != links or info.st_blocks * 512 != size:
            raise PreviewError("Files changed during measurement. Retry when Flatpak is idle.")
        counts[key] = (count + 1, size, links)
    return sum(size for count, size, links in counts.values() if not all_links or count == links)


def check_repository(root: Path) -> None:
    if any((root / member).is_symlink() for member in ("repo", "repo/config", "repo/objects", "repo/refs", "app", "runtime")):
        raise PreviewError("The preview requires app, runtime, and repository directories in the same installation.")
    config = configparser.ConfigParser(interpolation=None)
    with (root / "repo/config").open(encoding="utf-8") as handle:
        config.read_file(handle)
    if config.get("core", "mode", fallback="") not in {"bare-user-only", "bare-user"}:
        raise PreviewError("Only bare-user and bare-user-only OSTree repositories are supported.")
    if config.get("core", "parent", fallback="") or config.get("core", "collection-id", fallback=""):
        raise PreviewError("Parent repositories and custom local collection IDs are outside this prototype’s scope.")


class UserInstallation:
    def __init__(self, root: Path) -> None:
        if sys.platform != "linux":
            raise PreviewError("Inspecting a real installation requires Linux. Use --demo to try the model here.")
        check_repository(root)
        try:
            import gi

            gi.require_version("Flatpak", "1.0")
            gi.require_version("OSTree", "1.0")
            from gi.repository import Flatpak, Gio, GLib, OSTree
        except (ImportError, ValueError) as error:
            raise PreviewError("Install python3-gi, gir1.2-flatpak-1.0 and gir1.2-ostree-1.0, then use /usr/bin/python3.") from error

        self.root, self.Flatpak, self.GLib, self.OSTree = root, Flatpak, GLib, OSTree
        try:
            self.installation = Flatpak.Installation.new_for_path(Gio.File.new_for_path(str(root)), True)
            self.repo = OSTree.Repo.new(Gio.File.new_for_path(str(root / "repo")))
            self.repo.open(None)
        except GLib.Error as error:
            raise PreviewError(f"Could not open the installation: {error.message}") from error

    def _ref_name(self, ref) -> str:
        kind = "app" if ref.get_kind() == self.Flatpak.RefKind.APP else "runtime"
        name = "/".join((kind, ref.get_name(), ref.get_arch(), ref.get_branch()))
        if not APP_REF.fullmatch(name) or any(part in {".", ".."} for part in name.split("/")):
            raise PreviewError(f"Unsupported Flatpak ref: {name!r}")
        return name

    def installed(self) -> dict[str, InstalledRef]:
        try:
            inventory = {}
            for installed in self.installation.list_installed_refs(None):
                name = self._ref_name(installed)
                inventory[name] = InstalledRef(name, installed.get_origin(), installed.get_commit(),
                                               installed.get_installed_size())
            return inventory
        except self.GLib.Error as error:
            raise PreviewError(f"Could not list installed Flatpaks: {error.message}") from error

    def _ref_snapshot(self) -> tuple[dict[str, str], frozenset[str]]:
        _, refs = self.repo.list_refs(None, None)
        # Keep mirror roots conservatively, even if an uninstall would remove a stale mirror.
        mirror_dir = self.root / "repo/refs/mirrors"
        if mirror_dir.is_symlink():
            raise PreviewError("A linked OSTree mirror directory is outside this prototype’s scope.")
        mirrors: set[str] = set()
        if mirror_dir.is_dir():
            for path in files_in(mirror_dir):
                if path.is_symlink() or not path.is_file():
                    raise PreviewError("A non-regular OSTree mirror ref is outside this prototype’s scope.")
                checksum = path.read_text(encoding="ascii").strip()
                if not CHECKSUM.fullmatch(checksum):
                    raise PreviewError(f"Invalid mirror ref: {path.name}")
                mirrors.add(checksum)
        return refs, frozenset(mirrors)

    def _reachable(self, commit: str) -> set[tuple[str, str]]:
        _, objects = self.repo.traverse_commit(commit, 0, None)
        result = set()
        for key in objects:
            checksum, kind = self.OSTree.object_name_deserialize(key)
            result.add((checksum, self.OSTree.object_type_to_string(kind)))
        return result

    def _candidate_paths(self, objects: Iterable[tuple[str, str]], planned: Iterable[str]) -> Iterator[Path]:
        for checksum, kind in objects:
            if not CHECKSUM.fullmatch(checksum) or not re.fullmatch(r"[a-z-]+", kind):
                raise PreviewError("OSTree returned an unexpected object name.")
            base = self.root / "repo/objects" / checksum[:2] / checksum[2:]
            path = base.with_suffix(f".{kind}")
            if os.path.lexists(path):  # Partial checkouts can omit this object from local storage.
                yield path
            if kind == "commit":
                metadata = base.with_suffix(".commitmeta")
                if os.path.lexists(metadata):
                    yield metadata
        for ref in planned:
            directory = self.root / ref
            if directory.resolve() != directory or not directory.is_dir():
                raise PreviewError(f"Missing or linked deployment directory for {ref}.")
            yield from files_in(directory)

    def _removed_ref_paths(self, dropped: Iterable[str]) -> Iterator[Path]:
        for ref in dropped:
            remote, separator, name = ref.partition(":")
            if separator:
                if not re.fullmatch(r"[\w.-]+", remote, re.ASCII) or remote in {".", ".."}:
                    raise PreviewError(f"Unexpected OSTree remote name: {remote!r}")
                path = self.root / "repo/refs/remotes" / remote / name
            else:
                path = self.root / "repo/refs/heads" / ref
            if path.parent.resolve() == path.parent and os.path.lexists(path):
                yield path

    def _pruned_summary_paths(self) -> tuple[Path, ...]:
        directory = self.root / "repo/tmp/cache/summaries"
        if not directory.is_dir() or directory.resolve() != directory:
            return ()
        # OSTree keeps a summary and its .sig only when their base name equals
        # a configured remote. Flatpak's .idx and .sub files do not match.
        remotes = set(self.repo.remote_list())
        pruned = tuple(path for path in sorted(directory.iterdir()) if path.name.removesuffix(".sig") not in remotes)
        if any(path.is_dir() and not path.is_symlink() for path in pruned):
            return ()  # OSTree's unlink cannot remove an unexpected directory.
        return pruned

    def _removed_export_links(self, apps: tuple[str, ...], inventory: Mapping[str, InstalledRef]) -> Iterator[Path]:
        directory = self.root / "exports"
        if not directory.is_dir() or directory.resolve() != directory:
            return
        # A retained branch could supply the export after the uninstall.
        retained_ids = {ref.split("/")[1] for ref in inventory if ref.startswith("app/") and ref not in apps}
        removed_roots = tuple(self.root / ref for ref in apps if ref.split("/")[1] not in retained_ids)
        for path in files_in(directory):
            if not path.is_symlink():
                continue
            try:
                target = path.resolve(strict=True)
            except FileNotFoundError:
                yield path  # Flatpak also removes exports that were already dangling.
                continue
            except (OSError, RuntimeError):
                continue
            if any(target.is_relative_to(root) for root in removed_roots):
                yield path

    def preview(self, requested: Iterable[str], include_unused: bool = False) -> Preview:
        start = time.perf_counter()
        try:
            inventory = self.installed()
            if not any(ref.startswith("app/") for ref in inventory):
                raise PreviewError("No apps are installed in this per-user Flatpak installation.")
            apps = resolve_apps(requested, inventory)
            snapshot = self._ref_snapshot()
            refs, mirror_commits = snapshot
            options = self.GLib.Variant("a{sv}", {"exclude-refs": self.GLib.Variant("as", list(apps))})
            unused_before = {self._ref_name(ref) for ref in self.installation.list_unused_refs(None, None)}
            unused_after = {self._ref_name(ref) for ref in
                            self.installation.list_unused_refs_with_options(None, None, options, None)}
            newly_unused = tuple(sorted(ref for ref in unused_after - unused_before
                                        if ref in inventory and ref.startswith("runtime/")))
            runtimes = newly_unused if include_unused else ()
            planned = (*apps, *runtimes)
            dropped = set()
            for name in planned:
                installed = inventory[name]
                deploy_ref = f"deploy/{name}"
                if deploy_ref in refs and refs[deploy_ref] != installed.commit:
                    raise PreviewError(f"Deployment changed for {name}. Retry when Flatpak is idle.")
                origin_ref = f"{installed.origin}:{name}" if installed.origin else name
                if deploy_ref not in refs and refs.get(origin_ref) != installed.commit:
                    raise PreviewError(f"Could not match the deployed commit for {name} to its OSTree ref.")
                dropped.update((deploy_ref, origin_ref))
            # Protect deployed commits even on installations lacking a deploy ref for them.
            protected = {item.commit for name, item in inventory.items() if name not in planned}
            candidates = newly_unreachable(refs, dropped, protected | mirror_commits, self._reachable)
            package_paths = tuple(chain(self._candidate_paths(candidates, planned),
                                        self._removed_ref_paths(dropped & refs.keys()),
                                        self._removed_export_links(apps, inventory)))
            cache_paths = self._pruned_summary_paths()
            package_bytes = allocated_bytes(package_paths, all_links=True)
            estimate = allocated_bytes((*package_paths, *cache_paths), all_links=True) if cache_paths else package_bytes
            if (snapshot != self._ref_snapshot() or inventory != self.installed()
                    or cache_paths != self._pruned_summary_paths()):
                raise PreviewError("The installation changed during the preview. Retry when Flatpak is idle.")
        except self.GLib.Error as error:
            raise PreviewError(f"Could not inspect Flatpak storage: {error.message}") from error
        return Preview(apps, newly_unused, runtimes, sum(inventory[ref].installed_bytes for ref in apps),
                       sum(inventory[ref].installed_bytes for ref in planned), estimate, estimate - package_bytes,
                       time.perf_counter() - start)


def demo(requests: list[str], include_unused: bool) -> Preview:
    a = "app/org.simplemode.DemoA/x86_64/stable"
    b = "app/org.simplemode.DemoB/x86_64/stable"
    runtime = "runtime/org.simplemode.Platform/x86_64/stable"
    sizes_mb = {a: 120, b: 180, runtime: 800}
    inventory = {ref: InstalledRef(ref, "demo", ref, mb * 1_000_000) for ref, mb in sizes_mb.items()}
    selected = resolve_apps(requests or [a, b], inventory)
    unused = (runtime,) if set(selected) == {a, b} else ()
    runtimes = unused if include_unused else ()
    planned = (*selected, *runtimes)
    objects = {a: {("a", "file"), ("shared", "file")}, b: {("b", "file"), ("shared", "file")},
               runtime: {("platform", "file")}}
    weights = {"a": 100, "b": 160, "shared": 20, "platform": 800}
    reclaimed = newly_unreachable({ref: ref for ref in inventory}, set(planned), (), objects.__getitem__)
    return Preview(selected, unused, runtimes, sum(inventory[ref].installed_bytes for ref in selected),
                   sum(inventory[ref].installed_bytes for ref in planned),
                   sum(weights[name] * 1_000_000 for name, _ in reclaimed), 0, 0.0)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("apps", nargs="*", help="exact app ID or full installed app ref")
    parser.add_argument("--root", type=Path, default=default_root(), help="per-user Flatpak installation directory")
    parser.add_argument("--list", action="store_true", help="list user-installed app refs")
    parser.add_argument("--demo", action="store_true", help="use fictional apps and storage sizes")
    parser.add_argument("--include-unused", action="store_true", help="also count runtimes made unused by this plan")
    parser.add_argument("--json", action="store_true", help="emit a machine-readable result")
    args = parser.parse_args()
    if args.list and (args.apps or args.demo or args.include_unused):
        parser.error("--list cannot be combined with app IDs, --demo, or --include-unused")
    if not (args.apps or args.list or args.demo):
        parser.error("provide at least one app ID, or use --list or --demo")

    try:
        if args.demo:
            result = demo(args.apps, args.include_unused)
        else:
            root = args.root.resolve()
            if not (root / "repo/config").is_file():
                if args.list and not (root / "repo").exists():
                    print("[]" if args.json else "No per-user Flatpak installation found.")
                    return 0
                raise PreviewError(f"No per-user Flatpak repository found at {root}. Use --demo to try the preview.")
            installation = UserInstallation(root)
            if args.list:
                apps = sorted(ref for ref in installation.installed() if ref.startswith("app/"))
                print(json.dumps(apps) if args.json else "\n".join(apps) or "No per-user Flatpak apps installed.")
                return 0
            result = installation.preview(args.apps, args.include_unused)
    except (PreviewError, OSError, ValueError, configparser.Error) as error:
        print(f"Flatpak preview: {error}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps({"demo": args.demo, "app_data_preserved": True, **asdict(result)}, indent=2))
    else:
        if args.demo:
            print("Demo using fictional apps and storage sizes.")
        print(f"Estimated space recovered: {result.estimated_reclaimed_bytes / 1_000_000:,.2f} MB")
        if result.estimated_summary_cache_bytes_reclaimed:
            print(f"Includes summary-cache cleanup: {result.estimated_summary_cache_bytes_reclaimed / 1_000_000:,.2f} MB")
        print(f"Reported installed size for this plan: {result.planned_installed_bytes / 1_000_000:,.2f} MB")
        print("Selected apps:", ", ".join(result.apps))
        print("Newly unused runtimes/extensions:", ", ".join(result.newly_unused_runtimes) or "none")
        print("Runtime cleanup included:", "yes" if args.include_unused else "no")
        print("App data is excluded from the plan.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
