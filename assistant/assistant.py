#!/usr/bin/env python3
"""SimpleMode OS local terminal assistant.

The assistant uses a local Markdown knowledge base and never requires network access.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

try:
    from rich import box
    from rich.console import Console, Group
    from rich.markdown import Markdown
    from rich.prompt import Prompt
    from rich.table import Table
    from rich.text import Text
    from rich.panel import Panel
except ImportError:
    print("Error: 'rich' library not installed. Run: pip install rich")
    raise SystemExit(1)

try:
    from rapidfuzz import fuzz, process as rf_process
except ImportError:
    fuzz = None
    rf_process = None

console = Console()
logger = logging.getLogger(__name__)

DICTIONARY = tuple(dict.fromkeys([
    "firefox", "chrome", "chromium", "thunderbird", "libreoffice", "gimp", "vlc",
    "terminal", "nautilus", "calculator", "settings", "files", "spotify", "discord",
    "install", "uninstall", "remove", "update", "upgrade", "download",
    "open", "close", "start", "stop", "restart", "reboot", "shutdown",
    "search", "find", "help", "configure", "change", "enable", "disable",
    "wifi", "bluetooth", "network", "internet", "connection", "wireless",
    "printer", "scanner", "display", "screen", "monitor", "resolution",
    "volume", "sound", "audio", "microphone", "speaker", "headphone",
    "battery", "power", "brightness", "keyboard", "mouse", "touchpad",
    "password", "username", "account", "login", "logout", "permission",
    "folder", "directory", "file", "document", "desktop", "wallpaper",
    "storage", "memory", "disk", "space", "backup", "restore",
    "software", "application", "program", "package", "repository",
    "system", "computer", "laptop", "performance", "process",
    "security", "firewall", "antivirus", "encryption",
    "theme", "appearance", "font", "icon", "cursor",
    "connect", "disconnect", "setup", "reset",
    "copy", "paste", "cut", "delete", "rename", "move",
    "print", "save", "share", "send", "receive",
    "sudo", "apt", "bash", "shell", "command", "root",
    "chmod", "chown", "grep", "linux", "ubuntu", "debian",
]))

OVERRIDES = {
    "wfi": "wifi", "wif": "wifi", "wiif": "wifi",
    "chorme": "chrome", "crhome": "chrome", "chrme": "chrome",
    "instal": "install", "intall": "install", "istall": "install", "intsall": "install",
    "upadte": "update", "udpate": "update", "udate": "update", "updte": "update",
    "donwload": "download", "downlod": "download", "dowload": "download",
    "pritn": "print", "prnter": "printer", "priner": "printer",
    "pasword": "password", "passwrod": "password", "passowrd": "password",
    "scren": "screen", "screan": "screen",
    "netwrok": "network", "netowrk": "network",
    "conect": "connect", "connetc": "connect",
    "bluethooth": "bluetooth", "bluetoth": "bluetooth", "blutooth": "bluetooth",
    "sofware": "software", "softwre": "software",
    "aplication": "application", "applcation": "application",
    "permision": "permission", "permssion": "permission",
    "termnial": "terminal", "temrinal": "terminal", "termnal": "terminal",
    "fierfox": "firefox", "fierfx": "firefox", "firfox": "firefox",
    "setings": "settings", "settngs": "settings",
    "seach": "search", "serach": "search",
    "hlep": "help", "helo": "help",
    "opne": "open", "oepn": "open",
    "clsoe": "close", "clos": "close",
    "delte": "delete", "deleet": "delete",
    "restar": "restart", "restrat": "restart",
    "shutdwon": "shutdown", "shtdown": "shutdown",
    "linus": "linux", "linx": "linux",
    "ubunt": "ubuntu", "ubunti": "ubuntu",
}

SKIP_WORDS = {
    "how", "what", "where", "when", "why", "which", "who", "whom", "the", "this", "that",
    "these", "those", "there", "here", "is", "are", "was", "were", "been", "being", "be", "am",
    "do", "does", "did", "done", "doing", "have", "has", "had", "having", "will", "would", "shall",
    "should", "can", "could", "may", "might", "must", "not", "no", "yes", "and", "but", "or", "if",
    "then", "else", "to", "for", "from", "with", "without", "in", "on", "at", "by", "of", "up", "my",
    "your", "his", "her", "its", "our", "their", "me", "you", "him", "it", "us", "them", "get", "got",
    "set", "let", "put", "run", "use", "try", "ask", "say", "see", "go", "want", "need", "know", "like",
    "make", "take", "give", "tell", "show", "keep", "very", "just", "also", "too", "now", "all", "any",
    "some", "each", "every", "about", "after", "before", "into", "over", "under", "between", "please",
    "thanks", "thank", "sorry", "okay", "new", "old", "big", "small", "good", "bad", "best", "more", "most",
    "much",
}

STOP_WORDS = SKIP_WORDS | {"a", "an", "i", "me", "my", "please"}

INTENT_TERMS = {
    "network": ("connect", "wifi", "wi-fi", "internet", "wireless", "network", "online", "router", "ethernet"),
    "printer": ("print", "printer", "printing", "scanner", "scan", "cups", "paper", "ink"),
    "updates": ("update", "updates", "upgrade", "patch", "outdated", "security"),
    "software": ("install", "software", "application", "app", "package", "program", "snap", "flatpak"),
    "permissions": ("permission", "denied", "access", "sudo", "root", "privilege", "ownership"),
    "files": ("file", "folder", "directory", "copy", "move", "delete", "rename", "disk", "storage"),
    "terminal": ("terminal", "command", "bash", "shell", "cli", "console", "script"),
}

CONTROL_COMMANDS = {
    "quit": {"quit", "exit", "bye", "goodbye"},
    "topics": {"topics", "topic", "help", "list topics", "list topic"},
}


@dataclass(frozen=True)
class Correction:
    original: str
    replacement: str
    confidence: float
    explicit: bool = False


@dataclass(frozen=True)
class SearchResult:
    topic: str
    content: str
    score: float
    margin: float
    confidence: str
    alternatives: tuple[str, ...] = ()


@dataclass(frozen=True)
class KnowledgeDiagnostic:
    level: str
    message: str


def levenshtein(a: str, b: str) -> int:
    previous = list(range(len(b) + 1))
    for i, char_a in enumerate(a, 1):
        current = [i]
        for j, char_b in enumerate(b, 1):
            current.append(min(
                current[-1] + 1,
                previous[j] + 1,
                previous[j - 1] + (char_a != char_b),
            ))
        previous = current
    return previous[-1]


def _preserve_case(original: str, replacement: str) -> str:
    if original.isupper():
        return replacement.upper()
    if original[:1].isupper():
        return replacement.capitalize()
    return replacement


def _protected_token(token: str) -> bool:
    return (
        len(token) <= 2
        or token.isdigit()
        or token.lower() in SKIP_WORDS
        or "/" in token
        or "\\" in token
        or "@" in token
        or "." in token
        or "://" in token
        or any(char in token for char in "`$;&|=\"")
    )


def correction_candidate(word: str) -> Correction | None:
    lower = word.lower()
    if _protected_token(word) or lower in DICTIONARY:
        return None
    if lower in OVERRIDES:
        return Correction(word, _preserve_case(word, OVERRIDES[lower]), 1.0, True)

    max_distance = 1 if len(lower) <= 5 else 2
    best: tuple[str, float] | None = None
    if rf_process is not None and fuzz is not None:
        result = rf_process.extractOne(lower, DICTIONARY, scorer=fuzz.ratio)
        if result:
            term, score, _ = result
            threshold = 94 if len(lower) <= 4 else 88 if len(lower) <= 7 else 84
            if score >= threshold and abs(len(term) - len(lower)) <= max_distance:
                best = (term, score / 100)
    else:
        for term in DICTIONARY:
            if abs(len(term) - len(lower)) > max_distance:
                continue
            distance = levenshtein(lower, term)
            if 0 < distance <= max_distance:
                score = 1 - (distance / max(len(lower), len(term)))
                if best is None or score > best[1]:
                    best = (term, score)

    if best is None:
        return None
    return Correction(word, _preserve_case(word, best[0]), best[1])


def fix_word(word: str):
    """Return a high-confidence correction while preserving the old API."""
    candidate = correction_candidate(word)
    if candidate is None:
        return word, False
    return candidate.replacement, True


def correction_candidates(text: str) -> tuple[Correction, ...]:
    return tuple(candidate for _, _, candidate in _correction_spans(text))


def _correction_spans(text: str) -> tuple[tuple[int, int, Correction], ...]:
    spans: list[tuple[int, int, Correction]] = []
    in_quotes = False
    for match in re.finditer(r"[A-Za-z][A-Za-z0-9_.:/@+-]*|[^A-Za-z]+", text):
        token = match.group(0)
        if token.count('"') % 2:
            in_quotes = not in_quotes
        if in_quotes or not token.isalpha():
            continue
        candidate = correction_candidate(token)
        if candidate:
            spans.append((match.start(), match.end(), candidate))
    return tuple(spans)


def fix_sentence(text: str):
    """Return the text with high-confidence candidates applied."""
    spans = _correction_spans(text)
    if not spans:
        return text, []
    result = text
    fixes: list[tuple[str, str]] = []
    for start, end, candidate in reversed(spans):
        original = result[start:end]
        replacement = _preserve_case(original, candidate.replacement)
        result = result[:start] + replacement + result[end:]
        fixes.append((original, replacement))
    return result, list(reversed(fixes))



def normalize_text(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.casefold().replace("wi-fi", "wifi")).strip()


def tokenize(text: str) -> tuple[str, ...]:
    return tuple(token for token in normalize_text(text).split() if len(token) > 1 and token not in STOP_WORDS)


def parse_control_command(text: str) -> str | None:
    normalized = normalize_text(text)
    if normalized in CONTROL_COMMANDS["quit"]:
        return "quit"
    if normalized in CONTROL_COMMANDS["topics"]:
        return "topics"
    return None


def detect_intent(text: str) -> str:
    normalized = normalize_text(text)
    if re.match(r"^(hi|hello|hey|good morning|good evening)\b", normalized):
        return "greeting"
    if re.match(r"^(thanks|thank you|thx|ty|cheers)\b", normalized):
        return "thanks"
    tokens = set(tokenize(text))
    scores = {
        topic: sum(1 for term in terms if normalize_text(term) in tokens)
        for topic, terms in INTENT_TERMS.items()
    }
    if "network" in tokens or "wifi" in tokens or "internet" in tokens or "wireless" in tokens:
        return "network"
    if "printer" in tokens or "printing" in tokens or "scanner" in tokens or "scan" in tokens:
        return "printer"
    if "permission" in tokens or "denied" in tokens or "sudo" in tokens or "root" in tokens:
        return "permissions"
    best_topic, best_score = max(scores.items(), key=lambda item: (item[1], item[0]))
    if best_score == 0:
        return "unknown"
    return best_topic


class PageTree:
    def __init__(self, knowledge_dir: str):
        self.knowledge_dir = Path(knowledge_dir).resolve()
        self.index: dict[str, list[str]] = {}
        self.docs: dict[str, str] = {}
        self.diagnostics: list[KnowledgeDiagnostic] = []
        self._load()

    def _load(self) -> None:
        index_file = self.knowledge_dir / "index.json"
        if not index_file.is_file():
            raise ValueError(f"Knowledge index not found: {index_file}")
        try:
            data = json.loads(index_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise ValueError(f"Could not read knowledge index: {error}") from error
        if not isinstance(data, dict):
            raise ValueError("Knowledge index must be an object")

        for topic, keywords in data.items():
            if not isinstance(topic, str) or not isinstance(keywords, list) or not all(isinstance(item, str) for item in keywords):
                self.diagnostics.append(KnowledgeDiagnostic("warning", f"Ignoring malformed topic: {topic!r}"))
                continue
            self.index[topic] = list(dict.fromkeys(keywords))

        for md_file in sorted(self.knowledge_dir.glob("*.md")):
            try:
                content = md_file.read_text(encoding="utf-8")
            except OSError as error:
                self.diagnostics.append(KnowledgeDiagnostic("warning", f"Could not read {md_file.name}: {error}"))
                continue
            if not content.strip():
                self.diagnostics.append(KnowledgeDiagnostic("warning", f"Ignoring empty document: {md_file.name}"))
                continue
            self.docs[md_file.stem] = content

        for topic in sorted(set(self.index) - set(self.docs)):
            self.diagnostics.append(KnowledgeDiagnostic("warning", f"Indexed topic has no document: {topic}"))
        for topic in sorted(set(self.docs) - set(self.index)):
            self.diagnostics.append(KnowledgeDiagnostic("warning", f"Document is not indexed: {topic}.md"))

        if not self.docs:
            raise ValueError(f"No readable Markdown documents found in {self.knowledge_dir}")

    def search(self, query: str, intent: str | None = None) -> list[tuple[str, float]]:
        query_tokens = tokenize(query)
        if not query_tokens:
            return []
        scored: list[tuple[str, float]] = []
        for topic in sorted(self.docs):
            keywords = {normalize_text(item) for item in self.index.get(topic, [])}
            topic_tokens = set(tokenize(topic))
            body_tokens = set(tokenize(self.docs[topic]))
            score = 0.0
            for token in query_tokens:
                if token in topic_tokens:
                    score += 6
                if token in keywords:
                    score += 4
                elif any(len(token) >= 4 and (token in keyword or keyword in token) for keyword in keywords):
                    score += 1
                if token in body_tokens:
                    score += 0.5
            if intent == topic or (intent == "network" and topic == "wifi"):
                score += 3
            if score:
                scored.append((topic, round(score / max(1, len(query_tokens)), 3)))
        return sorted(scored, key=lambda item: (-item[1], item[0]))

    def lookup_detailed(self, query: str, intent: str | None = None) -> SearchResult | None:
        ranked = self.search(query, intent)
        if not ranked:
            return None
        topic, score = ranked[0]
        second = ranked[1][1] if len(ranked) > 1 else 0.0
        margin = round(score - second, 3)
        confidence = "high" if score >= 3.0 and margin >= 0.75 else "medium" if score >= 1.5 and margin >= 0.35 else "low"
        return SearchResult(topic, self.docs[topic], score, margin, confidence, tuple(item[0] for item in ranked[1:4]))

    def lookup(self, query: str):
        result = self.lookup_detailed(query)
        if result is None or result.confidence == "low":
            return None
        return result.topic, result.content

    def related_topics(self, topic: str, query: str) -> tuple[str, ...]:
        ranked = self.search(query)
        return tuple(item[0] for item in ranked if item[0] != topic)[:3]

    def get_doc(self, doc_id: str):
        return self.docs.get(doc_id)

    def list_topics(self):
        return sorted(self.docs)


def _safe_text(value: str) -> Text:
    return Text(value)


class SimpleModeAssistant:
    def __init__(self, knowledge_dir: str, mode: str = "beginner", confirm_fn: Callable[[str], str] | None = None):
        self.pagetree = PageTree(knowledge_dir)
        self.mode = mode
        self.history: list[dict[str, object]] = []
        self.confirm_fn = confirm_fn or (lambda prompt: Prompt.ask(prompt, choices=["y", "n"], default="y"))

    def greet(self):
        greetings = {
            "elder": "Hello! I can help with simple, step-by-step computer questions.",
            "beginner": "Hi! Ask me about Wi-Fi, printers, software, files, permissions, or the terminal.",
            "advanced": "SimpleMode Assistant ready. Ask about networking, packages, permissions, files, or the terminal.",
        }
        console.print(Panel(greetings.get(self.mode, greetings["beginner"]), title="🤖 SimpleMode Assistant", border_style="bright_blue", box=box.ROUNDED))
        self._show_topics()

    def _confirm_corrections(self, text: str, candidates: tuple[Correction, ...]) -> tuple[str, bool]:
        spans = _correction_spans(text)
        if not spans:
            return text, False
        changes = ", ".join(f"{item.original} → {item.replacement}" for item in candidates)
        console.print(_safe_text(f"I think you meant: {changes}"))
        answer = self.confirm_fn("Use this correction? [Y/n]")
        if str(answer).casefold() not in {"y", "yes"}:
            return text, False
        corrected = text
        for start, end, candidate in reversed(spans):
            original = corrected[start:end]
            replacement = _preserve_case(original, candidate.replacement)
            corrected = corrected[:start] + replacement + corrected[end:]
        return corrected, True


    def process(self, user_input: str) -> bool:
        original = user_input.strip()
        control = parse_control_command(original)
        turn: dict[str, object] = {"query": original, "control": control}
        if control == "quit":
            console.print(Panel("Goodbye! 👋", border_style="bright_blue"))
            turn["status"] = "quit"
            self.history.append(turn)
            return False
        if control == "topics":
            self._show_topics()
            turn["status"] = "topics"
            self.history.append(turn)
            return True

        candidates = correction_candidates(original)
        query, corrected = self._confirm_corrections(original, candidates)
        intent = detect_intent(query)
        turn.update({
            "corrected": query,
            "corrections": [candidate.replacement for candidate in candidates],
            "intent": intent,
            "correction_accepted": corrected,
        })

        if intent == "greeting":
            console.print(Panel("Hello! What can I help you with?", title="🤖 Assistant", border_style="bright_blue"))
            turn["status"] = "greeting"
            self.history.append(turn)
            return True
        if intent == "thanks":
            console.print(Panel("You're welcome!", title="🤖 Assistant", border_style="bright_blue"))
            turn["status"] = "thanks"
            self.history.append(turn)
            return True

        result = self.pagetree.lookup_detailed(query, intent)
        if result is None:
            self._show_no_match(query)
            turn["status"] = "no_match"
        elif result.confidence == "low":
            self._show_ambiguous(result)
            turn.update({"status": "ambiguous", "topic": result.topic, "confidence": result.confidence})
        else:
            self._show_result(result, query)
            turn.update({"status": "answer", "topic": result.topic, "confidence": result.confidence, "score": result.score})
        self.history.append(turn)
        return True

    def _show_result(self, result: SearchResult, query: str) -> None:
        intro = {
            "elder": "Here are the steps:",
            "beginner": "Here is the most relevant guide:",
            "advanced": f"Topic: {result.topic} (confidence: {result.confidence})",
        }.get(self.mode, "Here is the most relevant guide:")
        body = Group(Text.from_markup(intro + "\n\n"), Markdown(result.content))
        console.print(Panel(body, title=f"🤖 Assistant — {result.topic}", border_style="bright_blue", box=box.ROUNDED))
        related = self.pagetree.related_topics(result.topic, query)
        if related:
            console.print(_safe_text(f"Related topics: {', '.join(related)}"))

    def _show_ambiguous(self, result: SearchResult) -> None:
        choices = (result.topic,) + result.alternatives
        console.print(Panel(_safe_text(f"I found several possible topics: {', '.join(choices)}\nPlease mention the topic you mean."), title="🤖 Assistant", border_style="yellow"))

    def _show_no_match(self, query: str) -> None:
        console.print(Panel(_safe_text(f"I couldn't find a confident answer for: {query}\nTry one of these topics:"), title="🤖 Assistant", border_style="yellow"))
        self._show_topics()

    def _show_topics(self):
        table = Table(title="Available Topics", box=box.SIMPLE_HEAVY, border_style="bright_blue")
        table.add_column("Topic", style="bold cyan")
        table.add_column("Keywords", style="dim")
        for topic in self.pagetree.list_topics():
            table.add_row(topic, ", ".join(self.pagetree.index.get(topic, [])[:5]))
        console.print(table)
        console.print()


def main():
    parser = argparse.ArgumentParser(description="SimpleMode OS Terminal Assistant")
    parser.add_argument("--knowledge", default="knowledge", help="Path to knowledge directory")
    parser.add_argument("--mode", default="beginner", choices=["elder", "beginner", "advanced"], help="User mode")
    parser.add_argument("--debug", action="store_true", help="Show diagnostic logging")
    args = parser.parse_args()
    if args.debug:
        logging.basicConfig(level=logging.DEBUG)

    knowledge_dir = args.knowledge
    if not os.path.isabs(knowledge_dir):
        knowledge_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", knowledge_dir)
    if not os.path.isdir(knowledge_dir):
        console.print(_safe_text(f"Error: Knowledge directory not found: {knowledge_dir}"))
        return 1

    try:
        assistant = SimpleModeAssistant(knowledge_dir, args.mode)
    except (OSError, ValueError) as error:
        console.print(_safe_text(f"Error: Knowledge base is unavailable: {error}"))
        return 1

    console.rule("[bold bright_blue]SimpleMode OS — Terminal Assistant[/]")
    console.print(_safe_text(f"Mode: {args.mode} | Type topics for help | quit to exit"))
    assistant.greet()
    while True:
        try:
            user_input = Prompt.ask("\n[bold green]You[/]")
            if not user_input.strip():
                continue
            try:
                if not assistant.process(user_input.strip()):
                    break
            except Exception as error:
                logger.exception("Assistant request failed")
                console.print(_safe_text(f"I couldn't process that request: {error}"))
        except (KeyboardInterrupt, EOFError):
            console.print(Panel("Goodbye! 👋", border_style="bright_blue"))
            break
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
