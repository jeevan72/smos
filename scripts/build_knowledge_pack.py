#!/usr/bin/env python3
"""Create a local release asset with actual byte counts; never fetch or publish data."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, help="Explicitly approved SQLite docs database to snapshot (may contain private data)")
    parser.add_argument("--output", type=Path, default=Path("dist/knowledge-core.db.gz"))
    args = parser.parse_args()
    output = args.output.resolve()
    manifest = output.with_name(output.name + ".json")
    if output.exists() or manifest.exists():
        parser.error("Output or manifest already exists; choose a new output path")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        snapshot = Path(temporary) / "knowledge.db"
        with sqlite3.connect(snapshot) as target:
            target.execute("CREATE VIRTUAL TABLE docs USING fts5(title, content, source UNINDEXED, url UNINDEXED)")
            if args.database:
                # Snapshot committed WAL data, then export only the public docs schema.
                with sqlite3.connect(Path(temporary) / "input.db") as backup:
                    with sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True) as source:
                        source.backup(backup)
                    target.executemany("INSERT INTO docs VALUES (?, ?, ?, ?)", backup.execute("SELECT title, content, source, url FROM docs"))
            else:
                knowledge = Path(__file__).resolve().parents[1] / "src/aie/knowledge"
                for guide in sorted(knowledge.glob("*.md")):
                    text = guide.read_text(encoding="utf-8")
                    title = next((line.lstrip("# ") for line in text.splitlines() if line.startswith("# ")), guide.stem)
                    target.execute("INSERT INTO docs VALUES (?, ?, ?, ?)", (title, text, "core", f"aie:knowledge/{guide.name}"))
            columns = [row[1] for row in target.execute("PRAGMA table_info(docs)")]
            if columns != ["title", "content", "source", "url"]:
                parser.error("Database must have docs(title, content, source, url)")
            target.execute("SELECT count(*) FROM docs WHERE docs MATCH 'linux'")
            count = target.execute("SELECT count(*) FROM docs").fetchone()[0]
            if target.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                parser.error("SQLite integrity check failed")
            target.commit()
            target.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            target.execute("PRAGMA journal_mode=DELETE")
            target.execute("VACUUM")
        # An empty gzip filename and fixed mtime avoid leaking build paths/timestamps.
        with output.open("xb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as compressed:
            with snapshot.open("rb") as source_file:
                shutil.copyfileobj(source_file, compressed)
        digest = hashlib.sha256()
        with output.open("rb") as asset:
            for chunk in iter(lambda: asset.read(1024 * 1024), b""):
                digest.update(chunk)
        report = {
            "asset": output.name,
            "kind": "database-snapshot" if args.database else "core-only",
            "records": count,
            "database_bytes": snapshot.stat().st_size,
            "gzip_bytes": output.stat().st_size,
            "sha256": digest.hexdigest(),
        }
        with manifest.open("x", encoding="utf-8") as file:
            json.dump(report, file, indent=2)
            file.write("\n")
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
