"""SQLite FTS5 high-performance knowledge database for large-scale data points."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sqlite3
from typing import Any, Iterable

STOP_WORDS = frozenset({
    "a", "an", "and", "are", "at", "be", "can", "do", "for", "from", "how",
    "i", "in", "is", "it", "me", "my", "of", "on", "or", "please", "the",
    "this", "to", "what", "when", "where", "why", "with", "you", "your",
    "tell", "show", "give", "explain",
})


def get_knowledge_db_path() -> Path:
    """Resolve the path to the knowledge database."""
    env_path = os.getenv("AIE_KNOWLEDGE_DB")
    if env_path:
        return Path(env_path).expanduser().resolve()

    # User local data directory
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
    return user_db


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
    """Initialize SQLite database with FTS5 table and optimized pragmas."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("""
        CREATE VIRTUAL TABLE IF NOT EXISTS docs USING fts5(
            title,
            content,
            source,
            url
        );
    """)
    conn.commit()
    return conn


def import_jsonl_data(
    jsonl_path: str | Path,
    db_path: Path | None = None,
    batch_size: int = 5000,
) -> int:
    """Import data points from a .jsonl file into the SQLite FTS5 database."""
    source_file = Path(jsonl_path).expanduser().resolve()
    if not source_file.is_file():
        raise FileNotFoundError(f"JSONL source file not found: {jsonl_path}")

    target_db = db_path or get_knowledge_db_path()
    conn = init_db(target_db)

    count = 0
    batch: list[tuple[str, str, str, str]] = []

    with open(source_file, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            stripped = line.strip()
            if not stripped:
                continue
            try:
                record = json.loads(stripped)
            except Exception:
                continue

            title = str(record.get("title") or "").strip()
            content = str(record.get("text") or record.get("content") or "").strip()
            source = str(record.get("source") or "unknown").strip()
            url = str(record.get("url") or "").strip()

            if not title and not content:
                continue

            batch.append((title, content, source, url))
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
        conn.commit()

    conn.close()
    return count


def search_knowledge_db(
    query: str,
    db_path: Path | None = None,
    limit: int = 4,
) -> list[dict[str, Any]]:
    """Query the FTS5 knowledge database with sub-millisecond BM25 ranking."""
    target_db = db_path or get_knowledge_db_path()
    if not target_db.is_file():
        return []

    fts_query = sanitize_fts_query(query)
    if not fts_query:
        return []

    try:
        conn = sqlite3.connect(f"file:{target_db}?mode=ro", uri=True)
    except Exception:
        return []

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
                WHEN title LIKE '__ / %' OR title LIKE '___ / %' THEN 1 
                ELSE 0 
             END),
            rank 
        LIMIT ?;
    """

    try:
        cur = conn.execute(sql, (fts_query, limit))
        rows = cur.fetchall()
        results: list[dict[str, Any]] = []
        for title, content, source, url, rank in rows:
            results.append({
                "title": title,
                "content": content,
                "source": source,
                "url": url,
                "score": -float(rank),  # bm25 rank is negative
            })
        return results
    except Exception:
        return []
    finally:
        conn.close()


def get_knowledge_db_stats(db_path: Path | None = None) -> dict[str, Any]:
    """Get count and disk size statistics for the knowledge database."""
    target_db = db_path or get_knowledge_db_path()
    if not target_db.is_file():
        return {"exists": False, "count": 0, "size_mb": 0.0}

    size_mb = round(target_db.stat().st_size / (1024 * 1024), 2)
    try:
        conn = sqlite3.connect(f"file:{target_db}?mode=ro", uri=True)
        cur = conn.execute("SELECT count(*) FROM docs;")
        count = cur.fetchone()[0]
        conn.close()
        return {"exists": True, "count": count, "size_mb": size_mb, "path": str(target_db)}
    except Exception:
        return {"exists": True, "count": 0, "size_mb": size_mb, "path": str(target_db)}
