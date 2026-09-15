"""Offline packaging checks; installer tests substitute pip/venv and Ollama."""

import gzip
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import textwrap
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[1]


def run(*args, **kwargs):
    return subprocess.run(args, text=True, capture_output=True, timeout=30, **kwargs)


@pytest.mark.parametrize("script", ["install.sh", "scripts/build_deb.sh", "scripts/build_binary.sh"])
def test_shell_syntax_and_help(script, tmp_path):
    assert run("bash", "-n", str(ROOT / script)).returncode == 0
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path / "absent")}
    result = run("bash", str(ROOT / script), "--help", env=env, cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert "Usage:" in result.stdout
    assert not list(tmp_path.iterdir())


def test_piped_help_without_home(tmp_path):
    result = run("bash", "-s", "--", "--help", input=(ROOT / "install.sh").read_text(), env={"PATH": os.environ["PATH"]}, cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert not list(tmp_path.iterdir())


@pytest.fixture
def installer_env(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    commands = tmp_path / "commands"
    commands.mkdir()
    fake_python = commands / "python3"
    fake_python.write_text(f"#!{sys.executable}\n" + textwrap.dedent('''\
        import os
        from pathlib import Path
        import sys
        if sys.argv[1:3] == ['-m', 'venv']:
            bin_dir = Path(sys.argv[3]) / 'bin'
            bin_dir.mkdir(parents=True, exist_ok=True)
            for name in ('python', 'aie'):
                script = bin_dir / name
                script.write_text('#!/bin/sh\\nprintf "%s\\\\n" "$@" >> "$AIE_TEST_CALLS"\\n')
                script.chmod(0o755)
        else:
            os.execv(os.environ['AIE_TEST_PYTHON'], [os.environ['AIE_TEST_PYTHON'], *sys.argv[1:]])
        '''))
    fake_python.chmod(0o755)
    ollama = commands / "ollama"
    ollama.write_text('#!/bin/sh\nprintf "ollama %s\\n" "$*" >> "$AIE_TEST_CALLS"\nexit "${AIE_TEST_OLLAMA_STATUS:-0}"\n')
    ollama.chmod(0o755)
    return {
        **os.environ,
        "HOME": str(home),
        "SHELL": "/bin/bash",
        "PATH": str(commands) + os.pathsep + os.environ["PATH"],
        "AIE_TEST_PYTHON": sys.executable,
        "AIE_TEST_CALLS": str(tmp_path / "calls"),
    }


def test_install_prefix_path_and_uninstall_preserve_data(installer_env, tmp_path):
    env = installer_env
    prefix = tmp_path / "space ' dollar$ back`tick $(touch PWNED)"
    args = ("bash", str(ROOT / "install.sh"), "--prefix", str(prefix), "--non-interactive")
    for _ in range(2):
        result = run(*args, env=env, input="", cwd=tmp_path)
        assert result.returncode == 0, result.stderr
    calls = Path(env["AIE_TEST_CALLS"]).read_text()
    assert str(ROOT) in calls
    assert "--index-mandb" not in calls
    assert "ollama pull" not in calls
    for name in (".bashrc", ".profile"):
        rc = Path(env["HOME"]) / name
        assert rc.read_text().count("# AIE PATH") == 1
        result = run("/bin/sh", "-c", '. "$1"; . "$1"; printf "%s" "$PATH"', "sh", str(rc), env={**env, "PATH": "/usr/bin:/bin"}, cwd=tmp_path)
        assert result.returncode == 0, result.stderr
        assert result.stdout == f"{prefix}/bin:/usr/bin:/bin"
    assert not (tmp_path / "PWNED").exists()
    knowledge = prefix / "share/aie/knowledge.db"
    knowledge.write_text("user knowledge")
    config = Path(env["HOME"]) / ".config/aie/config.json"
    config.parent.mkdir(parents=True)
    config.write_text('{"model": "keep"}')
    result = run(*args, "--uninstall", env=env, input="")
    assert result.returncode == 0, result.stderr
    assert not (prefix / "share/aie/venv").exists()
    assert not (prefix / "bin/aie").is_symlink()
    assert knowledge.read_text() == "user knowledge"
    assert config.read_text() == '{"model": "keep"}'
    assert (Path(env["HOME"]) / ".bashrc").exists()


@pytest.mark.parametrize("piped", [True, False])
def test_standalone_uses_pypi_and_explicit_setup(installer_env, tmp_path, piped):
    script = (ROOT / "install.sh").read_text()
    args = ["--non-interactive", "--no-modify-path", "--setup", "--pull-model", "test:tiny"]
    if piped:
        result = run("bash", "-s", "--", *args, input=script, env=installer_env, cwd=ROOT)
    else:
        standalone = tmp_path / "install.sh"
        standalone.write_text(script)
        result = run("bash", str(standalone), *args, input="", env=installer_env, cwd=ROOT)
    assert result.returncode == 0, result.stderr
    calls = Path(installer_env["AIE_TEST_CALLS"]).read_text().splitlines()
    assert "aie" in calls
    assert str(ROOT) not in calls
    assert "--index-mandb" in calls
    assert "ollama pull test:tiny" in calls
    assert not (Path(installer_env["HOME"]) / ".profile").exists()


def test_uninstall_leaves_foreign_files(installer_env):
    prefix = Path(installer_env["HOME"]) / ".local"
    venv = prefix / "share/aie/venv"
    venv.mkdir(parents=True)
    (venv / "keep").write_text("foreign venv")
    link = prefix / "bin/aie"
    link.parent.mkdir()
    link.write_text("foreign command")
    result = run("bash", str(ROOT / "install.sh"), "--uninstall", env=installer_env)
    assert result.returncode == 0, result.stderr
    assert link.read_text() == "foreign command"
    assert (venv / "keep").read_text() == "foreign venv"
    result = run("bash", str(ROOT / "install.sh"), "--non-interactive", env=installer_env)
    assert result.returncode != 0
    assert "Refusing" in result.stderr


def test_model_pull_requires_available_ollama(installer_env):
    result = run("bash", str(ROOT / "install.sh"), "--non-interactive", "--no-modify-path", "--pull-model", "test:tiny", env={**installer_env, "AIE_TEST_OLLAMA_STATUS": "1"})
    assert result.returncode != 0
    assert "Model not pulled" in result.stderr
    assert "ollama pull" not in Path(installer_env["AIE_TEST_CALLS"]).read_text()


def test_knowledge_pack_measured_and_searchable(tmp_path):
    output = tmp_path / "core.db.gz"
    result = run(sys.executable, str(ROOT / "scripts/build_knowledge_pack.py"), "--output", str(output))
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["gzip_bytes"] == output.stat().st_size
    assert report["sha256"] == hashlib.sha256(output.read_bytes()).hexdigest()
    database = tmp_path / "unpacked.db"
    database.write_bytes(gzip.decompress(output.read_bytes()))
    assert report["database_bytes"] == database.stat().st_size
    with sqlite3.connect(database) as conn:
        schema = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'docs'").fetchone()[0]
        assert "source UNINDEXED, url UNINDEXED" in schema
        assert conn.execute("SELECT count(*) FROM docs").fetchone()[0] == report["records"]
        assert conn.execute("SELECT count(*) FROM docs WHERE docs MATCH 'wifi'").fetchone()[0] > 0
    assert report["records"] == len(list((ROOT / "src/aie/knowledge").glob("*.md")))
    retry = run(sys.executable, str(ROOT / "scripts/build_knowledge_pack.py"), "--output", str(output))
    assert retry.returncode != 0


def test_pack_exports_committed_wal_and_no_other_tables(tmp_path):
    database = tmp_path / "host.db"
    with sqlite3.connect(database) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("CREATE VIRTUAL TABLE docs USING fts5(title, content, source, url)")
        conn.execute("INSERT INTO docs VALUES ('test', 'linux', 'local', '')")
        conn.execute("CREATE TABLE private_config(secret)")
        conn.commit()
        output = tmp_path / "expanded.db.gz"
        result = run(sys.executable, str(ROOT / "scripts/build_knowledge_pack.py"), "--database", str(database), "--output", str(output))
        assert result.returncode == 0, result.stderr
    unpacked = tmp_path / "unpacked.db"
    unpacked.write_bytes(gzip.decompress(output.read_bytes()))
    with sqlite3.connect(unpacked) as conn:
        assert conn.execute("SELECT count(*) FROM docs").fetchone()[0] == 1
        assert not conn.execute("SELECT name FROM sqlite_master WHERE name = 'private_config'").fetchall()


@pytest.mark.skipif(not shutil.which("dpkg-deb"), reason="dpkg-deb unavailable")
def test_deb_build_and_contents(tmp_path):
    result = run("bash", str(ROOT / "scripts/build_deb.sh"), str(tmp_path))
    assert result.returncode == 0, result.stderr
    deb, = tmp_path.glob("*.deb")
    info = run("dpkg-deb", "--field", str(deb))
    assert "Architecture: all" in info.stdout
    assert "python3-rich (>= 13.3.1)" in info.stdout
    assert "python3-rapidfuzz (>= 2.13.7)" in info.stdout
    extract = tmp_path / "extract"
    assert run("dpkg-deb", "--extract", str(deb), str(extract)).returncode == 0
    assert (extract / "usr/share/aie/aie/knowledge/index.json").is_file()
    assert (extract / "usr/share/aie/aie/knowledge/wifi.md").is_file()
    assert (extract / "usr/share/man/man1/aie.1.gz").is_file()
    assert (extract / "usr/share/bash-completion/completions/aie").is_file()
    assert (extract / "usr/share/icons/hicolor/scalable/apps/aie.svg").is_file()
    assert not list(extract.rglob("*.db*"))
    launcher = (extract / "usr/bin/aie").read_text()
    assert launcher.startswith("#!/usr/bin/python3 -I\n")
    assert "pip" not in launcher


@pytest.mark.skipif(importlib.util.find_spec("hatchling") is None, reason="hatchling not provisioned; no downloads")
def test_wheel_and_sdist_bundle_core_not_databases(tmp_path):
    for name in ("pyproject.toml", "README.md", "LICENSE"):
        shutil.copyfile(ROOT / name, tmp_path / name)
    shutil.copytree(ROOT / "src", tmp_path / "src")
    knowledge = tmp_path / "src/aie/knowledge"
    for name in ("cache.db", "cache.db.gz", "cache.db-wal"):
        (knowledge / name).write_bytes(b"must not ship")
    result = run(sys.executable, "-m", "hatchling", "build", cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    wheel, = (tmp_path / "dist").glob("*.whl")
    sdist, = (tmp_path / "dist").glob("*.tar.gz")
    with zipfile.ZipFile(wheel) as archive:
        wheel_names = archive.namelist()
        metadata = archive.read(next(name for name in wheel_names if name.endswith("/METADATA"))).decode()
        assert "Requires-Dist: markdown" not in metadata
    with tarfile.open(sdist) as archive:
        sdist_names = archive.getnames()
    for names in (wheel_names, sdist_names):
        assert any(name.endswith("aie/knowledge/wifi.md") for name in names)
        assert any(name.endswith("aie/knowledge/index.json") for name in names)
        assert not any("cache.db" in name for name in names)
