"""Synthetic storage/delivery tests: no network or user knowledge databases."""

import gzip
import hashlib
import io
import json
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from urllib.request import Request

import pytest

from aie import knowledge_db as db


@pytest.fixture(autouse=True)
def isolated_paths(tmp_path, monkeypatch):
    db.close_knowledge_db_connections()
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("AIE_KNOWLEDGE_DB", str(tmp_path / "host.db"))
    monkeypatch.setenv("AIE_EXTENDED_KNOWLEDGE_DB", str(tmp_path / "extended.db"))
    monkeypatch.delenv("AIE_KNOWLEDGE_PACK_URL", raising=False)
    monkeypatch.delenv("AIE_KNOWLEDGE_PACK_SHA256", raising=False)
    monkeypatch.setattr(db, "__file__", str(tmp_path / "package" / "knowledge_db.py"))
    monkeypatch.setattr(db, "build_opener", lambda *args: pytest.fail("Unexpected network access"))
    yield
    db.close_knowledge_db_connections()


def make_db(path, titles=("alpha",), legacy=False):
    conn = sqlite3.connect(path)
    try:
        metadata = "source, url" if legacy else "source UNINDEXED, url UNINDEXED"
        conn.execute(f"CREATE VIRTUAL TABLE docs USING fts5(title, content, {metadata})")
        conn.executemany(
            "INSERT INTO docs(rowid, title, content, source, url) VALUES (?, ?, ?, ?, ?)",
            [(i + 7, title, "searchable documentation", "metadatasecret", "https://urlsecret")
             for i, title in enumerate(titles)],
        )
        conn.commit()
    finally:
        conn.close()
    return path


class Response(io.BytesIO):
    status = 200

    def __init__(self, data, length=True):
        super().__init__(data)
        self.headers = {"Content-Length": str(len(data))} if length else {}

    def geturl(self):
        return "https://release-assets.githubusercontent.com/synthetic-fixture"

    def read(self, size=-1):
        assert 0 < size <= db._PACK_CHUNK
        return super().read(min(size, 113))

    def read1(self, size=-1):
        return self.read(size)


def mock_download(monkeypatch, data, length=True):
    # Deliberately fictitious fixture URL, never contacted.
    monkeypatch.setenv("AIE_KNOWLEDGE_PACK_URL", "https://github.com/example/fixture/releases/download/test/fixture.db.gz")
    response = Response(data, length)

    def open_response(request, timeout):
        assert request.full_url == os.environ["AIE_KNOWLEDGE_PACK_URL"]
        assert timeout == 30
        return response

    monkeypatch.setattr(db, "build_opener", lambda *args: SimpleNamespace(open=open_response))
    return response


def test_new_schema_and_explicit_migration(tmp_path):
    fresh = tmp_path / "fresh.db"
    conn = db.init_db(fresh)
    try:
        assert db._docs_schema(conn)
    finally:
        conn.close()
    path = make_db(tmp_path / "legacy.db", legacy=True)
    original = path.read_bytes()
    assert db.search_knowledge_db("metadatasecret", path)
    assert path.read_bytes() == original  # Read does not migrate persisted schema.
    conn = db.init_db(path)
    try:
        assert not db._docs_schema(conn)
    finally:
        conn.close()
    reclaimed = db.optimize_knowledge_db(path)
    assert isinstance(reclaimed, float) and reclaimed >= 0
    conn = sqlite3.connect(path)
    try:
        assert db._docs_schema(conn)
        assert conn.execute("SELECT rowid, * FROM docs").fetchall() == [
            (7, "alpha", "searchable documentation", "metadatasecret", "https://urlsecret")
        ]
    finally:
        conn.close()
    assert db.search_knowledge_db("metadatasecret urlsecret", path) == []
    assert db.search_knowledge_db("alpha", path)
    assert db.optimize_knowledge_db(path) >= 0  # Idempotent.


def test_vacuum_reclaims_space(tmp_path):
    path = make_db(tmp_path / "large.db")
    conn = sqlite3.connect(path)
    try:
        conn.execute("CREATE TABLE discarded(data BLOB)")
        conn.execute("INSERT INTO discarded VALUES (zeroblob(2097152))")
        conn.commit()
        conn.execute("DROP TABLE discarded")
        conn.commit()
    finally:
        conn.close()
    before = path.stat().st_size
    reclaimed = db.optimize_knowledge_db(path)
    assert reclaimed == (before - path.stat().st_size) / 1024**2
    assert reclaimed >= 2


def test_invalid_migration_preserves_data(tmp_path):
    path = tmp_path / "invalid.db"
    conn = sqlite3.connect(path)
    try:
        conn.execute("CREATE TABLE docs(title, content, source, url)")
        conn.execute("INSERT INTO docs VALUES ('original', '', '', '')")
        conn.commit()
    finally:
        conn.close()
    original = path.read_bytes()
    with pytest.raises(ValueError):
        db.optimize_knowledge_db(path)
    assert path.read_bytes() == original


def test_import_optimizes_and_invalidates(tmp_path, monkeypatch):
    path = make_db(tmp_path / "legacy.db", legacy=True)
    assert db.search_knowledge_db("alpha", path)
    old = db._READ_CACHE[path][1]
    source = tmp_path / "input.jsonl"
    source.write_text('null\n[]\ninvalid\n{}\n' + json.dumps({"title": "beta", "text": "new"}) + "\n")
    optimize = db.optimize_knowledge_db
    calls = []

    def tracked(target):
        calls.append(target)
        return optimize(target)

    monkeypatch.setattr(db, "optimize_knowledge_db", tracked)
    assert db.import_jsonl_data(source, path, batch_size=1) == 1
    assert calls == [path]
    assert db.search_knowledge_db("beta", path)
    assert not db.search_knowledge_db("metadatasecret", path)
    with pytest.raises(sqlite3.ProgrammingError):
        old.execute("SELECT 1")


def test_cache_reuse_mmap_readonly_and_replacement(tmp_path):
    path = make_db(tmp_path / "odd?# name.db")
    assert db.search_knowledge_db("alpha", path)
    with db._read_db(path) as first:
        assert first.execute("PRAGMA mmap_size").fetchone()[0] == 268435456
        with pytest.raises(sqlite3.OperationalError):
            first.execute("DELETE FROM docs")
    assert db.get_knowledge_db_stats(path)["count"] == 1
    with db._read_db(path) as second:
        assert first is second
    replacement = make_db(tmp_path / "replacement.db", ("beta",))
    os.replace(replacement, path)
    assert not db.search_knowledge_db("alpha", path)
    assert db.search_knowledge_db("beta", path)
    with pytest.raises(sqlite3.ProgrammingError):
        first.execute("SELECT 1")


def test_cache_external_wal_write(tmp_path):
    path = make_db(tmp_path / "wal.db")
    writer = sqlite3.connect(path)
    try:
        writer.execute("PRAGMA journal_mode=WAL")
        assert db.search_knowledge_db("alpha", path)
        old = db._READ_CACHE[path][1]
        writer.execute("INSERT INTO docs VALUES ('beta', 'new', '', '')")
        writer.commit()
        assert db.search_knowledge_db("beta", path)
        assert db._READ_CACHE[path][1] is not old
    finally:
        writer.close()


def test_cache_bounded_threadsafe_and_explicit_close(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "_READ_CACHE_LIMIT", 2)
    paths = [make_db(tmp_path / f"{i}.db") for i in range(5)]

    def search(i):
        if i % 11 == 0:
            db.close_knowledge_db_connections()
        return db.search_knowledge_db("alpha", paths[i % len(paths)])

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert all(pool.map(search, range(100)))
    assert len(db._READ_CACHE) <= 2
    readers = [entry[1] for entry in db._READ_CACHE.values()]
    db.close_knowledge_db_connections()
    assert not db._READ_CACHE
    for conn in readers:
        with pytest.raises(sqlite3.ProgrammingError):
            conn.execute("SELECT 1")


def test_layered_search_and_fallback(tmp_path):
    host = make_db(db.get_knowledge_db_path(), ("alpha",))
    extended = make_db(db.get_extended_knowledge_db_path(), ("alpha", "beta", "gamma"))
    assert [r["title"] for r in db.search_knowledge_db("documentation")] == ["alpha", "beta", "gamma"]
    assert len(db.search_knowledge_db("documentation", limit=2)) == 2
    assert db.search_knowledge_db("documentation", limit=0) == []
    assert db.search_knowledge_db("documentation", limit=-1) == []
    assert [r["title"] for r in db.search_knowledge_db("documentation", host)] == ["alpha"]
    host.unlink()
    assert len(db.search_knowledge_db("documentation")) == 3
    host.write_bytes(b"corrupt")
    assert len(db.search_knowledge_db("documentation")) == 3
    extended.unlink()
    assert db.search_knowledge_db("documentation") == []
    assert db.get_knowledge_db_stats(host)["count"] == 0
    missing = tmp_path / "missing.db"
    assert db.get_knowledge_db_stats(missing) == {"exists": False, "count": 0, "size_mb": 0.0}
    assert db.optimize_knowledge_db(missing) == 0
    assert not missing.exists()


def test_xdg_and_existing_paths(tmp_path, monkeypatch):
    monkeypatch.delenv("AIE_KNOWLEDGE_DB")
    monkeypatch.delenv("AIE_EXTENDED_KNOWLEDGE_DB")
    assert db.get_knowledge_db_path() == tmp_path / "data/aie/knowledge.db"
    assert db.get_extended_knowledge_db_path() == tmp_path / "data/aie/knowledge-extended.db"
    legacy = tmp_path / "home/.cache/aie/knowledge.db"
    legacy.parent.mkdir(parents=True)
    legacy.touch()
    assert db.get_knowledge_db_path() == legacy
    local = tmp_path / "home/.local/share/aie/knowledge.db"
    local.parent.mkdir(parents=True)
    local.touch()
    assert db.get_knowledge_db_path() == local
    xdg = tmp_path / "data/aie/knowledge.db"
    xdg.parent.mkdir(parents=True)
    xdg.touch()
    assert db.get_knowledge_db_path() == xdg
    monkeypatch.setenv("XDG_DATA_HOME", "relative/ignored")
    assert db.get_knowledge_db_path() == local


def test_download_success_atomic_and_checksum(tmp_path, monkeypatch):
    target = make_db(db.get_extended_knowledge_db_path(), ("old",))
    host = make_db(db.get_knowledge_db_path(), ("host",))
    original_host = host.read_bytes()
    original = target.read_bytes()
    assert db.search_knowledge_db("old", target)
    reader = db._READ_CACHE[target][1]
    payload = gzip.compress(make_db(tmp_path / "pack.db", ("new",)).read_bytes())
    response = mock_download(monkeypatch, payload)
    monkeypatch.setenv("AIE_KNOWLEDGE_PACK_SHA256", hashlib.sha256(payload).hexdigest())
    progress = []

    def callback(received, total):
        assert target.read_bytes() == original
        progress.append((received, total))

    assert db.download_knowledge_pack(progress_cb=callback) == target
    assert response.closed
    assert progress[0] == (0, len(payload))
    assert progress[-1] == (len(payload), len(payload))
    assert db.search_knowledge_db("new", target)
    assert host.read_bytes() == original_host
    assert not list(tmp_path.glob(".extended.db.*"))
    with pytest.raises(sqlite3.ProgrammingError):
        reader.execute("SELECT 1")


def test_download_large_stream_without_content_length(tmp_path, monkeypatch):
    pack = make_db(tmp_path / "pack.db", tuple(f"entry{i}" for i in range(3000)))
    assert pack.stat().st_size > db._PACK_CHUNK
    payload = gzip.compress(pack.read_bytes())
    mock_download(monkeypatch, payload, length=False)
    progress = []
    target = db.download_knowledge_pack(progress_cb=lambda received, total: progress.append((received, total)))
    assert db.get_knowledge_db_stats(target)["count"] == 3000
    assert progress[-1] == (len(payload), 0)


def test_download_connection_failure_cleanup(tmp_path, monkeypatch):
    target = make_db(db.get_extended_knowledge_db_path())
    original = target.read_bytes()
    response = mock_download(monkeypatch, b"fixture")

    def timeout(size):
        raise TimeoutError("socket timed out")

    monkeypatch.setattr(response, "read1", timeout)
    with pytest.raises(TimeoutError):
        db.download_knowledge_pack()
    assert response.closed
    assert target.read_bytes() == original
    assert not list(tmp_path.glob(".extended.db.*"))


@pytest.mark.parametrize("failure", [
    "gzip", "truncated", "trailing", "checksum", "compressed", "expanded", "schema",
    "legacy", "integrity", "fts_integrity", "trigger", "timeout", "callback", "replace", "length", "status",
])
def test_download_failure_preserves_target(tmp_path, monkeypatch, failure):
    target = make_db(db.get_extended_knowledge_db_path(), ("original",))
    original = target.read_bytes()
    pack = make_db(tmp_path / "pack.db", legacy=failure == "legacy")
    if failure in {"schema", "trigger", "fts_integrity"}:
        conn = sqlite3.connect(pack)
        try:
            if failure == "schema":
                conn.execute("DROP TABLE docs")
            elif failure == "trigger":
                conn.execute("CREATE TABLE unwanted(data)")
                conn.execute("CREATE TRIGGER unwanted_trigger AFTER INSERT ON unwanted BEGIN SELECT 1; END")
            else:
                conn.execute("DELETE FROM docs_data WHERE id > 10")
            conn.commit()
        finally:
            conn.close()
    raw = pack.read_bytes()
    if failure == "integrity":
        raw = raw[:200]
    payload = gzip.compress(raw)
    if failure == "gzip":
        payload = b"not gzip"
    elif failure == "truncated":
        payload = payload[:-8]
    elif failure == "trailing":
        payload += b"trailing"
    response = mock_download(monkeypatch, payload, length=False)
    if failure == "checksum":
        monkeypatch.setenv("AIE_KNOWLEDGE_PACK_SHA256", "0" * 64)
    elif failure == "compressed":
        monkeypatch.setattr(db, "_PACK_MAX_COMPRESSED", 10)
    elif failure == "expanded":
        monkeypatch.setattr(db, "_PACK_MAX_UNCOMPRESSED", 100)
    elif failure == "timeout":
        monkeypatch.setattr(db, "_PACK_DEADLINE", -1)
    elif failure == "length":
        response.headers["Content-Length"] = str(len(payload) + 1)
    elif failure == "status":
        response.status = 206
    elif failure == "replace":
        def denied(*args):
            raise PermissionError("replacement denied")
        monkeypatch.setattr(db.os, "replace", denied)

    def callback(*args):
        if failure == "callback":
            raise RuntimeError("cancelled")

    with pytest.raises((ValueError, OSError, sqlite3.Error, RuntimeError, db.zlib.error)):
        db.download_knowledge_pack(target, callback)
    assert target.read_bytes() == original
    assert db.search_knowledge_db("original", target)
    assert not list(tmp_path.glob(".extended.db.*"))


@pytest.mark.parametrize("url", [None, "http://github.com/a/b/releases/download/v/a.gz", "https://example.com/a.gz"])
def test_download_configuration(tmp_path, monkeypatch, url):
    if url is not None:
        monkeypatch.setenv("AIE_KNOWLEDGE_PACK_URL", url)
    with pytest.raises(ValueError, match="AIE_KNOWLEDGE_PACK_URL"):
        db.download_knowledge_pack()
    assert not db.get_extended_knowledge_db_path().exists()


def test_download_rejects_host_and_live_target(tmp_path, monkeypatch):
    payload = gzip.compress(make_db(tmp_path / "pack.db").read_bytes())
    mock_download(monkeypatch, payload)
    with pytest.raises(ValueError, match="host"):
        db.download_knowledge_pack(db.get_knowledge_db_path())
    target = make_db(db.get_extended_knowledge_db_path())
    original = target.read_bytes()
    sidecar = Path(str(target) + "-wal")
    sidecar.write_bytes(b"active writer")
    with pytest.raises(ValueError, match="sidecar"):
        db.download_knowledge_pack(target)
    assert target.read_bytes() == original
    assert sidecar.read_bytes() == b"active writer"
    assert not list(tmp_path.glob(".extended.db.*"))


def test_redirect_rejects_https_downgrade():
    with pytest.raises(ValueError, match="HTTPS"):
        db._HTTPSRedirectHandler().redirect_request(Request("https://github.com"), None, 302, "", {}, "http://example.com")


def test_man_suffix_and_link_cycle(tmp_path):
    man = tmp_path / "man1"
    man.mkdir()
    page = man / "tool.z"
    page.write_text(".SH NAME\ntool documentation")
    assert db.parse_man_page_file(page)[0] == "tool (z)"
    first, second = man / "first.1", man / "second.1"
    first.write_text(".so man1/second.1")
    second.write_text(".so man1/first.1")
    assert db.parse_man_page_file(first) is None
    second.unlink()
    compressed = man / "second.1.gz"
    compressed.write_bytes(gzip.compress(b".SH NAME\nsecond documentation"))
    assert db.parse_man_page_file(first)[0] == "second (1)"


def test_index_optimizes_synthetic_pages(tmp_path, monkeypatch):
    man = tmp_path / "man/man1"
    man.mkdir(parents=True)
    (man / "tool.1").write_text(".SH NAME\ntool documentation")
    monkeypatch.setenv("MANPATH", str(man.parent))
    monkeypatch.setattr(db.shutil, "which", lambda name: None)
    is_dir = Path.is_dir
    monkeypatch.setattr(Path, "is_dir", lambda path: False if str(path).startswith("/usr/") else is_dir(path))
    path = make_db(tmp_path / "index.db", legacy=True)
    assert db.index_mandb(path) == 1
    assert db.search_knowledge_db("tool", path)[0]["source"] == "mandb"
    assert not db.search_knowledge_db("metadatasecret", path)
