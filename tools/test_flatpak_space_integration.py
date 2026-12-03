"""Exercise the preview against real Flatpak uninstalls with an offline fixture."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from tools.benchmark_flatpak_space import benchmark_case, run


@unittest.skipUnless(sys.platform == "linux" and shutil.which("flatpak"), "requires Linux with Flatpak and GI bindings")
class FlatpakSpaceIntegrationTest(unittest.TestCase):
    def test_shared_files_and_runtime(self) -> None:
        # Use the Linux home filesystem even if the checkout is on a Windows share in WSL.
        with tempfile.TemporaryDirectory(prefix="smos-flatpak-fixture-", dir=Path.home()) as work:
            root = Path(work)
            user_install = root / "installation"
            home = root / "home"
            home.mkdir()
            (root / "run").mkdir(mode=0o700)
            environment = {
                **os.environ, "HOME": str(home), "FLATPAK_USER_DIR": str(user_install),
                "XDG_CONFIG_HOME": str(home / "config"), "XDG_CACHE_HOME": str(home / "cache"),
                "XDG_DATA_HOME": str(home / "share"), "XDG_RUNTIME_DIR": str(root / "run"), "LC_ALL": "C",
            }

            def flatpak(*args: str) -> str:
                return run(["flatpak", *args], env=environment, cwd=root)

            remote = str(root / "repo")
            arch = flatpak("--default-arch")
            runtime = "org.simplemode.SpaceTest.Platform"
            apps = ["org.simplemode.SpaceTest.First", "org.simplemode.SpaceTest.Second"]
            runtime_build = root / "runtime-build"
            (runtime_build / "files").mkdir(parents=True)
            (runtime_build / "usr").mkdir()
            (runtime_build / "metadata").write_text(f"[Runtime]\nname={runtime}\n", encoding="utf-8")
            (runtime_build / "usr/runtime-data").write_bytes(b"r" * (1024 * 1024))
            (runtime_build / "usr/directory-link").symlink_to("/usr", target_is_directory=True)
            flatpak("build-export", "--no-update-summary", "--disable-sandbox", "--runtime", remote, str(runtime_build), "stable")

            for index, app in enumerate(apps, start=1):
                build = root / app
                (build / "files").mkdir(parents=True)
                (build / "metadata").write_text(
                    f"[Application]\nname={app}\nruntime={runtime}/{arch}/stable\nsdk={runtime}/{arch}/stable\n",
                    encoding="utf-8",
                )
                (build / "files/shared").write_bytes(b"s" * (512 * 1024))
                (build / "files/unique").write_bytes(bytes([index]) * (256 * 1024))
                desktop = build / "files/share/applications" / f"{app}.desktop"
                desktop.parent.mkdir(parents=True)
                desktop.write_text(f"[Desktop Entry]\nType=Application\nName={app}\nExec=sample\n", encoding="utf-8")
                flatpak("build-finish", str(build))
                flatpak("build-export", "--no-update-summary", "--disable-sandbox", remote, str(build), "stable")

            flatpak("build-update-repo", remote)
            flatpak("remote-add", "--user", "--no-gpg-verify", "space-test-local", remote)
            flatpak("install", "--user", "--noninteractive", "--assumeyes", "space-test-local", *apps)

            summaries = user_install / "repo/tmp/cache/summaries"
            summaries.mkdir(parents=True, exist_ok=True)
            evicted_summary = summaries / f"space-test-local-{arch}-example.sub"
            kept_summary = summaries / "space-test-local.sig"
            evicted_summary.write_bytes(b"s" * (512 * 1024))
            kept_summary.write_bytes(b"k" * (128 * 1024))
            cache_bytes = sum(path.stat().st_blocks * 512 for path in summaries.iterdir()
                              if path.name.removesuffix(".sig") != "space-test-local")

            first = benchmark_case(user_install, root, apps[:1], include_unused=True)
            both = benchmark_case(user_install, root, apps, include_unused=False)
            cleanup = benchmark_case(user_install, root, apps, include_unused=True)
            self.assertEqual(first["remove_runtimes"], [])
            self.assertEqual(both["remove_runtimes"], [])
            self.assertEqual(cleanup["remove_runtimes"], [f"runtime/{runtime}/{arch}/stable"])
            self.assertGreater(cleanup["estimated_reclaimed_bytes"] - both["estimated_reclaimed_bytes"], 1024 * 1024 - 1)
            for record in (first, both, cleanup):
                self.assertEqual(record["estimated_summary_cache_bytes_reclaimed"], cache_bytes)
                self.assertGreater(record["actual_allocated_file_bytes_recovered"], 0)
                self.assertLess(abs(record["prediction_signed_error_bytes"]), 64 * 1024)
                print(f"{len(record['apps'])} apps, {len(record['remove_runtimes'])} runtimes: "
                      f"estimate={record['estimated_reclaimed_bytes']} B, "
                      f"actual={record['actual_allocated_file_bytes_recovered']} B, "
                      f"installed-size baseline={record['planned_installed_bytes']} B")
            installed_ids = flatpak("list", "--user", "--app", "--columns=application").splitlines()
            self.assertEqual(set(installed_ids), set(apps))
            self.assertTrue(evicted_summary.is_file() and kept_summary.is_file())


if __name__ == "__main__":
    unittest.main()
