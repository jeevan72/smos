"""SQLite FTS5 high-performance knowledge database for large-scale data points."""

from __future__ import annotations

import atexit
import gzip
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
import zlib
from collections import OrderedDict
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

STOP_WORDS = frozenset({
    "a", "an", "and", "are", "at", "be", "can", "do", "for", "from", "how",
    "i", "in", "is", "it", "me", "my", "of", "on", "or", "please", "the",
    "this", "to", "what", "when", "where", "why", "with", "you", "your",
    "tell", "show", "give", "explain",
})

_MANDB_COMMANDS_CACHE: frozenset[str] | None = None

_DB_LOCK = threading.RLock()
_READ_CACHE: OrderedDict[Path, tuple[tuple[Any, ...], sqlite3.Connection]] = OrderedDict()
_READ_CACHE_LIMIT = 8
_PACK_MAX_COMPRESSED = 512 * 1024 * 1024
_PACK_MAX_UNCOMPRESSED = 2 * 1024 * 1024 * 1024
_PACK_TIMEOUT = 30
_PACK_DEADLINE = 600
_PACK_CHUNK = 64 * 1024


def close_knowledge_db_connections() -> None:
    """Close cached readers, including at process exit; safe to call between requests."""
    with _DB_LOCK:
        while _READ_CACHE:
            _READ_CACHE.popitem()[1][1].close()


atexit.register(close_knowledge_db_connections)


def _invalidate_reader(path: Path) -> None:
    with _DB_LOCK:
        entry = _READ_CACHE.pop(path.expanduser().resolve(), None)
        if entry:
            entry[1].close()


@contextmanager
def _read_db(path: Path) -> Iterator[sqlite3.Connection]:
    # Hold the lock through fetchall: eviction/replacement must not close an active reader.
    with _DB_LOCK:
        path = path.expanduser().resolve()
        try:
            stamps = []
            for file in (path, Path(str(path) + "-wal")):
                try:
                    stat = file.stat()
                    stamps.append((stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns))
                except FileNotFoundError:
                    if file == path:
                        raise
                    stamps.append(None)
            signature = (os.getpid(), *stamps)
            entry = _READ_CACHE.get(path)
            if entry and entry[0] != signature:
                _invalidate_reader(path)
                entry = None
            if entry is None:
                conn = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, check_same_thread=False, timeout=2)
                try:
                    conn.execute("PRAGMA query_only = ON")
                    conn.execute("PRAGMA trusted_schema = OFF")
                    conn.execute("PRAGMA mmap_size = 268435456")
                except Exception:
                    conn.close()
                    raise
                entry = (signature, conn)
                _READ_CACHE[path] = entry
                while len(_READ_CACHE) > _READ_CACHE_LIMIT:
                    _READ_CACHE.popitem(last=False)[1][1].close()
            _READ_CACHE.move_to_end(path)
            yield entry[1]
        except Exception:
            _invalidate_reader(path)
            raise


def _data_dir() -> Path:
    xdg = os.getenv("XDG_DATA_HOME")
    return Path(xdg) / "aie" if xdg and Path(xdg).is_absolute() else Path.home() / ".local/share/aie"


def get_knowledge_db_path() -> Path:
    """Resolve the path to the knowledge database."""
    env_path = os.getenv("AIE_KNOWLEDGE_DB")
    if env_path:
        return Path(env_path).expanduser().resolve()

    data_db = _data_dir() / "knowledge.db"
    if data_db.is_file():
        return data_db

    # Retain existing pre-XDG installations.
    user_db = Path.home() / ".local" / "share" / "aie" / "knowledge.db"
    if user_db.is_file():
        return user_db

    # User cache fallback
    cache_db = Path.home() / ".cache" / "aie" / "knowledge.db"
    if cache_db.is_file():
        return cache_db

    # Package built-in directory
    pkg_db = Path(__file__).resolve().parent / "knowledge" / "knowledge.db"
    if pkg_db.is_file():
        return pkg_db

    # Default target for new creation
    return data_db


def get_extended_knowledge_db_path() -> Path:
    """Optional pack location, separate from host knowledge.db; never creates files."""
    env_path = os.getenv("AIE_EXTENDED_KNOWLEDGE_DB")
    if env_path:
        return Path(env_path).expanduser().resolve()
    target = _data_dir() / "knowledge-extended.db"
    legacy = Path.home() / ".local/share/aie/knowledge-extended.db"
    return legacy if not target.is_file() and legacy.is_file() else target


def sanitize_fts_query(query: str) -> str:
    """Extract alphanumeric tokens from user query and format as safe FTS5 MATCH expression."""
    tokens = re.findall(r"[a-zA-Z0-9_.-]+", query)
    cleaned = [
        f'"{token}"'
        for token in tokens
        if len(token) > 1 and token.lower() not in STOP_WORDS
    ]
    if not cleaned:
        return ""
    return " OR ".join(cleaned)


def init_db(db_path: Path) -> sqlite3.Connection:
    """Open a writer (caller must close it). Existing schemas migrate only on optimize."""
    db_path = Path(db_path).expanduser().resolve()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with _DB_LOCK:
        _invalidate_reader(db_path)
        conn = sqlite3.connect(str(db_path))
        try:
            conn.execute("PRAGMA synchronous = NORMAL;")
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS docs USING fts5(
                    title, content, source UNINDEXED, url UNINDEXED
                );
            """)
            conn.commit()
            return conn
        except Exception:
            conn.close()
            raise


@contextmanager
def _write_db(path: Path) -> Iterator[sqlite3.Connection]:
    with _DB_LOCK:
        conn = init_db(path)
        try:
            with conn:
                yield conn
        finally:
            conn.close()
            _invalidate_reader(path)


def _docs_schema(conn: sqlite3.Connection) -> bool:
    """Validate the standalone four-column FTS5 schema; return whether it is compact."""
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'docs'").fetchone()
    if not row or not re.search(r"CREATE\s+VIRTUAL\s+TABLE", row[0], re.I):
        raise ValueError("Knowledge database must contain a docs FTS5 table")
    match = re.search(
        r"USING\s+fts5\s*\(\s*title\s*,\s*content\s*,\s*source\s*(UNINDEXED)?\s*,\s*url\s*(UNINDEXED)?\s*\)\s*;?\s*$",
        row[0], re.I,
    )
    if not match or [r[1] for r in conn.execute("PRAGMA table_info(docs)")] != ["title", "content", "source", "url"]:
        raise ValueError("Unsupported knowledge database schema")
    return bool(match[1] and match[2])


def optimize_knowledge_db(db_path: Path | None = None) -> float:
    """Migrate metadata to UNINDEXED, optimize FTS and VACUUM; return reclaimed MiB.

    Preserves rowids and all four fields. Missing files return 0.0; invalid databases
    raise SQLite/ValueError errors rather than silently reporting success. Migration
    is transactional. Call explicitly for persisted databases (never during reads).
    """
    path = Path(db_path or get_knowledge_db_path()).expanduser().resolve()
    with _DB_LOCK:
        _invalidate_reader(path)
        if not path.is_file():
            return 0.0
        before = sum(p.stat().st_size for p in (path, Path(str(path) + "-wal")) if p.exists())
        conn = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)
        try:
            conn.execute("PRAGMA trusted_schema = OFF")
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                if not _docs_schema(conn):
                    conn.execute("CREATE VIRTUAL TABLE docs_compact USING fts5(title, content, source UNINDEXED, url UNINDEXED)")
                    conn.execute("INSERT INTO docs_compact(rowid, title, content, source, url) SELECT rowid, title, content, source, url FROM docs")
                    conn.execute("DROP TABLE docs")
                    conn.execute("ALTER TABLE docs_compact RENAME TO docs")
                conn.execute("INSERT INTO docs(docs) VALUES ('optimize')")
            conn.execute("VACUUM")
            checkpoint = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
            if checkpoint[0]:
                raise sqlite3.OperationalError("Knowledge database checkpoint blocked by another reader/writer")
        finally:
            conn.close()
            _invalidate_reader(path)
        after = sum(p.stat().st_size for p in (path, Path(str(path) + "-wal")) if p.exists())
        return max(0.0, (before - after) / (1024 * 1024))


def import_jsonl_data(
    jsonl_path: str | Path,
    db_path: Path | None = None,
    batch_size: int = 5000,
) -> int:
    """Import data points from a .jsonl file into the SQLite FTS5 database."""
    source_file = Path(jsonl_path).expanduser().resolve()
    if not source_file.is_file():
        raise FileNotFoundError(f"JSONL source file not found: {jsonl_path}")
    if batch_size < 1:
        raise ValueError("batch_size must be positive")

    target_db = db_path or get_knowledge_db_path()
    count = 0
    batch: list[tuple[str, str, str, str]] = []

    with _write_db(target_db) as conn, open(source_file, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            stripped = line.strip()
            if not stripped:
                continue
            try:
                record = json.loads(stripped)
            except json.JSONDecodeError:
                continue
            if not isinstance(record, dict):
                continue

            title = str(record.get("title") or "").strip()
            content = str(record.get("text") or record.get("content") or "").strip()
            source = str(record.get("source") or "unknown").strip()
            url = str(record.get("url") or "").strip()

            if not title and not content:
                continue

            batch.append((title, content, source, url.replace("\\", "/")))
            count += 1

            if len(batch) >= batch_size:
                conn.executemany(
                    "INSERT INTO docs(title, content, source, url) VALUES (?, ?, ?, ?);",
                    batch,
                )
                conn.commit()
                batch = []

        if batch:
            conn.executemany(
                "INSERT INTO docs(title, content, source, url) VALUES (?, ?, ?, ?);",
                batch,
            )

    optimize_knowledge_db(target_db)
    return count


def parse_man_page_file(file_path: Path, whatis_map: dict[str, str] | None = None) -> tuple[str, str, str, str] | None:
    """Extract structured documentation from a manual page file (.gz or uncompressed)."""
    seen: set[Path] = set()
    try:
        for _ in range(64):
            resolved = file_path.resolve()
            if resolved in seen:
                return None
            seen.add(resolved)
            opener = gzip.open if file_path.suffix == ".gz" else open
            with opener(file_path, "rt", errors="replace") as f:
                raw = f.read()
            so_match = re.match(r"^\.so\s+(\S+)", raw.strip())
            if not so_match:
                break
            file_path = file_path.parent.parent / so_match.group(1)
            if not file_path.is_file() and file_path.suffix != ".gz":
                file_path = Path(str(file_path) + ".gz")
        else:
            return None
    except (OSError, EOFError, RuntimeError):
        return None

    name_parts = file_path.name.removesuffix(".gz").rsplit(".", 1)
    if len(name_parts) == 2:
        cmd_name, section = name_parts
    else:
        cmd_name, section = name_parts[0], "1"

    whatis = ""
    if whatis_map:
        whatis = whatis_map.get(f"{cmd_name} ({section})") or whatis_map.get(cmd_name, "")

    lines: list[str] = []
    if whatis:
        lines.append(f"# {cmd_name} ({section}) - {whatis}\n")
    else:
        lines.append(f"# {cmd_name} ({section})\n")

    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith((".\\\"", ".TH")):
            continue
        if line.startswith((".SH", ".SS")):
            sec_name = line.split(maxsplit=1)[-1].strip("\"")
            lines.append(f"\n## {sec_name}\n")
            continue
        if line.startswith((".PP", ".P", ".LP")):
            lines.append("\n")
            continue
        if line.startswith((".TP", ".IP", ".HP")):
            lines.append("\n- ")
            continue
        if line.startswith((".B", ".I", ".BR", ".IR", ".BI", ".IB", ".RB", ".RI")):
            parts = line.split()[1:]
            lines.append(" ".join(p.strip("\"") for p in parts))
            continue
        if line.startswith("."):
            continue

        cleaned = re.sub(
            r"\\f[BIPR]|\(Aq|\\e|\\-",
            lambda m: {"\\-": "-", "\\e": "\\", "\\fB": "", "\\fI": "", "\\fP": "", "\\fR": ""}.get(m.group(0), ""),
            line,
        )
        cleaned = re.sub(r"\\\*[A-Za-z0-9_]+", "", cleaned)
        cleaned = re.sub(r"\\\(..", "", cleaned)
        lines.append(cleaned)

    content = "\n".join(lines).strip()
    content = re.sub(r"\n{3,}", "\n\n", content)
    if len(content) > 15000:
        content = content[:15000] + "\n\n...[manual page truncated for brevity]..."

    title = f"{cmd_name} ({section})"
    url = f"man:{cmd_name}({section})"
    source = "mandb"
    return (title, content, source, url)


def get_mandb_commands() -> frozenset[str]:
    """Return cached set of command names documented in system manual pages (sections 1 & 8)."""
    global _MANDB_COMMANDS_CACHE
    if _MANDB_COMMANDS_CACHE is not None:
        return _MANDB_COMMANDS_CACHE

    commands: set[str] = set()
    man_roots = [
        Path("/usr/share/man"),
        Path("/usr/local/share/man"),
        Path.home() / ".local" / "share" / "man",
    ]
    for root in man_roots:
        if not root.is_dir():
            continue
        for sec in (1, 8):
            sec_dir = root / f"man{sec}"
            if not sec_dir.is_dir():
                continue
            for f in sec_dir.iterdir():
                clean = f.name.removesuffix(".gz")
                if "." in clean:
                    commands.add(clean.rsplit(".", 1)[0].lower())

    _MANDB_COMMANDS_CACHE = frozenset(commands)
    return _MANDB_COMMANDS_CACHE


def index_mandb(
    db_path: Path | None = None,
    batch_size: int = 1000,
    progress_callback: Callable[[int, int], None] | None = None,
) -> int:
    """Read all manual pages from system mandb/man paths and index into SQLite FTS5 database."""
    if batch_size < 1:
        raise ValueError("batch_size must be positive")
    target_db = db_path or get_knowledge_db_path()

    whatis_map: dict[str, str] = {}
    if shutil.which("apropos"):
        try:
            res = subprocess.run(["apropos", "-l", "."], capture_output=True, text=True, timeout=15)
            if res.returncode == 0:
                for line in res.stdout.splitlines():
                    if " - " in line:
                        left, _, desc = line.partition(" - ")
                        left = left.strip()
                        desc = desc.strip()
                        whatis_map[left] = desc
                        m = re.match(r"^(\S+)\s*\([^)]+\)$", left)
                        if m and m.group(1) not in whatis_map:
                            whatis_map[m.group(1)] = desc
        except Exception:
            pass

    man_roots = [
        Path("/usr/share/man"),
        Path("/usr/local/share/man"),
        Path.home() / ".local" / "share" / "man",
    ]
    env_manpath = os.getenv("MANPATH")
    if env_manpath:
        for p in env_manpath.split(":"):
            if p:
                man_roots.append(Path(p))

    seen_keys: set[str] = set()
    records: list[tuple[str, str, str, str]] = []

    for root in man_roots:
        if not root.is_dir():
            continue
        for sec in (1, 8, 5, 2, 3, 4, 6, 7):
            sec_dir = root / f"man{sec}"
            if not sec_dir.is_dir():
                continue
            for f in sorted(sec_dir.iterdir()):
                if not f.is_file():
                    continue
                name_clean = f.name.removesuffix(".gz")
                if not ("." in name_clean):
                    continue
                cmd_name = name_clean.rsplit(".", 1)[0]
                key = f"{cmd_name}({sec})"
                if key in seen_keys:
                    continue
                item = parse_man_page_file(f, whatis_map)
                if item:
                    seen_keys.add(key)
                    records.append(item)
                if progress_callback and len(records) % 500 == 0:
                    progress_callback(len(records), 8000)

    # Add any leftover whatis summaries
    for title_key, desc in whatis_map.items():
        if "(" in title_key and ")" in title_key:
            cmd = title_key.split("(")[0].strip()
            sec = title_key.split("(")[1].split(")")[0].strip()
            key = f"{cmd}({sec})"
            if key not in seen_keys:
                seen_keys.add(key)
                content = f"# {title_key} - {desc}\n\n## DESCRIPTION\n{desc}"
                records.append((title_key, content, "mandb", f"man:{cmd}({sec})"))

    with _write_db(target_db) as conn:
        if records:
            conn.execute("DELETE FROM docs WHERE source IN ('mandb', 'man_pages');")
            for i in range(0, len(records), batch_size):
                conn.executemany(
                    "INSERT INTO docs(title, content, source, url) VALUES (?, ?, ?, ?);",
                    records[i : i + batch_size],
                )
    optimize_knowledge_db(target_db)
    return len(records)


def search_knowledge_db(
    query: str,
    db_path: Path | None = None,
    limit: int = 4,
) -> list[dict[str, Any]]:
    """Search local first, then optional extended pack, deduplicating titles.

    An explicit db_path searches only that file. Missing/corrupt layers are skipped;
    reads never create, migrate or download databases. Scores are layer-local BM25.
    """
    if limit <= 0:
        return []
    if db_path is None:
        results = []
        seen = set()
        for path in dict.fromkeys((get_knowledge_db_path(), get_extended_knowledge_db_path())):
            for result in search_knowledge_db(query, path, limit):
                if result["title"] not in seen:
                    seen.add(result["title"])
                    results.append(result)
                    if len(results) == limit:
                        return results
        return results
    target_db = Path(db_path)

    fts_query = sanitize_fts_query(query)
    if not fts_query:
        return []

    tokens = re.findall(r"[a-zA-Z0-9_.-]+", query)
    cleaned_tokens = [
        f'"{token}"'
        for token in tokens
        if len(token) > 1 and token.lower() not in STOP_WORDS
    ]

    sql = """
        SELECT 
            title, 
            content, 
            source, 
            url, 
            rank
        FROM docs 
        WHERE docs MATCH ? 
        ORDER BY 
            (CASE 
                WHEN lower(title) = lower(?) THEN 0
                WHEN lower(title) LIKE lower(?) || ' (%)' THEN 1
                WHEN source = 'mandb' OR source = 'man_pages' THEN 2
                WHEN title LIKE '__ / %' OR title LIKE '___ / %' THEN 4
                ELSE 3
             END),
            rank 
        LIMIT ?;
    """

    first_word = tokens[0] if tokens else query.strip()
    candidate_queries = []
    if len(cleaned_tokens) > 1:
        candidate_queries.append(" AND ".join(cleaned_tokens))
    candidate_queries.append(fts_query)

    results: list[dict[str, Any]] = []
    seen_titles: set[str] = set()

    try:
        with _read_db(target_db) as conn:
            for q in candidate_queries:
                cur = conn.execute(sql, (q, first_word, first_word, limit))
                rows = cur.fetchall()
                for title, content, source, url, rank in rows:
                    if title not in seen_titles:
                        seen_titles.add(title)
                        results.append({
                            "title": title,
                            "content": content,
                            "source": source,
                            "url": str(url).replace("\\", "/"),
                            "score": -float(rank),
                        })
                if len(results) >= limit:
                    break
        return results[:limit]
    except (OSError, sqlite3.Error, ValueError, TypeError):
        return []



def get_knowledge_db_stats(db_path: Path | None = None) -> dict[str, Any]:
    """Get count and disk size statistics for the knowledge database."""
    target_db = Path(db_path or get_knowledge_db_path())
    size_mb = 0.0
    try:
        size_mb = round(target_db.stat().st_size / (1024 * 1024), 2)
        with _read_db(target_db) as conn:
            count = conn.execute("SELECT count(*) FROM docs;").fetchone()[0]
        return {"exists": True, "count": count, "size_mb": size_mb, "path": str(target_db)}
    except FileNotFoundError:
        return {"exists": False, "count": 0, "size_mb": 0.0}
    except (OSError, sqlite3.Error):
        return {"exists": True, "count": 0, "size_mb": size_mb, "path": str(target_db)}


class _HTTPSRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlsplit(newurl).scheme != "https":
            raise ValueError("Knowledge pack redirects must use HTTPS")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download_knowledge_pack(
    target_path: Path | None = None,
    progress_cb: Callable[[int, int], None] | None = None,
) -> Path:
    """Stream a configured gzip SQLite pack, validate, then atomically install it.

    Set AIE_KNOWLEDGE_PACK_URL to an HTTPS github.com release asset URL; no asset
    is assumed to exist. Optional AIE_KNOWLEDGE_PACK_SHA256 pins compressed bytes.
    Callback receives (compressed bytes received, Content-Length or 0). Returns
    the installed path; raises on configuration, HTTP, size, checksum or validation
    failures, preserving the previous target. Limits: 512 MiB gzip, 2 GiB SQLite,
    30s socket timeout and 10-minute transfer/validation deadline (plus one read).
    """
    url = os.getenv("AIE_KNOWLEDGE_PACK_URL", "").strip()
    if not url:
        raise ValueError("Set AIE_KNOWLEDGE_PACK_URL to an HTTPS GitHub release .db.gz asset; no default pack is configured")
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or parsed.hostname != "github.com" or parsed.port not in (None, 443)
            or parsed.username or parsed.password
            or not re.fullmatch(r"/[^/]+/[^/]+/releases/(?:download/[^/]+|latest/download)/[^/]+", parsed.path)):
        raise ValueError("AIE_KNOWLEDGE_PACK_URL must be an HTTPS GitHub release asset URL")
    checksum = os.getenv("AIE_KNOWLEDGE_PACK_SHA256", "").strip().lower()
    if checksum and not re.fullmatch(r"[0-9a-f]{64}", checksum):
        raise ValueError("AIE_KNOWLEDGE_PACK_SHA256 must contain 64 hexadecimal digits")
    target = Path(target_path or get_extended_knowledge_db_path()).expanduser().resolve()
    host = get_knowledge_db_path().expanduser().resolve()
    if target == host or (target.exists() and host.exists() and target.samefile(host)):
        raise ValueError("Extended pack must not replace the host knowledge database")
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    deadline = time.monotonic() + _PACK_DEADLINE
    try:
        with tempfile.NamedTemporaryFile(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent, delete=False) as output:
            temporary = Path(output.name)
            digest = hashlib.sha256()
            received = expanded = 0
            decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
            opener = build_opener(_HTTPSRedirectHandler())
            request = Request(url, headers={"User-Agent": "aie-knowledge-pack", "Accept-Encoding": "identity"})
            with opener.open(request, timeout=_PACK_TIMEOUT) as response:
                if response.status != 200 or urlsplit(response.geturl()).scheme != "https":
                    raise ValueError("Knowledge pack requires an HTTPS 200 response")
                total = int(response.headers.get("Content-Length", "0"))
                if total < 0 or total > _PACK_MAX_COMPRESSED:
                    raise ValueError("Compressed knowledge pack exceeds size limit")
                if progress_cb:
                    progress_cb(0, total)
                while True:
                    if time.monotonic() > deadline:
                        raise TimeoutError("Knowledge pack download timed out")
                    # One underlying read bounds slow/dribbling responses by the deadline.
                    chunk = response.read1(_PACK_CHUNK)
                    if not chunk:
                        break
                    received += len(chunk)
                    if received > _PACK_MAX_COMPRESSED:
                        raise ValueError("Compressed knowledge pack exceeds size limit")
                    digest.update(chunk)
                    if decoder.eof:
                        raise ValueError("Trailing data after knowledge pack gzip stream")
                    while chunk:
                        if time.monotonic() > deadline:
                            raise TimeoutError("Knowledge pack decompression timed out")
                        data = decoder.decompress(chunk, min(_PACK_CHUNK, _PACK_MAX_UNCOMPRESSED - expanded + 1))
                        expanded += len(data)
                        if expanded > _PACK_MAX_UNCOMPRESSED:
                            raise ValueError("Uncompressed knowledge pack exceeds size limit")
                        output.write(data)
                        chunk = decoder.unconsumed_tail
                        if decoder.unused_data:
                            raise ValueError("Trailing data after knowledge pack gzip stream")
                    if progress_cb:
                        progress_cb(received, total)
                if not decoder.eof or (total and received != total):
                    raise ValueError("Truncated knowledge pack download")
                if checksum and digest.hexdigest() != checksum:
                    raise ValueError("Knowledge pack SHA256 mismatch")
            output.flush()
            os.fsync(output.fileno())

        conn = sqlite3.connect(temporary.as_uri() + "?mode=rw", uri=True)
        try:
            conn.execute("PRAGMA trusted_schema = OFF")
            conn.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
            if not _docs_schema(conn):
                raise ValueError("Knowledge pack source and url must be UNINDEXED")
            allowed = {"docs", "docs_data", "docs_idx", "docs_content", "docs_docsize", "docs_config"}
            if any(kind != "table" or name not in allowed for kind, name in conn.execute("SELECT type, name FROM sqlite_master")):
                raise ValueError("Knowledge pack contains unexpected schema objects")
            if conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("Knowledge pack failed SQLite integrity check")
            conn.execute("INSERT INTO docs(docs) VALUES ('integrity-check')")
            conn.commit()
            # Publish a standalone file, never one dependent on temporary WAL files.
            conn.execute("PRAGMA journal_mode = DELETE")
        finally:
            conn.close()
        with temporary.open("rb") as file:
            os.fsync(file.fileno())
        if time.monotonic() > deadline:
            raise TimeoutError("Knowledge pack validation timed out")
        with _DB_LOCK:
            _invalidate_reader(target)
            # A live WAL could be replayed onto the new inode. Never replace such a DB.
            if any(Path(str(target) + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
                raise ValueError("Knowledge pack target has active SQLite sidecar files; close its writers first")
            os.replace(temporary, target)
        return target
    finally:
        if temporary is not None:
            for suffix in ("", "-wal", "-shm", "-journal"):
                Path(str(temporary) + suffix).unlink(missing_ok=True)
