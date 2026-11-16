"""Parity and cache invalidation checks for the optional native index builder."""
import json
import os
from pathlib import Path
import random

import pytest

from . import rag as rag_module
from .rag import LocalRag, tokenize
from .test_performance import full_scan


BACKENDS = ["python", pytest.param("rust", marks=pytest.mark.skipif(
    LocalRag._native_module() is None, reason="Optional Rust indexer is not built"))]


@pytest.fixture(autouse=True)
def isolated_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))


@pytest.mark.parametrize("backend", BACKENDS)
def test_generated_corpus_preserves_full_scan_results(tmp_path, backend):
    rng = random.Random(41)
    root = tmp_path / "guides"
    (root / "learned").mkdir(parents=True)
    words = ["wifi", "radio", "printer", "cups", "ß", "Straße", "WI-FI", "C++",
             "ss", "中文", "İ", "ſsh", "backup", "x.y", "_ls", "THE", "42"]
    for index in range(75):
        directory = root / "learned" if index % 7 == 0 else root
        (directory / f"{words[index % len(words)]}-{index}.md").write_text(
            "\n\n".join(" ".join(rng.choices(words, k=15)) for _ in range(3)), encoding="utf-8")
    rag = LocalRag([root, root / "learned"], chunk_words=20, backend=backend, cache_path=False)
    python = LocalRag([root, root / "learned"], chunk_words=20, backend="python", cache_path=False)
    for query in ["", "unseen12345", *words, *(" ".join(rng.choices(words, k=5)) for _ in range(100))]:
        for limit in [0, 1, 3, 20]:
            assert rag.search(query, limit) == full_scan(python, query, limit)


def test_python_build_tokenizes_each_body_once_and_reuses_stems(tmp_path, monkeypatch):
    (tmp_path / "wifi.md").write_text("radio radio\n\nnetwork settings\n\nprinter cups")
    calls = []
    original = tokenize
    monkeypatch.setattr(rag_module, "tokenize", lambda text: calls.append(text) or original(text))
    rag = LocalRag([tmp_path], chunk_words=2, backend="python", cache_path=False)
    assert len(rag._chunks) == 3
    assert calls == ["radio radio", "network settings", "printer cups", "wifi"]


@pytest.mark.parametrize("backend", BACKENDS)
def test_cache_restores_complete_features_without_reading_documents(tmp_path, monkeypatch, backend):
    root = tmp_path / "guides"
    root.mkdir()
    (root / "wifi.md").write_text("wifi radio network settings")
    cache = tmp_path / "index.json"
    first = LocalRag([root], backend=backend, cache_path=cache)
    assert not first.loaded_from_cache
    expected = first.search("wifi")
    monkeypatch.setattr(LocalRag, "_load_chunks", lambda _: pytest.fail("Cache reread documents"))
    # The format is shared: a Python-built cache also serves Rust and vice versa.
    for choice in BACKENDS:
        if not isinstance(choice, str):
            choice = "rust"
            if LocalRag._native_module() is None:
                continue
        warm = LocalRag([root], backend=choice, cache_path=cache)
        assert warm.loaded_from_cache
        assert warm.search("wifi") == expected
    if os.name != "nt":
        assert cache.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("backend", BACKENDS)
def test_cache_detects_edit_add_delete_and_learning(tmp_path, backend):
    root = tmp_path / "guides"
    root.mkdir()
    path = root / "wifi.md"
    path.write_text("wifi radio")
    cache = tmp_path / "index.json"
    rag = LocalRag([root], backend=backend, cache_path=cache)
    before = path.stat()
    path.write_text("cups radio")  # Same byte length and restored mtime.
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    rag.reload()
    assert not rag.loaded_from_cache
    assert rag.search("cups")
    learned = root / "learned"
    learned.mkdir()
    (learned / "cups.md").write_text("cups printer solution")
    rag.reload()
    assert rag.document_count == 2
    assert any("Learned" in c.document for c in rag.search("cups", 10))
    path.unlink()
    rag.reload()
    assert rag.document_count == 1
    assert not rag.loaded_from_cache
    rag.reload()
    assert rag.loaded_from_cache


@pytest.mark.parametrize("damage", ["json", "version", "missing", "indices", "features", "nan"])
def test_broken_cache_is_rebuilt(tmp_path, damage):
    root = tmp_path / "guides"
    root.mkdir()
    (root / "wifi.md").write_text("wifi radio settings")
    cache = tmp_path / "index.json"
    expected = LocalRag([root], backend="python", cache_path=cache).search("wifi")
    data = json.loads(cache.read_text())
    if damage == "json":
        cache.write_text("{incomplete")
    else:
        if damage == "version":
            data["signature"][0] = -1
        elif damage == "missing":
            del data["idf"]
        elif damage == "indices":
            data["postings"]["wifi"] = [9999]
        elif damage == "features":
            data["features"] = [None]
        elif damage == "nan":
            data["idf"]["wifi"] = float("nan")
        cache.write_text(json.dumps(data))
    restored = LocalRag([root], backend="python", cache_path=cache)
    assert not restored.loaded_from_cache
    assert restored.search("wifi") == expected
    assert LocalRag([root], backend="python", cache_path=cache).loaded_from_cache


def test_cache_configuration_and_write_failures(tmp_path):
    root = tmp_path / "guides"
    root.mkdir()
    (root / "wifi.md").write_text("wifi settings\n\nradio instructions")
    cache = tmp_path / "index.json"
    LocalRag([root], chunk_words=2, backend="python", cache_path=cache)
    other = LocalRag([root], chunk_words=100, backend="python", cache_path=cache)
    assert not other.loaded_from_cache
    assert len(other._chunks) == 1
    blocked = tmp_path / "not-a-directory"
    blocked.write_text("file")
    assert LocalRag([root], backend="python", cache_path=blocked / "index.json").search("wifi")


def test_source_change_during_build_does_not_save_stale_cache(tmp_path, monkeypatch):
    root = tmp_path / "guides"
    root.mkdir()
    (root / "wifi.md").write_text("wifi radio")
    cache = tmp_path / "index.json"
    original = LocalRag._build_python_index

    def edit_during_build(self):
        original(self)
        (root / "printer.md").write_text("printer cups")

    monkeypatch.setattr(LocalRag, "_build_python_index", edit_during_build)
    LocalRag([root], backend="python", cache_path=cache)
    assert not cache.exists()


def test_missing_native_module_falls_back_and_explicit_rust_reports_error(tmp_path, monkeypatch):
    monkeypatch.setattr(LocalRag, "_native_module", staticmethod(lambda: None))
    assert LocalRag([tmp_path], backend="auto", cache_path=False).backend == "python"
    with pytest.raises(RuntimeError, match="Rust indexer is unavailable"):
        LocalRag([tmp_path], backend="rust", cache_path=False)
    with pytest.raises(ValueError, match="backend"):
        LocalRag([tmp_path], backend="bad", cache_path=False)
    with pytest.raises(ValueError, match="positive"):
        LocalRag([tmp_path], chunk_words=0, cache_path=False)


def test_auto_small_library_and_cache_hit_do_not_import_native(tmp_path, monkeypatch):
    root = tmp_path / "guides"
    root.mkdir()
    (root / "wifi.md").write_text("wifi radio")
    cache = tmp_path / "index.json"
    monkeypatch.setattr(LocalRag, "_native_module", staticmethod(lambda: pytest.fail("Unnecessary native import")))
    assert LocalRag([root], backend="auto", cache_path=cache).backend == "python"
    monkeypatch.setattr(LocalRag, "MIN_NATIVE_BYTES", 1)
    assert LocalRag([root], backend="auto", cache_path=cache).loaded_from_cache


@pytest.mark.skipif(LocalRag._native_module() is None, reason="Optional Rust indexer is not built")
def test_auto_selects_rust_for_large_libraries(tmp_path, monkeypatch):
    (tmp_path / "wifi.md").write_text("wifi radio")
    monkeypatch.setattr(LocalRag, "MIN_NATIVE_BYTES", 1)
    assert LocalRag([tmp_path], backend="auto", cache_path=False).backend == "rust"


def test_transient_document_read_failure_is_not_cached(tmp_path, monkeypatch):
    root = tmp_path / "guides"
    root.mkdir()
    doc = root / "wifi.md"
    doc.write_text("wifi radio")
    cache = tmp_path / "index.json"
    original = Path.read_text

    def unavailable(path, *args, **kwargs):
        if path == doc:
            raise OSError("Transient read failure")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", unavailable)
    assert LocalRag([root], backend="python", cache_path=cache).document_count == 0
    assert not cache.exists()
