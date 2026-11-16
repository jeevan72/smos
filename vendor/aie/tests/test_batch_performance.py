"""Redirected answers bypass terminal layout without altering their text."""

import io

import pytest
from rich.console import Console

from aie import assistant, rendering


@pytest.mark.parametrize("mode", ["beginner", "code"])
def test_batch_answers_skip_markdown_layout(monkeypatch, mode):
    output = io.StringIO()
    monkeypatch.setattr(assistant, "console", Console(file=output, width=12))
    def expensive_layout(*args):
        raise AssertionError("Batch answers must not build a terminal panel")
    monkeypatch.setattr(rendering, "answer_panel", expensive_layout)
    answer = '[red]literal[/red]\n```bash\necho "long line that must stay intact"\n```'
    class Provider:
        def answer(self, *args, **kwargs):
            return answer
    engine = assistant.SimpleModeAssistant("", mode=mode, provider=Provider())
    assert engine._fetch_answer("question", "context", "header", "title") == answer
    assert answer in output.getvalue()
    assert "\x1b[" not in output.getvalue()


def test_interactive_answers_keep_the_terminal_renderer(monkeypatch):
    output = io.StringIO()
    monkeypatch.setattr(assistant, "console", Console(file=output, force_terminal=True))
    rendered = []
    monkeypatch.setattr(rendering, "answer_panel", lambda *args: rendered.append(args) or "rendered")
    class Provider:
        def answer(self, *args, **kwargs):
            return "answer"
    engine = assistant.SimpleModeAssistant("", provider=Provider())
    engine._fetch_answer("question", "context", "header", "title")
    assert rendered == [("answer", "header", "title", "beginner")]
