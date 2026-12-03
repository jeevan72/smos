import subprocess
from pathlib import Path

import pytest

from . import help_search
from .help_search import find_help, guide_sections, is_large_text_request, wifi_connected


KNOWLEDGE = Path(__file__).resolve().parents[1] / "knowledge"


@pytest.mark.parametrize("question", [
    "Can you make my fonts bigger?",
    "How do I enable Large Text?",
    "My text is too small",
    "Make everything easier to read",
])
def test_positive_requests_open_the_large_text_walkthrough(question):
    assert is_large_text_request(question)


@pytest.mark.parametrize("question", [
    "How do I turn off Large Text?",
    "Don't make text bigger",
    "How do I increase the font size in Firefox?",
    "How do I connect to Wi-Fi?",
])
def test_other_requests_fall_back_to_help_search(question):
    assert not is_large_text_request(question)


@pytest.mark.parametrize(("question", "source", "section", "check_wifi"), [
    ("How do I connect to Wi-Fi?", "wifi.md", "Quick Steps", True),
    ("How do I connect to Wi-Fi from the terminal?", "wifi.md", "Connect via Terminal", False),
    ("How do I fix my Wi-Fi connection?", "wifi.md", "Troubleshooting", False),
    ("How do I set up a printer?", "printer.md", "Quick Steps", False),
    ("How do I scan with my printer?", "printer.md", "Scanner Setup", False),
    ("How do I install an app?", "software.md", "Using the Software Center (Easiest)", False),
    ("How do I update Ubuntu?", "updates.md", "Quick Steps", False),
])
def test_search_starts_in_a_relevant_section(monkeypatch, tmp_path, question, source, section, check_wifi):
    monkeypatch.delenv("SIMPLEMODE_KNOWLEDGE_DIR", raising=False)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    guide = find_help(question)
    assert guide is not None
    assert guide.source == source
    assert guide.sections[guide.start].title == section
    assert guide.check_wifi is check_wifi


def test_search_handles_no_matches(monkeypatch, tmp_path):
    monkeypatch.setenv("SIMPLEMODE_KNOWLEDGE_DIR", str(tmp_path))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    assert find_help("quasars") is None


@pytest.mark.parametrize("source", sorted(KNOWLEDGE.glob("*.md")), ids=lambda source: source.stem)
def test_every_bundled_document_produces_steps(source):
    title, sections = guide_sections(source.read_text(encoding="utf-8"), source.stem)
    assert title and sections
    assert all(section.title and all(section.steps) for section in sections)


def test_numbered_steps_keep_their_code_and_nested_lists():
    title, sections = guide_sections(
        "# Demo\n\n## Steps\n\n1. Use the example:\n\n"
        "   ```sh\n   # Example\n\n   echo test\n   ```\n"
        "   1. Nested detail\n2. Check the result\n\n## Background\n\nRead this.\n",
        "Fallback",
    )
    assert title == "Demo"
    assert sections[0].steps == (
        "Use the example:\n\n   ```sh\n   # Example\n\n   echo test\n   ```\n   1. Nested detail",
        "Check the result",
    )
    assert sections[1].steps == ("Read this.",)


@pytest.mark.parametrize(("output", "returncode", "expected"), [
    ("ethernet:connected\nwifi:disconnected\n", 0, False),
    ("wifi:connecting\n", 0, False),
    ("wifi:connected\n", 0, True),
    ("wifi:connected\n", 1, None),
])
def test_wifi_check_only_confirms_an_active_wireless_device(monkeypatch, output, returncode, expected):
    def run(argv, **options):
        assert argv == ["nmcli", "-t", "-f", "TYPE,STATE", "device", "status"]
        assert options["timeout"] == 2
        return subprocess.CompletedProcess(argv, returncode, stdout=output)

    monkeypatch.setattr(help_search.subprocess, "run", run)
    assert wifi_connected() is expected
