"""Route questions to reviewed walkthroughs and local documentation."""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from assistant.rag import tokenize
from assistant.retrieval import build_retriever


@dataclass(frozen=True)
class GuideSection:
    title: str
    steps: tuple[str, ...]
    numbered: bool = False


@dataclass(frozen=True)
class HelpGuide:
    title: str
    source: str
    sections: tuple[GuideSection, ...]
    start: int = 0
    check_wifi: bool = False


_HEADING = re.compile(r"^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
_NUMBERED = re.compile(r"^( {0,3})\d+[.)][ \t]+(.*)$")


def guide_sections(text: str, fallback_title: str) -> tuple[str, tuple[GuideSection, ...]]:
    """Use the document's structure without interpreting commands or links."""
    title = fallback_title
    lines = text.strip().splitlines()
    first_line = _HEADING.match(lines[0]) if lines else None
    if first_line and first_line[1] == "#":
        title = first_line[2]
        lines = lines[1:]
    sections = []
    section_title = "Overview"
    steps: list[str] = []
    block: list[str] = []
    numbered = False
    list_indent = None
    fence = ""

    def finish_step() -> None:
        body = "\n".join(block).strip()
        if body:
            steps.append(body)
        block.clear()

    def finish_section() -> None:
        finish_step()
        if steps:
            sections.append(GuideSection(section_title, tuple(steps), numbered))
        steps.clear()

    for line in lines:
        marker = _FENCE.match(line)
        if fence:
            block.append(line)
            if marker and marker[1].startswith(fence) and not marker[2].strip():
                fence = ""
            continue
        if marker:
            fence = marker[1]
            block.append(line)
            continue
        heading = _HEADING.match(line)
        if heading:
            finish_section()
            section_title = heading[2]
            numbered = False
            list_indent = None
            continue
        if not line.strip():
            if block:
                block.append("")
            continue
        item = _NUMBERED.match(line)
        if item and (list_indent is None or len(item[1]) <= list_indent):
            finish_step()
            list_indent = len(item[1])
            numbered = True
            block.append(item[2])
            continue
        if block and not block[-1] and not (list_indent is not None and line.startswith(" ")):
            finish_step()
            list_indent = None
        block.append(line)

    finish_section()
    return title, tuple(sections)


def is_large_text_request(question: str) -> bool:
    text = question.casefold().replace("’", "'")
    words = set(re.findall(r"[a-z]+", text))
    if "don't" in text or words & {
        "disable", "off", "smaller", "decrease", "reduce", "reset", "undo", "not",
        "browser", "firefox", "chrome", "terminal", "pdf", "website", "image", "icons",
    }:
        return False
    if re.search(r"\beasier to read\b|\b(?:text|fonts?) (?:is |are )?too small\b", text):
        return True
    has_text = bool(words & {"text", "font", "fonts", "letters"})
    enlarge = words & {"increase", "enlarge", "bigger", "larger", "large"}
    return has_text and bool(enlarge)


def _section_score(section: GuideSection, words: set[str]) -> int:
    title_words = set(tokenize(section.title))
    score = 2 * len(words & title_words)
    for word in words - title_words:
        if len(word) >= 4 and any(candidate.startswith(word) and len(candidate) - len(word) <= 3
                                  for candidate in title_words):
            score += 1
    return score


def find_help(question: str) -> HelpGuide | None:
    knowledge = Path(os.environ.get("SIMPLEMODE_KNOWLEDGE_DIR") or Path(__file__).resolve().parents[1] / "knowledge")
    matches = build_retriever([knowledge], engine="lexical").search(question, limit=1)
    if not matches:
        return None
    match = matches[0]
    try:
        text = match.source.read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = match.content
    title, sections = guide_sections(text, match.source.stem.replace("-", " ").title())
    if not sections:
        return None

    # Prefer a section the question names, then the first numbered procedure.
    words = set(tokenize(question)) - set(tokenize(title)) - {"connect", "install", "set", "setup"}
    normalized = question.casefold().replace("’", "'")
    if words & {"fix", "error", "failed", "failing", "broken", "problem", "troubleshoot"} or re.search(
        r"\b(?:can't|cannot|won't|not)\s+(?:connect|work|working)\b", normalized,
    ):
        words.add("troubleshooting")
    scores = [_section_score(section, words) for section in sections]
    start = scores.index(max(scores)) if any(scores) else next(
        (index for index, section in enumerate(sections) if section.numbered), 0,
    )
    bundled_wifi = Path(__file__).resolve().parents[1] / "knowledge" / "wifi.md"
    check_wifi = match.source == bundled_wifi and sections[start].title == "Quick Steps"
    if check_wifi:
        section = sections[start]
        check = "Wait for a Wi-Fi connection. If you just switched networks, check the network name in Settings."
        sections = (*sections[:start], GuideSection(section.title, (*section.steps, check), True), *sections[start + 1:])
    return HelpGuide(title, match.source.name, sections, start, check_wifi)


def wifi_connected() -> bool | None:
    """Check for a connected wireless device without probing the internet."""
    try:
        status = subprocess.run(
            ["nmcli", "-t", "-f", "TYPE,STATE", "device", "status"],
            env={**os.environ, "LC_ALL": "C"}, capture_output=True, text=True, timeout=2, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return "wifi:connected" in status.stdout.splitlines() if status.returncode == 0 else None
