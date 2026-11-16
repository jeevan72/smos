"""Repeatable local latency and streaming-work budgets, independent of models."""

import io
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from rich.console import Console

from aie import assistant, knowledge_db as db, rendering


def test_social_reply_p95_budget(monkeypatch, tmp_path):
    monkeypatch.setattr(assistant, "console", Console(quiet=True))
    engine = assistant.SimpleModeAssistant(str(tmp_path))
    engine.process("hi")
    durations = []
    for i in range(200):
        start = time.perf_counter()
        engine.process(("hello", "thanks", "good morning")[i % 3])
        durations.append((time.perf_counter() - start) * 1000)
    p95 = sorted(durations)[189]
    assert p95 < 15, f"Social reply p95 {p95:.2f} ms exceeds 15 ms"
    assert engine._provider is None and engine._rag is None


@pytest.mark.parametrize("workers", [1, 4])
def test_fts_latency_with_concurrent_readers(tmp_path, workers):
    path = tmp_path / "synthetic.db"
    conn = db.init_db(path)
    conn.executemany("INSERT INTO docs VALUES (?, ?, ?, ?)", (
        (f"tool{i}", f"device{i} documentation", "mandb", f"man:tool{i}") for i in range(8000)
    ))
    conn.commit()
    conn.close()

    def search(i):
        start = time.perf_counter()
        result = db.search_knowledge_db(f"device{i}", path)
        assert result[0]["title"] == f"tool{i}"
        return (time.perf_counter() - start) * 1000

    try:
        search(0)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            durations = sorted(pool.map(search, range(200)))
        assert durations[189] < 25, f"FTS p95 {durations[189]:.2f} ms exceeds 25 ms"
        assert len(db._READ_CACHE) <= db._READ_CACHE_LIMIT
    finally:
        db.close_knowledge_db_connections()


def test_render_construction_scales_with_time_not_tokens(monkeypatch):
    clock = [0.0]
    rendered = []
    monkeypatch.setattr(rendering.time, "perf_counter", lambda: clock[0])

    def tokens():
        for _ in range(10000):
            clock[0] += .0001
            yield "x"

    def render(text):
        rendered.append(text)
        return "preview"

    result = rendering.stream_answer(tokens(), "x", console=Console(file=io.StringIO()), render=render)
    assert result == "x" * 10001
    assert rendered[-1] == result
    assert 10 <= len(rendered) <= 17  # one virtual second at 15 FPS, plus initial/final


@pytest.mark.parametrize("error", [RuntimeError("stream failed"), KeyboardInterrupt()])
def test_stream_failure_flushes_partial_text(monkeypatch, error):
    rendered = []
    monkeypatch.setattr(rendering.time, "perf_counter", lambda: 1.0)

    def tokens():
        yield "partial"
        raise error

    def render(text):
        rendered.append(text)
        return text

    with pytest.raises(type(error)):
        rendering.stream_answer(tokens(), "start ", console=Console(file=io.StringIO()), render=render)
    assert rendered[-1] == "start partial"
