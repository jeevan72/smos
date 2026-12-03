import json
import os
from pathlib import Path
from stat import S_IFREG
from types import SimpleNamespace

import pytest

from tools import benchmark_flatpak_space as benchmark
from tools.flatpak_space import InstalledRef, PreviewError, UserInstallation, allocated_bytes, demo, newly_unreachable, resolve_apps


def test_repository_prediction_excludes_shared_and_unrelated_objects():
    refs = {"remove-a": "a", "remove-b": "b", "keep": "k", "alias": "b"}
    objects = {
        "a": {("a", "file"), ("shared", "file"), ("mirror", "file")},
        "b": {("b", "file"), ("shared", "file")},
        "k": {("shared", "file")},
        "m": {("mirror", "file")},
        "old": {("already-orphaned", "file")},
    }
    assert newly_unreachable(refs, {"remove-a", "remove-b"}, {"m"}, objects.__getitem__) == {("a", "file")}
    assert newly_unreachable(refs, {"remove-a", "remove-b", "alias"}, {"m"}, objects.__getitem__) == {
        ("a", "file"), ("b", "file"),
    }


def test_counts_allocated_blocks_only_when_all_candidate_hard_links_go_away(monkeypatch):
    objects = {
        "repo": (10, 2, 16),
        "app": (10, 2, 16),
        "externally-linked": (20, 2, 32),
        "unique": (30, 1, 8),
    }

    def lstat(path):
        inode, links, blocks = objects[path.name]
        return SimpleNamespace(st_ino=inode, st_nlink=links, st_blocks=blocks, st_dev=1, st_mode=S_IFREG)

    monkeypatch.setattr(Path, "lstat", lstat)
    assert allocated_bytes(map(Path, objects), all_links=True) == (16 + 8) * 512
    assert allocated_bytes(map(Path, objects), all_links=False) == (16 + 32 + 8) * 512
    assert allocated_bytes([Path("app"), Path("app")], all_links=True) == 0


def test_app_ids_match_exactly_and_require_a_full_ref_when_ambiguous():
    refs = ["app/org.test.App/x86_64/stable", "app/org.test.App/x86_64/beta", "runtime/org.test.App/x86_64/stable"]
    inventory = {ref: InstalledRef(ref, "remote", "commit", 1) for ref in refs}
    with pytest.raises(PreviewError, match="More than one"):
        resolve_apps(["org.test.App"], inventory)
    with pytest.raises(PreviewError, match="No installed"):
        resolve_apps(["App"], inventory)
    with pytest.raises(PreviewError, match="No installed"):
        resolve_apps([refs[2]], inventory)
    assert resolve_apps([refs[1], refs[1]], inventory) == (refs[1],)


def test_demo_shows_group_effect_and_keeps_cleanup_opt_in():
    one = demo(["org.simplemode.DemoA"], True)
    both = demo([], False)
    cleanup = demo([], True)
    assert one.estimated_reclaimed_bytes == 100_000_000 and not one.newly_unused_runtimes
    assert both.estimated_reclaimed_bytes == 280_000_000 and both.newly_unused_runtimes
    assert cleanup.estimated_reclaimed_bytes == 1_080_000_000
    assert cleanup.planned_installed_bytes == 1_100_000_000


def test_plan_uses_only_newly_unused_refs_and_protects_other_deployments(monkeypatch, tmp_path):
    app, remaining = "app/org.test.One/x86_64/main", "app/org.test.Two/x86_64/main"
    runtime, already_unused = "runtime/org.test.Platform/x86_64/main", "runtime/org.test.Old/x86_64/main"
    inventory = {ref: InstalledRef(ref, "remote", ref, 10) for ref in (app, remaining, runtime, already_unused)}
    repository = {f"deploy/{ref}": ref for ref in inventory}
    repository.update({f"remote:{ref}": ref for ref in inventory})
    instance = object.__new__(UserInstallation)
    instance.root = tmp_path
    instance.GLib = SimpleNamespace(Variant=lambda _kind, value: value, Error=RuntimeError)
    instance.installed = lambda: inventory
    instance._ref_snapshot = lambda: (repository, frozenset())
    instance._ref_name = lambda ref: ref
    instance._reachable = lambda commit: {(commit, "file"), ("shared", "file")}

    def unused_with_options(_arch, _metadata, options, _cancellable):
        assert options == {"exclude-refs": [app]}
        return [already_unused, runtime]

    instance.installation = SimpleNamespace(
        list_unused_refs=lambda *_: [already_unused],
        list_unused_refs_with_options=unused_with_options,
    )

    def candidate_paths(objects, planned):
        assert objects == {(ref, "file") for ref in planned}
        assert planned in ((app,), (app, runtime))
        return ()

    instance._candidate_paths = candidate_paths
    result = instance.preview([app])
    assert result.newly_unused_runtimes == (runtime,) and result.remove_runtimes == ()
    assert result.planned_installed_bytes == 10
    with_cleanup = instance.preview([app], True)
    assert with_cleanup.remove_runtimes == (runtime,) and with_cleanup.planned_installed_bytes == 20


def test_summary_cleanup_keeps_configured_remote_summaries(tmp_path):
    cache = tmp_path / "repo/tmp/cache/summaries"
    cache.mkdir(parents=True)
    keep = {"flathub", "flathub.sig", "another-remote", "another-remote.sig"}
    remove = {"flathub.idx", "flathub.idx.sig", "flathub-x86_64-abc.sub", "stale", "stale.sig"}
    for name in keep | remove:
        (cache / name).touch()
    instance = object.__new__(UserInstallation)
    instance.root = tmp_path.resolve()
    instance.repo = SimpleNamespace(remote_list=lambda: ["flathub", "another-remote"])
    assert {path.name for path in instance._pruned_summary_paths()} == remove
    assert {path.name for path in cache.iterdir()} == keep | remove
    (cache / "unexpected-directory").mkdir()
    assert instance._pruned_summary_paths() == ()


def test_ref_paths_include_only_exact_local_and_remote_entries(tmp_path):
    instance = object.__new__(UserInstallation)
    instance.root = tmp_path.resolve()
    ref = "app/org.test.One/x86_64/main"
    head = instance.root / f"repo/refs/heads/deploy/{ref}"
    remote = instance.root / f"repo/refs/remotes/test/{ref}"
    for path in (head, remote):
        path.parent.mkdir(parents=True)
        path.touch()
    assert set(instance._removed_ref_paths([f"deploy/{ref}", f"test:{ref}", f"other:{ref}"])) == {head, remote}


def test_exports_follow_selected_deployments_and_keep_alternate_branches(tmp_path):
    instance = object.__new__(UserInstallation)
    instance.root = tmp_path.resolve()
    app, alternate = "app/org.test.One/x86_64/main", "app/org.test.One/x86_64/beta"
    remaining = "app/org.test.Two/x86_64/main"
    inventory = {ref: InstalledRef(ref, "test", "commit", 0) for ref in (app, remaining)}
    exports = instance.root / "exports"
    exports.mkdir()
    for ref in inventory:
        deployment = instance.root / ref
        deployment.mkdir(parents=True)
        (deployment / "payload").touch()
    for name, target in (("selected", app), ("remaining", remaining), ("dangling", "missing")):
        try:
            (exports / name).symlink_to(os.path.relpath(instance.root / target / "payload", exports))
        except OSError as error:
            pytest.skip(f"File symlinks are unavailable: {error}")

    assert {path.name for path in instance._removed_export_links((app,), inventory)} == {"selected", "dangling"}
    inventory[alternate] = InstalledRef(alternate, "test", "commit", 0)
    assert {path.name for path in instance._removed_export_links((app,), inventory)} == {"dangling"}


def test_benchmark_refuses_to_uninstall_if_flatpak_resolves_outside_copy(monkeypatch, tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    ref = "app/org.test.One/x86_64/main"
    flushed = []

    def run(argv, **kwargs):
        if argv[0] == "cp":
            Path(argv[-1]).mkdir()
            return ""
        if argv[0] == benchmark.sys.executable:
            assert flushed == [True]
            return json.dumps({"apps": [ref], "remove_runtimes": []})
        assert "info" in argv, "Unexpected uninstall after a failed copy check"
        assert Path(kwargs["env"]["FLATPAK_USER_DIR"]).is_relative_to(scratch)
        return str(source / ref)

    monkeypatch.setattr(benchmark, "run", run)
    monkeypatch.setattr(benchmark, "check_repository", lambda _: None)
    monkeypatch.setattr(benchmark.os, "sync", lambda: flushed.append(True), raising=False)
    with pytest.raises(PreviewError, match="disposable installation"):
        benchmark.benchmark_case(source, scratch, [ref], False)
    assert list(scratch.iterdir()) == []
