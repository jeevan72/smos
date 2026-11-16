"""A failed optional build must preserve an installed working indexer."""
from pathlib import Path
import subprocess
import sys

import pytest

from tools import build_rag_native as builder


@pytest.mark.parametrize("failure", [FileNotFoundError("cargo"), subprocess.TimeoutExpired("cargo", 2), subprocess.CalledProcessError(101, ["cargo"])])
def test_build_failure_preserves_installed_binary(tmp_path, monkeypatch, capsys, failure):
    installed = tmp_path / "smos_rag_native.abi3.so"
    installed.write_bytes(b"existing working binary")
    monkeypatch.setattr(sys, "argv", ["build", "--offline", "--timeout", "2", "--destination", str(tmp_path)])
    def run(command, **kwargs):
        assert "--offline" in command
        assert kwargs["timeout"] == 2
        raise failure
    monkeypatch.setattr(builder.subprocess, "run", run)
    assert builder.main() == 1
    assert installed.read_bytes() == b"existing working binary"
    assert "Python indexer remains usable" in capsys.readouterr().err


def test_invalid_extension_never_replaces_installed_binary(tmp_path, monkeypatch):
    installed = tmp_path / "smos_rag_native.abi3.so"
    installed.write_bytes(b"existing working binary")
    monkeypatch.setattr(sys, "argv", ["build", "--destination", str(tmp_path)])
    monkeypatch.setattr(builder.subprocess, "run", lambda *args, **kwargs: None)
    def invalid(path):
        raise subprocess.CalledProcessError(1, ["probe"])
    monkeypatch.setattr(builder, "validate_binary", invalid)
    assert builder.main() == 1
    assert installed.read_bytes() == b"existing working binary"


def test_reject_unbounded_or_zero_build_timeout(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["build", "--timeout", "0"])
    with pytest.raises(SystemExit) as error:
        builder.main()
    assert error.value.code == 2
