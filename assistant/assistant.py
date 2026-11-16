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
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

try:
    from .intents import DEFAULT_CLASSIFIER, RequestKind, classify_request
    from .providers import AnswerProvider, DEFAULT_MODEL, ExtractiveProvider, build_provider
    from .rag import LocalRag, RagChunk, RagRouter
    from .retrieval import build_retriever
    from .system_context import SystemContextCollector, SystemFact
    from .safety import SafetyLevel, confirm, evaluate_argv
    from .ocr import OcrError, extract_text
except ImportError:  # Direct execution from the installed assistant directory.
    from intents import DEFAULT_CLASSIFIER, RequestKind, classify_request
    from providers import AnswerProvider, DEFAULT_MODEL, ExtractiveProvider, build_provider
    from rag import LocalRag, RagChunk, RagRouter
    from retrieval import build_retriever
    from system_context import SystemContextCollector, SystemFact
    from safety import SafetyLevel, confirm, evaluate_argv
    from ocr import OcrError, extract_text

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
    "toolbox", "linutil",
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
    "toolbox": ("toolbox", "linutil", "system maintenance", "system toolbox"),
}

CONTROL_COMMANDS = {
    "quit": {"quit", "exit", "bye", "goodbye"},
    "topics": {"topics", "topic", "help", "list topics", "list topic"},
    "commands": {"commands", "command", "aie commands", "package commands"},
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


@dataclass(frozen=True)
class PackagePlan:
    action: str
    package: str
    commands: tuple[tuple[str, ...], ...]

    @property
    def argv(self) -> tuple[str, ...]:
        """Compatibility accessor for the one-command package plan."""
        return self.commands[0]


def package_plan(text: str) -> PackagePlan | None:
    """Recognise a single safe-to-tokenise package request without using the LLM."""
    normalized = text.strip().casefold()
    if normalized in {"update", "upgrade", "update and upgrade"}:
        manager = "nala" if shutil.which("nala") else "apt"
        return PackagePlan("update and upgrade", "the system", (("sudo", manager, "update"), ("sudo", manager, "upgrade")))
    match = re.fullmatch(r"\s*(?:sudo\s+)?(?:apt\s+)?(install|remove|uninstall|purge)\s+([A-Za-z0-9][A-Za-z0-9+._:-]*)\s*", text, re.IGNORECASE)
    if not match:
        return None
    requested_action, package = match.groups()
    action = {"install": "install", "remove": "remove", "uninstall": "remove", "purge": "purge"}[requested_action.casefold()]
    # Nala is preferred when it already exists. Installing Nala itself must
    # bootstrap through apt; trying to invoke an uninstalled package manager
    # would fail before the confirmation gate can do useful work.
    manager = "nala" if package != "nala" and shutil.which("nala") else "apt"
    return PackagePlan(action, package, (("sudo", manager, action, package),))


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
    if normalized in CONTROL_COMMANDS["commands"]:
        return "commands"
    return None


def detect_intent(text: str) -> str:
    normalized = normalize_text(text)
    if re.match(r"^(hi|hello|hey|good morning|good evening)\b", normalized):
        return "greeting"
    if re.match(r"^(thanks|thank you|thx|ty|cheers)\b", normalized):
        return "thanks"
    tokens = set(tokenize(text))
    # Keep these user-visible, high-certainty routes explicit. The TF-IDF model
    # handles the remaining overlapping requests (such as software vs updates).
    if tokens & {"network", "wifi", "internet", "wireless", "ethernet"}:
        return "network"
    if tokens & {"printer", "printing", "scanner", "scan"}:
        return "printer"
    if tokens & {"toolbox", "linutil"}:
        return "toolbox"
    if tokens & {"permission", "denied", "sudo", "root", "ownership"}:
        return "permissions"
    return DEFAULT_CLASSIFIER.classify(text).label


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
    def __init__(self, knowledge_dir: str, mode: str = "beginner", confirm_fn: Callable[[str], str] | None = None, provider: AnswerProvider | None = None, rag_knowledge_dirs: Iterable[str | Path] = (), system_context: SystemContextCollector | None = None, action_confirm_fn: Callable[[str], str] | None = None, action_runner: Callable[[tuple[str, ...]], int] | None = None, learned_dir: str | Path | None = None, rag_policy_path: str | Path | None = None, retrieval_engine: str | None = None):
        self.pagetree = PageTree(knowledge_dir)
        self.mode = mode
        self.history: list[dict[str, object]] = []
        self.confirm_fn = confirm_fn or (lambda prompt: Prompt.ask(prompt, choices=["y", "n"], default="y"))
        self.provider = provider or build_provider()
        self.learned_dir = Path(learned_dir).resolve() if learned_dir else (Path.home() / ".local/share/smos/learned")
        self._knowledge_roots = (knowledge_dir, *rag_knowledge_dirs, self.learned_dir)
        self._rag: LocalRag | None = None
        self._rag_policy_path = rag_policy_path
        self._retrieval_engine = retrieval_engine
        self.rag_router = RagRouter()
        self.system_context = system_context or SystemContextCollector()
        self.action_confirm_fn = action_confirm_fn or confirm
        self.action_runner = action_runner or self._run_action

    @property
    def rag(self) -> LocalRag:
        """Load documentation only when a turn actually needs retrieval."""
        if self._rag is None:
            self._rag = build_retriever(self._knowledge_roots, engine=self._retrieval_engine, policy_path=self._rag_policy_path)
        return self._rag

    def learn(self, text: str, topic: str | None = None) -> Path:
        """Record an explicit user lesson or problem-fix pair into local persistent knowledge."""
        text = text.strip()
        if not topic:
            if ":" in text:
                parts = text.split(":", 1)
                topic = parts[0].strip()
                content = parts[1].strip()
            else:
                words = [w for w in re.findall(r"[a-zA-Z0-9]+", text) if len(w) > 2]
                topic = " ".join(words[:3]).title() if words else "Lesson"
                content = text
        else:
            content = text

        slug = re.sub(r"[^a-z0-9]+", "_", topic.casefold()).strip("_") or "learned_lesson"
        file_path = self.learned_dir / f"{slug}.md"

        body = (
            f"# {topic.title()} (Learned Experience)\n\n"
            f"> Locally learned rule from user experience.\n\n"
            f"## Guidance\n{content}\n"
        )
        self.learned_dir.mkdir(parents=True, exist_ok=True)
        file_path.write_text(body, encoding="utf-8")
        if self._rag is not None:
            self._rag.reload()
        return file_path

    @staticmethod
    def _run_action(argv: tuple[str, ...]) -> int:
        return subprocess.run(argv, check=False).returncode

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

    @staticmethod
    def _quick_file_extension_answer(query: str) -> str | None:
        """Handle the common shell-script extension question without model latency."""
        normalized = re.sub(r"[?!.]+$", "", query.casefold().strip())
        normalized = re.sub(r"\s+", " ", normalized)
        if re.fullmatch(
            r"(?:(?:what(?: is| does)?|meaning of|explain)\s+)?(?:a\s+)?\.sh(?:\s+(?:file|extension))?",
            normalized,
        ) or normalized in {"what .sh", "what does .sh mean", "what is .sh"}:
            return "A `.sh` file is a plain-text shell script: a file containing commands for a shell such as Bash."
        return None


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
        if control == "commands":
            self._show_commands()
            turn["status"] = "commands"
            self.history.append(turn)
            return True

        if original.casefold().startswith("learn ") or original.casefold().startswith("teach "):
            lesson_content = original.split(maxsplit=1)[1]
            saved = self.learn(lesson_content)
            console.print(Panel(
                f"Saved to local knowledge base:\n[bold cyan]{saved}[/]\n\n"
                f"🧠 This experience will now automatically guide future answers.",
                title="🤖 Assistant — Learned Experience",
                border_style="green",
                box=box.ROUNDED,
            ))
            turn["status"] = "learned"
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

        quick_answer = self._quick_file_extension_answer(query)
        if quick_answer:
            console.print(Panel(
                _safe_text(quick_answer),
                title="🤖 Assistant",
                border_style="bright_blue",
            ))
            turn.update({"status": "answer", "topic": "shell_script_extension", "confidence": "deterministic"})
            self.history.append(turn)
            return True

        plan = package_plan(query)
        if plan is not None:
            self._process_package_plan(plan, turn)
            self.history.append(turn)
            return True
        if classify_request(query) is RequestKind.PACKAGE_REQUEST:
            console.print(Panel(
                _safe_text("For safety, package actions must use exactly one package name, for example:\n\naie install cmake\n\naie purge package-name\n\nNothing has run."),
                title="🤖 Assistant — package request",
                border_style="yellow",
            ))
            turn.update({"status": "package_request_needs_clarification"})
            self.history.append(turn)
            return True

        route = self.rag_router.route(query)
        # Prioritize locally learned user experiences first, then general RAG if routed
        # Simple requests need no general index unless user knowledge exists.
        has_learned = self.learned_dir.is_dir() and any(
            path.suffix.lower() in {".md", ".txt", ".rst"}
            for path in self.learned_dir.rglob("*")
        )
        candidate_chunks = self.rag.search(query) if route != "simple" or has_learned else ()
        learned_chunks = tuple(c for c in candidate_chunks if "learned" in str(c.source).lower())
        if learned_chunks:
            rag_chunks = candidate_chunks
        else:
            rag_chunks = candidate_chunks if route in {"rag", "system"} else ()
        facts = self.system_context.collect(query, intent) if route == "system" else ()
        turn.update({"route": route, "rag_sources": [str(chunk.source) for chunk in rag_chunks], "system_context": [fact.name for fact in facts]})

        if rag_chunks or facts:
            self._show_rag_result(rag_chunks, facts, query)
            turn.update({"status": "answer", "topic": rag_chunks[0].document if rag_chunks else "system diagnostics", "confidence": "retrieved"})
        else:
            result = self.pagetree.lookup_detailed(query, intent)
            if result is None:
                if isinstance(self.provider, ExtractiveProvider):
                    self._show_no_match(query)
                    turn["status"] = "no_match"
                else:
                    self._show_model_fallback(query)
                    turn.update({"status": "answer", "topic": "model", "confidence": "model"})
            elif result.confidence == "low":
                self._show_ambiguous(result)
                turn.update({"status": "ambiguous", "topic": result.topic, "confidence": result.confidence})
            else:
                self._show_result(result, query)
                turn.update({"status": "answer", "topic": result.topic, "confidence": result.confidence, "score": result.score})
        self.history.append(turn)
        return True

    def _process_package_plan(self, plan: PackagePlan, turn: dict[str, object]) -> None:
        decisions = tuple(evaluate_argv(argv) for argv in plan.commands)
        blocked = next((decision for decision in decisions if decision.level is SafetyLevel.BLOCK), None)
        if blocked is not None:
            console.print(Panel(_safe_text(blocked.explanation), title="🤖 Assistant", border_style="red"))
            turn.update({"status": "blocked", "action": plan.action, "package": plan.package})
            return

        command_text = "\n".join(f"Command: {' '.join(argv)}" for argv in plan.commands)
        console.print(Panel(
            _safe_text(f"I can {plan.action} {plan.package}.\n\n{command_text}\n\nNothing has run yet."),
            title="🤖 Assistant — package plan",
            border_style="bright_blue",
        ))
        answer = self.action_confirm_fn(f"Run this command? [y/N]")
        approved = answer if isinstance(answer, bool) else str(answer).casefold() in {"y", "yes"}
        if not approved:
            console.print(_safe_text("Cancelled. No changes were made."))
            turn.update({"status": "cancelled", "action": plan.action, "package": plan.package})
            return
        returncode = 0
        for argv in plan.commands:
            returncode = self.action_runner(argv)
            if returncode != 0:
                break
        message = "Package command completed." if returncode == 0 else f"Package command ended with status {returncode}."
        console.print(_safe_text(message))
        turn.update({"status": "executed", "action": plan.action, "package": plan.package, "returncode": returncode})

    def _show_result(self, result: SearchResult, query: str) -> None:
        intro = {
            "elder": "Here are the steps:",
            "beginner": "Here is the most relevant guide:",
            "advanced": f"Topic: {result.topic} (confidence: {result.confidence})",
        }.get(self.mode, "Here is the most relevant guide:")
        try:
            answer = self.provider.answer(query, result.content, self.mode)
        except RuntimeError as error:
            answer = result.content + f"\n\n> Local model unavailable: {error}"
        body = Group(Text.from_markup(intro + "\n\n"), Markdown(answer))
        console.print(Panel(body, title=f"🤖 Assistant — {result.topic}", border_style="bright_blue", box=box.ROUNDED))
        related = self.pagetree.related_topics(result.topic, query)
        if related:
            console.print(_safe_text(f"Related topics: {', '.join(related)}"))

    def _show_rag_result(self, chunks: tuple[RagChunk, ...], facts: tuple[SystemFact, ...], query: str) -> None:
        context_parts = [f"Source: {chunk.source}\n{chunk.content}" for chunk in chunks]
        if facts:
            context_parts.append("Current system state (diagnostic only):\n" + "\n\n".join(f"{fact.name}:\n{fact.value}" for fact in facts))
        context = "\n\n---\n\n".join(context_parts)
        try:
            answer = self.provider.answer(query, context, self.mode)
        except RuntimeError as error:
            answer = context + f"\n\n> Local model unavailable: {error}"
        source_names = ", ".join(str(chunk.source) for chunk in chunks)
        body = Group(Text.from_markup("Retrieved local guidance:\n\n"), Markdown(answer))
        console.print(Panel(body, title="🤖 Assistant — local RAG", border_style="bright_blue", box=box.ROUNDED))
        console.print(_safe_text(f"Sources: {source_names}"))

    def _show_model_fallback(self, query: str) -> None:
        context = (
            "No matching local guide was found. Answer the user's general question directly, "
            "but clearly say when you are uncertain. Do not claim to have inspected or changed the computer."
        )
        try:
            answer = self.provider.answer(query, context, self.mode)
        except RuntimeError as error:
            self._show_no_match(query)
            console.print(_safe_text(f"Local model unavailable: {error}"))
            return
        body = Group(Text.from_markup("Answer from the local Qwen model:\n\n"), Markdown(answer))
        console.print(Panel(body, title="🤖 Assistant — Qwen", border_style="bright_blue", box=box.ROUNDED))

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

    def _show_commands(self) -> None:
        table = Table(title="AIE Commands", box=box.SIMPLE_HEAVY, border_style="bright_blue")
        table.add_column("Command", style="bold cyan")
        table.add_column("What it does", style="dim")
        table.add_row("ocr <image>", "Extracts text from an image anywhere in the system")
        table.add_row("aie install <package>", "Installs one package with Nala; asks first")
        table.add_row("aie remove <package>", "Removes one package; asks first")
        table.add_row("aie purge <package>", "Removes a package and its settings; asks first")
        table.add_row("aie update", "Runs Nala update, then upgrade; asks once")
        table.add_row("aie \"question\"", "Answers a general Linux question using Qwen and local guides")
        table.add_row("aie ocr <image>", "Extracts text locally from an image with Tesseract OCR")
        table.add_row("aie learn <topic>: <lesson>", "Teaches the assistant a custom rule or verified fix")
        table.add_row("AIE_PROVIDER=offline aie \"question\"", "Uses only local guides, without Qwen")
        console.print(table)
        console.print(_safe_text("Every system-changing command needs explicit confirmation. Type quit to leave."))


def main():
    parser = argparse.ArgumentParser(description="SimpleMode OS Terminal Assistant")
    parser.add_argument("--knowledge", default="knowledge", help="Path to knowledge directory")
    parser.add_argument("--mode", default="beginner", choices=["elder", "beginner", "advanced"], help="User mode")
    parser.add_argument("--provider", default="ollama", choices=["offline", "ollama"], help="Answer provider; Ollama uses the compact local Qwen model, offline returns reviewed local knowledge")
    parser.add_argument("--ollama-model", default=DEFAULT_MODEL, help="Local Ollama model when --provider=ollama")
    parser.add_argument("--rag-knowledge", action="append", default=[], metavar="DIR", help="Additional local documentation directory for on-demand RAG (may be repeated)")
    parser.add_argument("--retrieval", choices=("lexical", "hybrid"), default=None, help="Retrieval engine; defaults to SIMPLEMODE_RETRIEVAL or lexical")
    parser.add_argument("--rag-policy", type=Path, help="Optional trained local RAG policy JSON; invalid policies fall back to lexical retrieval")
    parser.add_argument("--ask", metavar="QUESTION", help="Answer one question and exit (useful for scripts and testing)")
    parser.add_argument("--ocr-image", metavar="IMAGE", help="Extract text from one image with local Tesseract OCR")
    parser.add_argument("--ocr-lang", default="eng", metavar="LANG", help="Tesseract language code(s), e.g. eng or eng+deu")
    parser.add_argument("--ocr-psm", type=int, default=3, metavar="MODE", help="Tesseract page segmentation mode (0-13)")
    parser.add_argument("command", nargs="*", metavar="COMMAND", help="Use 'ocr IMAGE' or 'learn LESSON'")
    parser.add_argument("--debug", action="store_true", help="Show diagnostic logging")
    args = parser.parse_args()
    if args.debug:
        logging.basicConfig(level=logging.DEBUG)

    if args.command:
        if args.command[0].casefold() == "learn":
            lesson_text = " ".join(args.command[1:]).strip()
            if not lesson_text:
                console.print("Usage: aie learn <lesson text or topic: lesson>")
                return 1
            knowledge_dir = args.knowledge
            if not os.path.isabs(knowledge_dir):
                knowledge_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", knowledge_dir)
            assistant = SimpleModeAssistant(knowledge_dir, args.mode, provider=build_provider("offline"))
            saved = assistant.learn(lesson_text)
            console.print(Panel(
                f"Saved to local knowledge base:\n[bold cyan]{saved}[/]\n\n"
                f"🧠 This experience will now automatically guide future answers.",
                title="🤖 Assistant — Learned Experience",
                border_style="green",
                box=box.ROUNDED,
            ))
            return 0
        if args.ocr_image or args.ask or args.command[0].casefold() != "ocr" or len(args.command) != 2:
            parser.error("use 'ocr IMAGE' by itself, or use --ocr-image IMAGE")
        args.ocr_image = args.command[1]

    if args.ocr_image:
        try:
            text = extract_text(args.ocr_image, language=args.ocr_lang, psm=args.ocr_psm)
        except OcrError as error:
            console.print(_safe_text(f"OCR unavailable: {error}"))
            return 1
        console.print(_safe_text(text or "No text detected."))
        return 0

    knowledge_dir = args.knowledge
    if not os.path.isabs(knowledge_dir):
        knowledge_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", knowledge_dir)
    if not os.path.isdir(knowledge_dir):
        console.print(_safe_text(f"Error: Knowledge directory not found: {knowledge_dir}"))
        return 1

    try:
        rag_dirs = [*args.rag_knowledge]
        system_knowledge = Path("/etc/aie/knowledge")
        if system_knowledge.is_dir():
            rag_dirs.append(system_knowledge)
        assistant = SimpleModeAssistant(knowledge_dir, args.mode, provider=build_provider(args.provider, args.ollama_model), rag_knowledge_dirs=rag_dirs, rag_policy_path=args.rag_policy, retrieval_engine=args.retrieval)
    except (OSError, ValueError) as error:
        console.print(_safe_text(f"Error: Knowledge base is unavailable: {error}"))
        return 1

    if args.ask:
        try:
            assistant.process(args.ask)
        except KeyboardInterrupt:
            console.print(Panel("Cancelled.", border_style="yellow"))
            return 130
        except Exception as error:
            logger.exception("Assistant request failed")
            console.print(_safe_text(f"I couldn't process that request: {error}"))
            return 1
        return 0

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
