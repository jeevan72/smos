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
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
import time
from typing import Any, Callable, Iterable, Iterator, Sequence

from .intents import DEFAULT_CLASSIFIER, RequestKind, classify_request
from .knowledge_db import get_knowledge_db_path, search_knowledge_db
from .providers import AnswerProvider, DEFAULT_MODEL, ExtractiveProvider, build_provider
from .rag import LocalRag, RagChunk, RagRouter
from .session import Session, SessionManager
from .system_context import SystemContextCollector, SystemFact
from .safety import DESTRUCTIVE_COMMANDS, SafetyLevel, confirm, evaluate_argv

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
    "terminal": ("terminal", "command", "bash", "shell", "cli", "console"),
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

    # Allow update/upgrade with sudo, apt, and nala prefixes
    update_match = re.fullmatch(r"\s*(?:sudo\s+)?(?:apt|nala)\s+(update|upgrade)\s*", text, re.IGNORECASE)
    if update_match:
        action = update_match.group(1).lower()
        manager = "nala" if shutil.which("nala") else "apt"
        if action == "update":
            return PackagePlan("update", "package lists", (("sudo", manager, "update"),))
        return PackagePlan("upgrade", "installed packages", (("sudo", manager, "upgrade"),))

    match = re.fullmatch(r"\s*(?:sudo\s+)?(?:apt\s+|nala\s+)?(install|remove|uninstall|purge)\s+([A-Za-z0-9][A-Za-z0-9+._:-]*)\s*", text, re.IGNORECASE)
    if not match:
        return None
    requested_action, package = match.groups()
    action = {"install": "install", "remove": "remove", "uninstall": "remove", "purge": "purge"}[requested_action.casefold()]

    # Resolve common package aliases
    package_aliases = {
        "chrome": "google-chrome-stable",
    }
    resolved_package = package_aliases.get(package.casefold(), package)

    # Nala is preferred when it already exists. Installing Nala itself must
    # bootstrap through apt; trying to invoke an uninstalled package manager
    # would fail before the confirmation gate can do useful work.
    manager = "nala" if resolved_package != "nala" and shutil.which("nala") else "apt"
    return PackagePlan(action, resolved_package, (("sudo", manager, action, resolved_package),))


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


def _call_provider_answer(
    provider: Any,
    query: str,
    context: str,
    mode: str,
    history: Sequence[dict[str, Any]] | None = None,
) -> str:
    if history:
        try:
            return provider.answer(query, context, mode, history=history)
        except TypeError:
            pass
    return provider.answer(query, context, mode)


def _call_provider_stream(
    provider: Any,
    query: str,
    context: str,
    mode: str,
    history: Sequence[dict[str, Any]] | None = None,
) -> Iterator[str]:
    if history:
        try:
            return provider.stream_answer(query, context, mode, history=history)
        except TypeError:
            pass
    return provider.stream_answer(query, context, mode)


class SimpleModeAssistant:
    def __init__(
        self,
        knowledge_dir: str,
        mode: str = "beginner",
        confirm_fn: Callable[[str], str] | None = None,
        provider: AnswerProvider | None = None,
        rag_knowledge_dirs: Iterable[str | Path] = (),
        system_context: SystemContextCollector | None = None,
        action_confirm_fn: Callable[[str], str] | None = None,
        action_runner: Callable[[tuple[str, ...]], int] | None = None,
        enable_profiling: bool = False,
        stream: bool = True,
        knowledge_db_path: Path | str | None = None,
    ):
        self.knowledge_dir = knowledge_dir
        self.mode = mode
        self.enable_profiling = enable_profiling
        self.stream = stream
        self.history: list[dict[str, object]] = []
        self.confirm_fn = confirm_fn or (lambda prompt: Prompt.ask(prompt, choices=["y", "n"], default="y"))
        self._custom_confirm_fn = confirm_fn is not None
        self._provider = provider
        self.knowledge_roots = (knowledge_dir, *rag_knowledge_dirs)
        self._rag: LocalRag | None = None
        self.rag_router = RagRouter()
        self._system_context = system_context
        self._pagetree: PageTree | None = None
        self.action_confirm_fn = action_confirm_fn or confirm
        self.action_runner = action_runner or self._run_action
        env_db = os.getenv("AIE_KNOWLEDGE_DB")
        if knowledge_db_path is not None:
            self.knowledge_db_path: Path | None = Path(knowledge_db_path)
        elif env_db:
            self.knowledge_db_path = Path(env_db).expanduser().resolve()
        else:
            self.knowledge_db_path = None

    @property
    def pagetree(self) -> PageTree:
        if self._pagetree is None:
            self._pagetree = PageTree(self.knowledge_dir)
        return self._pagetree

    @pagetree.setter
    def pagetree(self, val: PageTree) -> None:
        self._pagetree = val

    @property
    def rag(self) -> LocalRag:
        if self._rag is None:
            self._rag = LocalRag(self.knowledge_roots)
        return self._rag

    @rag.setter
    def rag(self, val: LocalRag) -> None:
        self._rag = val

    @property
    def system_context(self) -> SystemContextCollector:
        if self._system_context is None:
            self._system_context = SystemContextCollector()
        return self._system_context

    @system_context.setter
    def system_context(self, val: SystemContextCollector) -> None:
        self._system_context = val

    @property
    def provider(self) -> AnswerProvider:
        if self._provider is None:
            self._provider = build_provider()
        return self._provider

    @provider.setter
    def provider(self, val: AnswerProvider) -> None:
        self._provider = val

    @property
    def model(self) -> str:
        return getattr(self.provider, "model", "unknown")

    def set_model(self, model_name: str) -> None:
        cleaned = model_name.strip()
        if not cleaned:
            raise ValueError("Model name cannot be empty.")
        if hasattr(self.provider, "model"):
            self.provider.model = cleaned
        else:
            raise AttributeError("Current provider does not support changing models.")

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
        if not self._custom_confirm_fn and not sys.stdin.isatty():
            return text, False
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


    def _show_profile(self, profile: dict[str, float]) -> None:
        table = Table(title="⚡ AIE Performance Breakdown", box=box.ROUNDED, border_style="cyan")
        table.add_column("Pipeline Stage", style="bold white")
        table.add_column("Latency", justify="right", style="green")
        for stage, duration in profile.items():
            if stage == "total_ms":
                continue
            table.add_row(stage.replace("_ms", "").replace("_", " ").title(), f"{duration:.2f} ms")
        total = profile.get("total_ms", 0.0)
        table.add_section()
        table.add_row("[bold]Total Execution Time[/]", f"[bold]{total:.2f} ms[/]")
        console.print(table)

    def process(self, user_input: str, extra_context: str = "", session: Session | None = None) -> bool:
        t0 = time.perf_counter()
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

        candidates = correction_candidates(original)
        query, corrected = self._confirm_corrections(original, candidates)
        t_typo = time.perf_counter()

        intent = detect_intent(query)
        t_intent = time.perf_counter()

        turn.update({
            "corrected": query,
            "corrections": [candidate.replacement for candidate in candidates],
            "intent": intent,
            "correction_accepted": corrected,
        })

        if intent == "greeting":
            msg = "Hello! What can I help you with?"
            console.print(Panel(msg, title="🤖 Assistant", border_style="bright_blue"))
            turn["status"] = "greeting"
            self.history.append(turn)
            if session is not None:
                session.add_user_message(original)
                session.add_assistant_message(msg)
                session.save()
            return True
        if intent == "thanks":
            msg = "You're welcome!"
            console.print(Panel(msg, title="🤖 Assistant", border_style="bright_blue"))
            turn["status"] = "thanks"
            self.history.append(turn)
            if session is not None:
                session.add_user_message(original)
                session.add_assistant_message(msg)
                session.save()
            return True

        plan = package_plan(query)
        if plan is not None:
            self._process_package_plan(plan, turn)
            t_plan = time.perf_counter()
            profile = {
                "typo_ms": round((t_typo - t0) * 1000, 2),
                "intent_ms": round((t_intent - t_typo) * 1000, 2),
                "plan_execution_ms": round((t_plan - t_intent) * 1000, 2),
                "total_ms": round((t_plan - t0) * 1000, 2),
            }
            turn["profile"] = profile
            if self.enable_profiling:
                self._show_profile(profile)
            self.history.append(turn)
            if session is not None:
                session.add_user_message(original)
                session.add_assistant_message(f"Executed package plan for {plan.package}: {plan.action}")
                session.save()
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
        t_route = time.perf_counter()

        rag_chunks = self.rag.search(query) if route in {"rag", "system"} else ()
        t_rag = time.perf_counter()

        facts = self.system_context.collect(query, intent) if route == "system" else ()
        t_context = time.perf_counter()

        turn.update({"route": route, "rag_sources": [str(chunk.source) for chunk in rag_chunks], "system_context": [fact.name for fact in facts]})

        history_seq = session.get_history() if session is not None else None
        answer_text = ""

        if self.mode == "code" and not isinstance(self.provider, ExtractiveProvider):
            answer_text = self._show_model_fallback(query, extra_context=extra_context, history=history_seq)
            turn.update({"status": "answer", "topic": "model", "confidence": "model"})
        elif rag_chunks:
            answer_text = self._show_rag_result(rag_chunks, facts, query, extra_context=extra_context, history=history_seq)
            turn.update({"status": "answer", "topic": rag_chunks[0].document, "confidence": "retrieved"})
        else:
            result = self.pagetree.lookup_detailed(query, intent)
            if result is None or result.confidence == "low" or (not isinstance(self.provider, ExtractiveProvider) and result.confidence != "high"):
                kb_results = (
                    search_knowledge_db(query, db_path=self.knowledge_db_path, limit=3)
                    if self.knowledge_db_path and self.knowledge_db_path.is_file()
                    else []
                )
                if kb_results:
                    kb_chunks = tuple(
                        RagChunk(
                            document=r["title"],
                            source=r["url"] or r["source"],
                            content=r["content"],
                            score=r["score"],
                        )
                        for r in kb_results
                    )
                    answer_text = self._show_rag_result(
                        kb_chunks,
                        facts,
                        query,
                        extra_context=extra_context,
                        history=history_seq,
                        title="🤖 Assistant — Knowledge Base",
                    )
                    turn.update({
                        "status": "answer",
                        "topic": kb_chunks[0].document,
                        "confidence": "knowledge_db",
                        "rag_sources": [str(c.source) for c in kb_chunks],
                    })
                elif result is not None and result.confidence == "low":
                    self._show_ambiguous(result)
                    turn.update({"status": "ambiguous", "topic": result.topic, "confidence": result.confidence})
                elif isinstance(self.provider, ExtractiveProvider):
                    if extra_context:
                        answer_text = self._fetch_answer(query, f"Piped terminal input:\n```\n{extra_context}\n```", "Piped input summary:", "🤖 Assistant — Piped Data", history=history_seq)
                        turn.update({"status": "answer", "topic": "piped_input", "confidence": "extractive"})
                    else:
                        self._show_no_match(query)
                        turn["status"] = "no_match"
                else:
                    answer_text = self._show_model_fallback(query, extra_context=extra_context, history=history_seq)
                    turn.update({"status": "answer", "topic": "model", "confidence": "model"})
            else:
                answer_text = self._show_result(result, query, extra_context=extra_context, history=history_seq)
                turn.update({"status": "answer", "topic": result.topic, "confidence": result.confidence, "score": result.score})

        if session is not None and answer_text:
            session.add_user_message(original)
            session.add_assistant_message(answer_text)
            session.save()

        t_end = time.perf_counter()
        profile = {
            "typo_ms": round((t_typo - t0) * 1000, 2),
            "intent_ms": round((t_intent - t_typo) * 1000, 2),
            "route_ms": round((t_route - t_intent) * 1000, 2),
            "rag_ms": round((t_rag - t_route) * 1000, 2),
            "system_context_ms": round((t_context - t_rag) * 1000, 2),
            "answer_ms": round((t_end - t_context) * 1000, 2),
            "total_ms": round((t_end - t0) * 1000, 2),
        }
        turn["profile"] = profile
        if self.enable_profiling:
            self._show_profile(profile)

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

    def _fetch_answer(
        self,
        query: str,
        context: str,
        header: str,
        title: str,
        history: Sequence[dict[str, Any]] | None = None,
    ) -> str:
        if not self.stream or not console.is_terminal or isinstance(self.provider, ExtractiveProvider):
            try:
                answer = _call_provider_answer(self.provider, query, context, self.mode, history=history)
            except RuntimeError as error:
                answer = context + f"\n\n> Local model unavailable: {error}"
            if self.mode == "code":
                from rich.syntax import Syntax
                clean = answer.strip()
                if clean.startswith("```") and clean.endswith("```"):
                    lines = clean.splitlines()
                    lang = lines[0].lstrip("`").strip() or "bash"
                    clean = "\n".join(lines[1:-1]).strip()
                else:
                    lang = "bash"
                syntax = Syntax(clean, lang, theme="monokai", line_numbers=False)
                console.print(Panel(syntax, title="💻 Code / Command", border_style="cyan", box=box.ROUNDED))
                return answer
            body = Group(Text.from_markup(header + "\n\n"), Markdown(answer))
            console.print(Panel(body, title=title, border_style="bright_blue", box=box.ROUNDED))
            return answer

        accumulated: list[str] = []
        try:
            with console.status("[bold cyan]Consulting AI model...[/bold cyan]", spinner="dots") as status:
                token_iter = _call_provider_stream(self.provider, query, context, self.mode, history=history)
                try:
                    first = next(token_iter)
                    accumulated.append(first)
                except StopIteration:
                    pass
                status.stop()

            if not accumulated:
                answer = _call_provider_answer(self.provider, query, context, self.mode, history=history)
                body = Group(Text.from_markup(header + "\n\n"), Markdown(answer))
                console.print(Panel(body, title=title, border_style="bright_blue", box=box.ROUNDED))
                return answer

            from rich.live import Live

            with Live(console=console, refresh_per_second=10, transient=False) as live:
                def render():
                    full_text = "".join(accumulated)
                    body = Group(Text.from_markup(header + "\n\n"), Markdown(full_text))
                    return Panel(body, title=title, border_style="bright_blue", box=box.ROUNDED)

                live.update(render())
                for token in token_iter:
                    accumulated.append(token)
                    live.update(render())

            return "".join(accumulated)
        except RuntimeError as error:
            answer = context + f"\n\n> AI model unavailable: {error}"
            body = Group(Text.from_markup(header + "\n\n"), Markdown(answer))
            console.print(Panel(body, title=title, border_style="bright_blue", box=box.ROUNDED))
            return answer

    def _show_result(
        self,
        result: SearchResult,
        query: str,
        extra_context: str = "",
        history: Sequence[dict[str, Any]] | None = None,
    ) -> str:
        intro = {
            "elder": "Here are the steps:",
            "beginner": "Here is the most relevant guide:",
            "advanced": f"Topic: {result.topic} (confidence: {result.confidence})",
            "code": "Here is the suggested command/code:",
        }.get(self.mode, "Here is the most relevant guide:")
        content = result.content
        if extra_context:
            content = f"{content}\n\nPiped terminal input:\n```\n{extra_context.strip()}\n```"
        ans = self._fetch_answer(query, content, intro, f"🤖 Assistant — {result.topic}", history=history)
        related = self.pagetree.related_topics(result.topic, query)
        if related:
            console.print(_safe_text(f"Related topics: {', '.join(related)}"))
        return ans

    def _show_rag_result(
        self,
        chunks: tuple[RagChunk, ...],
        facts: tuple[SystemFact, ...],
        query: str,
        extra_context: str = "",
        history: Sequence[dict[str, Any]] | None = None,
        title: str = "🤖 Assistant — local RAG",
    ) -> str:
        context_parts = [f"Source: {chunk.source}\n{chunk.content}" for chunk in chunks]
        if facts:
            context_parts.append("Current system state (diagnostic only):\n" + "\n\n".join(f"{fact.name}:\n{fact.value}" for fact in facts))
        if extra_context:
            context_parts.append(f"Piped terminal input:\n```\n{extra_context.strip()}\n```")
        context = "\n\n---\n\n".join(context_parts)
        ans = self._fetch_answer(query, context, "Retrieved local guidance:", title, history=history)
        source_names = ", ".join(dict.fromkeys(str(chunk.source) for chunk in chunks))
        console.print(_safe_text(f"Sources: {source_names}"))
        return ans

    def _show_model_fallback(
        self,
        query: str,
        extra_context: str = "",
        history: Sequence[dict[str, Any]] | None = None,
    ) -> str:
        if extra_context:
            context = (
                f"Piped terminal input:\n```\n{extra_context.strip()}\n```\n\n"
                "Analyze the terminal data above and answer the user's question directly."
            )
            return self._fetch_answer(query, context, "Piped terminal output analysis:", "🤖 Assistant — Log & Output Analysis", history=history)
        else:
            context = (
                "No matching local guide was found. Answer the user's general question directly, "
                "but clearly say when you are uncertain. Do not claim to have inspected or changed the computer."
            )
            title = "🤖 Assistant — Code" if self.mode == "code" else "🤖 Assistant"
            return self._fetch_answer(query, context, "Answer:", title, history=history)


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
        table.add_row("aie install <package>", "Installs one package with Nala; asks first")
        table.add_row("aie remove <package>", "Removes one package; asks first")
        table.add_row("aie purge <package>", "Removes a package and its settings; asks first")
        table.add_row("aie update", "Runs Nala update, then upgrade; asks once")
        table.add_row("aie \"question\"", "Answers a general Linux question using Qwen and local guides")
        table.add_row("AIE_PROVIDER=offline aie \"question\"", "Uses only local guides, without Qwen")
        console.print(table)
        console.print(_safe_text("Every system-changing command needs explicit confirmation. Type quit to leave."))


def install_shell_integration() -> int:
    """Install bash hotkey integration (Alt+I) into ~/.bashrc."""
    bashrc = Path.home() / ".bashrc"
    marker_start = "# >>> AIE SHELL INTEGRATION >>>"
    marker_end = "# <<< AIE SHELL INTEGRATION <<<"
    integration_code = (
        f"{marker_start}\n"
        "_aie_bash_shortcut() {\n"
        "    local query=\"$READLINE_LINE\"\n"
        "    if [[ -n \"$query\" ]]; then\n"
        "        echo \"\"\n"
        "        aie --ask \"$query\"\n"
        "        READLINE_LINE=\"\"\n"
        "        READLINE_POINT=0\n"
        "    else\n"
        "        echo \"\"\n"
        "        aie\n"
        "    fi\n"
        "}\n"
        "bind -x '\"\\ei\": _aie_bash_shortcut' 2>/dev/null || true # Alt+i\n"
        "bind -x '\"\\eI\": _aie_bash_shortcut' 2>/dev/null || true # Alt+Shift+i\n"
        f"{marker_end}\n"
    )
    content = bashrc.read_text("utf-8") if bashrc.exists() else ""
    if marker_start in content and marker_end in content:
        start_idx = content.find(marker_start)
        end_idx = content.find(marker_end) + len(marker_end)
        content = content[:start_idx].rstrip() + "\n\n" + integration_code + content[end_idx:].lstrip()
    else:
        content = content.rstrip() + "\n\n" + integration_code
    bashrc.write_text(content, "utf-8")
    console.print(Panel(
        f"✓ AIE shell integration installed to {bashrc}\n\n"
        "Shortcut registered: [bold cyan]Alt+I[/bold cyan] (explains/runs current command line)\n"
        "Reload your shell with: [dim]source ~/.bashrc[/dim]",
        title="🤖 Shell Integration",
        border_style="green",
    ))
    return 0


def uninstall_shell_integration() -> int:
    """Remove bash hotkey integration from ~/.bashrc."""
    bashrc = Path.home() / ".bashrc"
    marker_start = "# >>> AIE SHELL INTEGRATION >>>"
    marker_end = "# <<< AIE SHELL INTEGRATION <<<"
    if not bashrc.exists():
        console.print(_safe_text("No ~/.bashrc found."))
        return 0
    content = bashrc.read_text("utf-8")
    if marker_start in content and marker_end in content:
        start_idx = content.find(marker_start)
        end_idx = content.find(marker_end) + len(marker_end)
        new_content = (content[:start_idx].rstrip() + "\n" + content[end_idx:].lstrip()).strip() + "\n"
        bashrc.write_text(new_content, "utf-8")
        console.print(Panel(
            f"✓ AIE shell integration removed from {bashrc}\n\n"
            "Reload your shell with: [dim]source ~/.bashrc[/dim]",
            title="🤖 Shell Integration",
            border_style="green",
        ))
    else:
        console.print(_safe_text("No AIE shell integration found in ~/.bashrc."))
    return 0


def setup_readline_history(history_filename: str = "history") -> Path | None:
    """Enable GNU readline line editing, persistent history, and arrow key navigation."""
    try:
        import atexit
        import readline
    except ImportError:
        return None

    try:
        # Standard and application cursor key mappings for history navigation
        readline.parse_and_bind(r'"\e[A": previous-history')
        readline.parse_and_bind(r'"\e[B": next-history')
        readline.parse_and_bind(r'"\eOA": previous-history')
        readline.parse_and_bind(r'"\eOB": next-history')
        readline.parse_and_bind(r'"\ei": "topics\n"')
        readline.parse_and_bind(r'"\eI": "topics\n"')
    except Exception:
        pass

    try:
        history_dir = Path.home() / ".config" / "aie"
        history_dir.mkdir(parents=True, exist_ok=True)
        history_file = history_dir / history_filename
        if history_file.is_file():
            try:
                readline.read_history_file(str(history_file))
            except Exception:
                pass
        readline.set_history_length(1000)

        def save_history() -> None:
            try:
                readline.write_history_file(str(history_file))
            except Exception:
                pass

        atexit.register(save_history)
        return history_file
    except Exception:
        return None


def is_shell_command(text: str) -> bool:
    """Return True if text is a shell command rather than an AI inquiry."""
    text = text.strip()
    if not text:
        return False
    # Explicit AI queries or commands
    if text.startswith(("?", "aie ", "ask ", "explain ", ":")):
        return False
    if text.endswith("?"):
        return False
    lower = text.lower()
    question_starters = (
        "how to", "how do i", "how can i", "what is", "what are",
        "why is", "why does", "why did", "where is", "when should",
        "can you", "tell me", "show me", "explain"
    )
    if any(lower.startswith(q) for q in question_starters):
        return False

    # Package plans are handled by the assistant's package planner
    if package_plan(text) is not None:
        return False

    # Control commands
    if lower in {"topics", "commands", "help"}:
        return False

    try:
        tokens = shlex.split(text)
    except ValueError:
        tokens = text.split()

    if not tokens:
        return False

    first = tokens[0]
    # Check if first token is a valid system executable
    if shutil.which(first):
        return True
    # Check if pipeline or redirect starts with valid executable
    if any(c in text for c in ("|", ">", "<", "&&", ";")):
        sub_first = text.split()[0]
        if shutil.which(sub_first):
            return True

    return False


def handle_shell_command(cmd_str: str) -> int:
    """Execute a validated shell command directly in the user terminal."""
    try:
        tokens = shlex.split(cmd_str)
    except ValueError:
        tokens = cmd_str.split()

    if tokens:
        first = tokens[0]
        if first in DESTRUCTIVE_COMMANDS or any(t.startswith("mkfs") for t in tokens):
            console.print(Panel(
                f"[bold yellow]⚠️ Safety Warning:[/bold yellow] This command can remove data or modify filesystems.\n"
                f"Command: [bold cyan]{cmd_str}[/bold cyan]",
                border_style="yellow",
            ))
            ans = Prompt.ask("Do you really want to run this? [y/N]", default="n")
            if ans.casefold() not in {"y", "yes"}:
                console.print("[yellow]Cancelled.[/yellow]")
                return 130

    try:
        res = subprocess.run(cmd_str, shell=True)
        return res.returncode
    except Exception as err:
        console.print(f"[red]Error: {err}[/red]")
        return 1


def handle_cd(arg: str) -> None:
    """Built-in directory change for interactive sessions."""
    target = arg.strip()
    if not target or target == "~":
        dest = Path.home()
    elif target == "-":
        dest = Path(os.environ.get("OLDPWD", str(Path.home())))
    else:
        dest = Path(target).expanduser()
    try:
        old = os.getcwd()
        os.chdir(dest)
        os.environ["OLDPWD"] = old
        os.environ["PWD"] = os.getcwd()
    except Exception as err:
        console.print(f"[red]cd: {err}[/red]")


def run_repl(assistant: SimpleModeAssistant, session: Session) -> int:
    """Run an interactive multi-turn REPL with session context and readline navigation."""
    hist_file = setup_readline_history("history")

    console.print(Panel(
        f"[bold cyan]AIE Interactive REPL[/bold cyan] (Session: [bold green]{session.session_id}[/bold green])\n"
        "[dim]Type your question or request. Commands:\n"
        "  :help        - Show available commands\n"
        "  :clear       - Clear conversation history in this session\n"
        "  :history     - Show previous messages in this session\n"
        "  :mode <m>    - Change persona (elder, beginner, advanced, code)\n"
        "  :session     - Display active session ID and message count\n"
        "  :exit, :q    - Exit REPL (or press Ctrl+D / Ctrl+C)[/dim]",
        title="🤖 AIE Assistant",
        border_style="bright_blue",
        box=box.ROUNDED,
    ))

    while True:
        try:
            cwd_display = str(Path.cwd()).replace(str(Path.home()), "~")
            prompt_str = f"aie ({assistant.mode}):{cwd_display}> "
            user_input = input(prompt_str).strip()
        except (EOFError, KeyboardInterrupt):
            console.print("\n[yellow]Session ended. Goodbye![/yellow]")
            break

        if not user_input:
            continue

        if hist_file:
            try:
                import readline
                readline.write_history_file(str(hist_file))
            except Exception:
                pass

        cmd = user_input.casefold()
        if cmd in {":exit", ":quit", ":q", "exit", "quit"}:
            console.print("[yellow]Goodbye![/yellow]")
            break
        if cmd == "clear":
            os.system("clear")
            continue
        if cmd == "pwd" or cmd.startswith("pwd "):
            console.print(os.getcwd())
            continue
        if cmd == "cd" or cmd.startswith("cd "):
            parts = user_input.split(maxsplit=1)
            handle_cd(parts[1] if len(parts) > 1 else "~")
            continue
        if is_shell_command(user_input):
            handle_shell_command(user_input)
            continue
        if cmd == ":help":
            console.print(Panel(
                ":help              - Show this help message\n"
                ":clear             - Clear conversation history in this session\n"
                ":history           - Show previous messages in this session\n"
                ":model [name]      - View or dynamically switch active AI model\n"
                ":models            - List available local Ollama models\n"
                ":kb, :stats        - Display offline knowledge base statistics\n"
                ":mode <m>          - Switch mode to elder, beginner, advanced, or code\n"
                ":session           - Display active session ID and message count\n"
                ":exit, :q          - Exit REPL",
                title="REPL Help",
                border_style="cyan",
            ))
            continue
        if cmd == ":clear":
            session.clear()
            console.print("[green]Session history cleared.[/green]")
            continue
        if cmd == ":history":
            history = session.get_history(max_messages=10)
            if not history:
                console.print("[dim]No messages in current session yet.[/dim]")
            else:
                for msg in history:
                    role_style = "bold cyan" if msg["role"] == "user" else "bold green"
                    console.print(f"[{role_style}]{msg['role'].capitalize()}:[/{role_style}] {msg['content']}")
            continue
        if cmd == ":session":
            console.print(f"Session ID: [bold cyan]{session.session_id}[/bold cyan] ({len(session.messages)} messages stored)")
            continue
        if cmd in {":models", "/models", "models"}:
            from aie.providers import list_ollama_models
            models = list_ollama_models()
            if not models:
                console.print("[yellow]No local Ollama models found or Ollama is unreachable.[/yellow]")
            else:
                table = Table(title="🤖 Available Local Models", box=box.ROUNDED, border_style="bright_blue")
                table.add_column("Model Name", style="bold cyan")
                table.add_column("Parameters", justify="center", style="magenta")
                table.add_column("Size", justify="right")
                table.add_column("Status", justify="center")
                for m in models:
                    is_active = m["name"] == assistant.model
                    status = "[bold green]Active[/bold green]" if is_active else "[dim]Available[/dim]"
                    table.add_row(m["name"], m.get("parameter_size") or "-", m.get("size") or "-", status)
                console.print(table)
            continue
        if cmd.startswith(":model"):
            parts = user_input.split(maxsplit=1)
            if len(parts) == 1:
                provider_name = getattr(assistant.provider, "__class__", type(assistant.provider)).__name__
                console.print(f"Current model: [bold cyan]{assistant.model}[/bold cyan] (Provider: [green]{provider_name}[/green])")
            else:
                new_model = parts[1].strip()
                try:
                    assistant.set_model(new_model)
                    console.print(f"[bold green]Switched model to:[/bold green] [bold cyan]{new_model}[/bold cyan]")
                except Exception as err:
                    console.print(f"[red]Failed to switch model:[/red] {err}")
            continue
        if cmd in {":kb", ":knowledge", ":stats"}:
            from aie.knowledge_db import get_knowledge_db_stats
            stats = get_knowledge_db_stats(assistant.knowledge_db_path)
            if not stats.get("exists"):
                console.print("[yellow]Knowledge database has not been initialized.[/yellow]")
            else:
                console.print(Panel(
                    f"• Total Data Points: [bold cyan]{stats['count']:,}[/bold cyan]\n"
                    f"• Database Size: [magenta]{stats['size_mb']} MB[/magenta]\n"
                    f"• Location: [dim]{stats['path']}[/dim]",
                    title="📚 Knowledge Base Statistics",
                    border_style="bright_blue",
                ))
            continue
        if cmd.startswith(":mode"):
            parts = user_input.split(maxsplit=1)
            if len(parts) == 1:
                console.print(f"Current mode: [bold cyan]{assistant.mode}[/bold cyan]")
            else:
                new_mode = parts[1].strip().casefold()
                if new_mode in {"elder", "beginner", "advanced", "code"}:
                    assistant.mode = new_mode
                    console.print(f"Switched mode to: [bold cyan]{new_mode}[/bold cyan]")
                else:
                    console.print("[red]Invalid mode. Choose from: elder, beginner, advanced, code[/red]")
            continue

        try:
            assistant.process(user_input, session=session)
        except KeyboardInterrupt:
            console.print("\n[yellow]Operation cancelled.[/yellow]")
        except Exception as error:
            logger.exception("REPL error")
            console.print(f"[red]Error:[/red] {error}")

    return 0


def main():
    from aie import __version__
    from aie.profile import has_valid_profile, run_wizard

    parser = argparse.ArgumentParser(
        description="AIE — Offline-first local AI terminal assistant for Linux",
        epilog="Examples:\n  aie install cmake\n  aie \"how to connect to wifi\"\n  cat error.log | aie \"why did this fail?\"\n  aie -c \"sort files by size\"\n  aie setup",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("-v", "--version", action="version", version=f"aie {__version__}")
    parser.add_argument("--setup", "--init", action="store_true", help="Launch interactive configuration wizard")
    parser.add_argument("--install-integration", action="store_true", help="Install Bash shell hotkey integration (Alt+I)")
    parser.add_argument("--uninstall-integration", action="store_true", help="Remove Bash shell hotkey integration")
    parser.add_argument("-c", "--code", action="store_true", help="Generate shell command or code directly without conversational text")
    parser.add_argument("--chat", metavar="SESSION_ID", help="Maintain or resume a multi-turn conversation session")
    parser.add_argument("--repl", action="store_true", help="Start an interactive multi-turn REPL session")
    parser.add_argument("--list-chats", action="store_true", help="List all saved conversation sessions")
    parser.add_argument("--delete-chat", metavar="SESSION_ID", help="Delete a conversation session")
    parser.add_argument("--knowledge", default="knowledge", help="Path to knowledge directory")
    parser.add_argument("--mode", default="beginner", choices=["elder", "beginner", "advanced", "code"], help="User mode")
    parser.add_argument("--provider", default="ollama", choices=["offline", "ollama", "openai", "openai_compatible", "groq", "deepseek"], help="Answer provider")
    parser.add_argument("-m", "--model", "--ollama-model", dest="model", default=None, help="Model name for provider (e.g. qwen3.5:0.8b, llama3.2:3b, mistral:7b)")
    parser.add_argument("--list-models", "--models", action="store_true", help="List installed local Ollama models and exit")
    parser.add_argument("--set-model", metavar="MODEL_NAME", help="Save the default model name permanently to ~/.config/aie/config.json")
    parser.add_argument("--api-key", help="API key for cloud/OpenAI-compatible provider")
    parser.add_argument("--api-base-url", help="Base URL for OpenAI-compatible provider")
    parser.add_argument("--rag-knowledge", action="append", default=[], metavar="DIR", help="Additional local documentation directory")
    parser.add_argument("--add-data", "--import-data", metavar="JSONL_FILE", help="Import external JSONL data points into knowledge database")
    parser.add_argument("--knowledge-stats", action="store_true", help="Display knowledge base data point statistics")
    parser.add_argument("--knowledge-db", metavar="DB_FILE", default=None, help="Path to SQLite knowledge database file")
    parser.add_argument("--no-knowledge-db", action="store_true", help="Disable SQLite knowledge database retrieval")
    parser.add_argument("--ask", metavar="QUESTION", help="Answer one question and exit")
    parser.add_argument("--no-stream", action="store_true", help="Disable live token streaming")
    parser.add_argument("--profile", action="store_true", help="Display execution latency breakdown across processing stages")
    parser.add_argument("--debug", action="store_true", help="Show diagnostic logging")
    parser.add_argument("query", nargs="*", help="Optional question or command to run directly")
    args = parser.parse_args()
    if args.debug:
        logging.basicConfig(level=logging.DEBUG)

    if args.install_integration:
        return install_shell_integration()
    if args.uninstall_integration:
        return uninstall_shell_integration()

    if args.list_chats:
        session_mgr = SessionManager()
        sessions = session_mgr.list_sessions()
        if not sessions:
            console.print(Panel("No saved conversation sessions found.", title="💬 Sessions", border_style="yellow"))
            return 0
        table = Table(title="💬 Saved Conversation Sessions", box=box.ROUNDED, border_style="bright_blue")
        table.add_column("Session ID", style="bold cyan")
        table.add_column("Messages", justify="right", style="magenta")
        table.add_column("Last Active", style="dim")
        table.add_column("First Query Preview", style="italic")
        for s in sessions:
            dt = time.strftime("%Y-%m-%d %H:%M", time.localtime(s["updated_at"]))
            table.add_row(s["session_id"], str(s["message_count"]), dt, s["preview"])
        console.print(table)
        return 0

    if args.delete_chat:
        session_mgr = SessionManager()
        try:
            if session_mgr.delete_session(args.delete_chat):
                console.print(Panel(f"Session '{args.delete_chat}' deleted.", border_style="green"))
                return 0
            else:
                console.print(Panel(f"Session '{args.delete_chat}' not found.", border_style="yellow"))
                return 1
        except ValueError as err:
            console.print(Panel(str(err), border_style="red"))
            return 1

    if args.set_model:
        from aie.config import set_configured_model
        try:
            set_configured_model(args.set_model)
            console.print(Panel(
                f"Default model successfully set to: [bold cyan]{args.set_model}[/bold cyan]\n"
                f"[dim]Saved to ~/.config/aie/config.json[/dim]",
                title="⚙️ Configuration Updated",
                border_style="green",
            ))
            return 0
        except ValueError as err:
            console.print(Panel(str(err), border_style="red"))
            return 1

    if args.list_models:
        from aie.config import get_configured_model
        from aie.providers import list_ollama_models
        configured = get_configured_model() or DEFAULT_MODEL
        models = list_ollama_models()
        if not models:
            console.print(Panel(
                "No local Ollama models found or Ollama daemon is unreachable.\n\n"
                "• Start Ollama: [green]systemctl start ollama[/green] or [green]ollama serve[/green]\n"
                "• Pull a model: [green]ollama pull qwen3.5:0.8b[/green] or [green]ollama pull llama3.2:3b[/green]",
                title="🤖 Models",
                border_style="yellow",
            ))
            return 0
        table = Table(title="🤖 Installed Local Models (Ollama)", box=box.ROUNDED, border_style="bright_blue")
        table.add_column("Model Name", style="bold cyan")
        table.add_column("Parameters", justify="center", style="magenta")
        table.add_column("Quantization", justify="center", style="dim")
        table.add_column("Disk Size", justify="right")
        table.add_column("Status", justify="center")
        for m in models:
            name = m["name"]
            is_active = (name == configured) or (name.split(":")[0] == configured.split(":")[0] and ":" not in configured)
            status = "[bold green]Active (Default)[/bold green]" if is_active else "[dim]Available[/dim]"
            table.add_row(
                name,
                m.get("parameter_size") or "-",
                m.get("quantization_level") or "-",
                m.get("size") or "-",
                status,
            )
        console.print(table)
        console.print("[dim]Switch model for one command: [green]aie -m <name> <query>[/green][/dim]")
        console.print("[dim]Set default model: [green]aie --set-model <name>[/green][/dim]\n")
        return 0

    if args.add_data:
        from aie.knowledge_db import import_jsonl_data, get_knowledge_db_stats
        try:
            with console.status(f"[bold cyan]Importing data points from {args.add_data}...[/bold cyan]", spinner="dots"):
                count = import_jsonl_data(args.add_data)
            stats = get_knowledge_db_stats()
            console.print(Panel(
                f"[bold green]Successfully imported {count:,} data points![/bold green]\n\n"
                f"• Total Data Points: [bold cyan]{stats['count']:,}[/bold cyan]\n"
                f"• Database Size: [magenta]{stats['size_mb']} MB[/magenta]\n"
                f"• Location: [dim]{stats['path']}[/dim]",
                title="📚 Knowledge Base Updated",
                border_style="green",
            ))
            return 0
        except Exception as err:
            console.print(Panel(f"Failed to import data: {err}", border_style="red"))
            return 1

    if args.knowledge_stats:
        from aie.knowledge_db import get_knowledge_db_stats
        stats = get_knowledge_db_stats()
        if not stats.get("exists"):
            console.print(Panel("Knowledge database has not been initialized yet.", title="📚 Knowledge Base", border_style="yellow"))
        else:
            console.print(Panel(
                f"• Total Data Points: [bold cyan]{stats['count']:,}[/bold cyan]\n"
                f"• Database Size: [magenta]{stats['size_mb']} MB[/magenta]\n"
                f"• Location: [dim]{stats['path']}[/dim]",
                title="📚 Knowledge Base Statistics",
                border_style="bright_blue",
            ))
        return 0

    query_text = args.ask or (" ".join(args.query).strip() if args.query else None)

    # Ingest piped stdin when not running in an interactive terminal
    stdin_data = ""
    if not sys.stdin.isatty():
        try:
            stdin_data = sys.stdin.read(32768)
        except Exception:
            stdin_data = ""
        if stdin_data and not query_text:
            query_text = "Analyze this terminal output and explain any errors or relevant details."

    # First-run or explicit wizard invocation
    if args.setup or query_text in {"setup", "init"}:
        run_wizard()
        return 0

    effective_mode = "code" if args.code else args.mode

    # Fast-path for package requests: requires no knowledge base or model loading
    if query_text and package_plan(query_text) is not None:
        try:
            assistant = SimpleModeAssistant(
                knowledge_dir="",
                mode=effective_mode,
                enable_profiling=args.profile,
                stream=not args.no_stream,
            )
            assistant.process(query_text)
            return 0
        except KeyboardInterrupt:
            console.print(Panel("Cancelled.", border_style="yellow"))
            return 130
        except Exception as error:
            logger.exception("Assistant package request failed")
            console.print(_safe_text(f"I couldn't process that package request: {error}"))
            return 1

    knowledge_dir = args.knowledge
    pkg_knowledge = os.path.join(os.path.dirname(os.path.abspath(__file__)), "knowledge")
    if not os.path.isabs(knowledge_dir):
        parent_knowledge = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", knowledge_dir)
        if os.path.isdir(knowledge_dir):
            knowledge_dir = os.path.abspath(knowledge_dir)
        elif os.path.isdir(pkg_knowledge):
            knowledge_dir = pkg_knowledge
        elif os.path.isdir(parent_knowledge):
            knowledge_dir = parent_knowledge
    if not os.path.isdir(knowledge_dir):
        console.print(_safe_text(f"Error: Knowledge directory not found: {knowledge_dir}"))
        return 1

    try:
        rag_dirs = [*args.rag_knowledge]
        system_knowledge = Path("/etc/aie/knowledge")
        if system_knowledge.is_dir():
            rag_dirs.append(system_knowledge)
        from aie.config import get_configured_model
        effective_model = args.model or get_configured_model() or DEFAULT_MODEL
        provider = build_provider(
            name=args.provider,
            model=effective_model,
            base_url=args.api_base_url,
            api_key=args.api_key,
        )
        effective_db = None
        if not args.no_knowledge_db:
            if args.knowledge_db:
                effective_db = Path(args.knowledge_db).expanduser().resolve()
            else:
                db_cand = get_knowledge_db_path()
                if db_cand.is_file():
                    effective_db = db_cand

        assistant = SimpleModeAssistant(
            knowledge_dir,
            effective_mode,
            provider=provider,
            rag_knowledge_dirs=rag_dirs,
            enable_profiling=args.profile,
            stream=not args.no_stream,
            knowledge_db_path=effective_db,
        )
    except (OSError, ValueError) as error:
        console.print(_safe_text(f"Error: Knowledge base is unavailable: {error}"))
        return 1

    active_session: Session | None = None
    if args.chat or args.repl:
        session_mgr = SessionManager()
        session_id = args.chat or f"repl_{int(time.time())}"
        try:
            active_session = session_mgr.get_or_create(session_id)
        except ValueError as err:
            console.print(Panel(str(err), border_style="red"))
            return 1

    if args.repl:
        return run_repl(assistant, session=active_session)

    if query_text:
        try:
            assistant.process(query_text, extra_context=stdin_data, session=active_session)
        except KeyboardInterrupt:
            console.print(Panel("Cancelled.", border_style="yellow"))
            return 130
        except Exception as error:
            logger.exception("Assistant request failed")
            console.print(_safe_text(f"I couldn't process that request: {error}"))
            return 1
        return 0

    if not has_valid_profile() and sys.stdin.isatty():
        console.print(Panel(
            "Welcome to AIE! No user profile was detected.\n"
            "Would you like to run the quick configuration wizard to select your mode?",
            title="🤖 First-Run Setup",
            border_style="bright_blue",
        ))
        try:
            choice = Prompt.ask("Run setup wizard? [Y/n]", default="y")
            if choice.casefold() in {"y", "yes"}:
                run_wizard()
        except (KeyboardInterrupt, EOFError):
            pass

    class TerminalPrompt(Prompt):
        prompt_suffix = " "

    hist_file = setup_readline_history("history")
    console.rule("[bold bright_blue]SimpleMode OS — Terminal Assistant[/]")
    console.print(_safe_text(f"Mode: {effective_mode} | Type topics for help | quit to exit"))
    assistant.greet()
    while True:
        try:
            cwd_display = str(Path.cwd()).replace(str(Path.home()), "~")
            user_input = TerminalPrompt.ask(f"\n[bold green]aie[/bold green]:[bold blue]{cwd_display}[/bold blue]$")
            if not user_input.strip():
                continue
            cleaned_input = user_input.strip()
            if hist_file:
                try:
                    import readline
                    readline.write_history_file(str(hist_file))
                except Exception:
                    pass

            # 1. Exit / Quit
            if cleaned_input.lower() in {"quit", "exit", ":q", ":exit", "bye"}:
                console.print(Panel("Goodbye! 👋", border_style="bright_blue"))
                break

            # 2. Builtin shell commands
            if cleaned_input.lower() == "clear":
                os.system("clear")
                continue
            if cleaned_input == "pwd" or cleaned_input.startswith("pwd "):
                console.print(os.getcwd())
                continue
            if cleaned_input == "cd" or cleaned_input.startswith("cd "):
                parts = cleaned_input.split(maxsplit=1)
                handle_cd(parts[1] if len(parts) > 1 else "~")
                continue

            # 3. Strip 'aie ' prefix if user typed 'aie ...' inside aie
            if cleaned_input.startswith("aie "):
                cleaned_input = cleaned_input[4:].strip()

            if cleaned_input in {":models", "/models", "models"}:
                from aie.providers import list_ollama_models
                models = list_ollama_models()
                if not models:
                    console.print("[yellow]No local Ollama models found or Ollama is unreachable.[/yellow]")
                else:
                    table = Table(title="🤖 Available Local Models", box=box.ROUNDED, border_style="bright_blue")
                    table.add_column("Model Name", style="bold cyan")
                    table.add_column("Parameters", justify="center", style="magenta")
                    table.add_column("Size", justify="right")
                    table.add_column("Status", justify="center")
                    for m in models:
                        is_active = m["name"] == assistant.model
                        status = "[bold green]Active[/bold green]" if is_active else "[dim]Available[/dim]"
                        table.add_row(m["name"], m.get("parameter_size") or "-", m.get("size") or "-", status)
                    console.print(table)
                continue
            if cleaned_input.startswith(":model"):
                parts = cleaned_input.split(maxsplit=1)
                if len(parts) == 1:
                    console.print(f"Current model: [bold cyan]{assistant.model}[/bold cyan]")
                else:
                    new_model = parts[1].strip()
                    try:
                        assistant.set_model(new_model)
                        console.print(f"[bold green]Switched model to:[/bold green] [bold cyan]{new_model}[/bold cyan]")
                    except Exception as err:
                        console.print(f"[red]Failed to switch model:[/red] {err}")
                continue

            # 4. Check if this is a standard shell command execution
            if is_shell_command(cleaned_input):
                handle_shell_command(cleaned_input)
                continue

            # 5. Otherwise process with AI Assistant
            try:
                ai_query = cleaned_input
                if ai_query.startswith("?"):
                    ai_query = ai_query[1:].strip()
                elif ai_query.startswith(("ask ", "explain ")):
                    ai_query = ai_query.split(maxsplit=1)[1].strip()

                if not assistant.process(ai_query, session=active_session):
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

