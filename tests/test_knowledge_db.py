"""Unit and integration tests for SQLite FTS5 knowledge database integration."""

from __future__ import annotations

import json
from pathlib import Path
import pytest

from aie.assistant import SimpleModeAssistant
from aie.knowledge_db import (
    get_knowledge_db_path,
    get_knowledge_db_stats,
    import_jsonl_data,
    sanitize_fts_query,
    search_knowledge_db,
)
from aie.providers import ExtractiveProvider


def test_sanitize_fts_query_variations() -> None:
    assert sanitize_fts_query("") == ""
    assert sanitize_fts_query("what is the") == ""
    assert sanitize_fts_query("0ad") == '"0ad"'
    assert sanitize_fts_query("how to configure wifi router?") == '"configure" OR "wifi" OR "router"'
    # Punctuation handling
    q = sanitize_fts_query("systemd.service /etc/systemd/* (broken)")
    assert '"systemd.service"' in q
    assert '"broken"' in q


def test_import_and_search_jsonl_data(tmp_path: Path) -> None:
    jsonl_file = tmp_path / "sample.jsonl"
    db_file = tmp_path / "test_knowledge.db"

    sample_records = [
        {
            "title": "0ad",
            "source": "packages",
            "url": "https://packages.debian.org/bookworm/0ad",
            "text": "Real-time strategy game of ancient warfare",
        },
        {
            "title": "btrfs-tools",
            "source": "packages",
            "url": "https://packages.debian.org/bookworm/btrfs-tools",
            "text": "Checksumming Copy on Write Filesystem utilities",
        },
        {
            "title": "WiFi / HowToUse",
            "source": "debian_wiki",
            "url": "https://wiki.debian.org/WiFi/HowToUse",
            "text": "This page describes how to configure a WiFi connection using NetworkManager and wpa_supplicant.",
        },
    ]

    with open(jsonl_file, "w", encoding="utf-8") as f:
        for r in sample_records:
            f.write(json.dumps(r) + "\n")

    # Test import
    count = import_jsonl_data(jsonl_file, db_path=db_file)
    assert count == 3

    # Test stats
    stats = get_knowledge_db_stats(db_path=db_file)
    assert stats["exists"] is True
    assert stats["count"] == 3
    assert stats["size_mb"] > 0

    # Search for package
    results = search_knowledge_db("what is 0ad game?", db_path=db_file)
    assert len(results) >= 1
    assert results[0]["title"] == "0ad"
    assert results[0]["source"] == "packages"

    # Search for wiki
    wifi_results = search_knowledge_db("wifi networkmanager wpa_supplicant", db_path=db_file)
    assert len(wifi_results) >= 1
    assert wifi_results[0]["title"] == "WiFi / HowToUse"


def test_import_jsonl_missing_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        import_jsonl_data(tmp_path / "nonexistent.jsonl")


KNOWLEDGE = Path(__file__).resolve().parent.parent / "src" / "aie" / "knowledge"


def test_assistant_knowledge_db_integration(tmp_path: Path) -> None:
    # Setup isolated knowledge db
    db_file = tmp_path / "rag_test.db"

    jsonl_file = tmp_path / "pkg.jsonl"
    with open(jsonl_file, "w", encoding="utf-8") as f:
        f.write(json.dumps({
            "title": "neofetch",
            "source": "packages",
            "url": "https://packages.debian.org/bookworm/neofetch",
            "text": "Shows Linux system information with an ASCII distribution logo.",
        }) + "\n")

    import_jsonl_data(jsonl_file, db_path=db_file)

    assistant = SimpleModeAssistant(
        str(KNOWLEDGE),
        provider=ExtractiveProvider(),
        knowledge_db_path=db_file,
    )
    result = assistant.process("what is neofetch system info?")

    assert result is True
    assert len(assistant.history) == 1
    last_turn = assistant.history[-1]
    assert last_turn["status"] == "answer"
    assert last_turn["confidence"] == "knowledge_db"
    assert last_turn["topic"] == "neofetch"
    assert "https://packages.debian.org/bookworm/neofetch" in str(last_turn["rag_sources"])


def test_assistant_knowledge_db_env_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_file = tmp_path / "env_test.db"
    monkeypatch.setenv("AIE_KNOWLEDGE_DB", str(db_file))

    jsonl_file = tmp_path / "pkg.jsonl"
    with open(jsonl_file, "w", encoding="utf-8") as f:
        f.write(json.dumps({
            "title": "ripgrep",
            "source": "packages",
            "url": "https://packages.debian.org/bookworm/ripgrep",
            "text": "Fast line-oriented search tool.",
        }) + "\n")

    import_jsonl_data(jsonl_file, db_path=db_file)

    assistant = SimpleModeAssistant(
        str(KNOWLEDGE),
        provider=ExtractiveProvider(),
    )
    assert assistant.knowledge_db_path == db_file
    result = assistant.process("what is ripgrep?")
    assert result is True
    assert assistant.history[-1]["topic"] == "ripgrep"
    assert assistant.history[-1]["confidence"] == "knowledge_db"
