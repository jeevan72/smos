"""Relevance metrics must count unique relevant documents, not chunk hits."""
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools.compare_retrieval import measure


def test_recall_at_three_counts_unique_documents_and_full_relevance_set():
    class Retriever:
        backend = "fixture"

        def search(self, query, limit):
            assert limit == 3
            return [SimpleNamespace(source=Path(name)) for name in ("wifi.md", "wifi.md", "ocr.md")]

    report = measure(Retriever(), [{"query": "fixture", "relevant": ["wifi.md", "ocr.md", "backup.md", "wifi.md"]}])
    assert report["top1_accuracy"] == 1
    assert report["recall_at_3"] == pytest.approx(2 / 3)
    assert report["results"][0]["recall3"] == pytest.approx(2 / 3)
    assert report["mrr_at_3"] == 1


def test_negative_rejection_is_separate_from_positive_recall():
    class Retriever:
        backend = "fixture"

        def search(self, query, limit):
            return []

    report = measure(Retriever(), [{"query": "no match", "relevant": []}])
    assert report["negative_rejection"] == 1
    assert report["recall_at_3"] is None
