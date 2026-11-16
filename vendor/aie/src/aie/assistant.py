#!/usr/bin/env python3
"""SimpleMode OS local terminal assistant.

The assistant uses a local Markdown knowledge base and never requires network access.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
import time
from typing import TYPE_CHECKING, Any, Callable, Iterable, Iterator, Sequence

if TYPE_CHECKING:
    from rich import box
    from rich.console import Console
    from rich.panel import Panel
    from rich.prompt import Prompt
    from rich.table import Table
    from rich.text import Text
    from rapidfuzz import fuzz, process as rf_process
    from .providers import AnswerProvider, DEFAULT_MODEL, ExtractiveProvider, build_provider
    from .rag import LocalRag, RagChunk, RagRouter
    from .session import Session, SessionManager
    from .system_context import SystemContextCollector, SystemFact

console: Console

from .intents import DEFAULT_CLASSIFIER, RequestKind, _is_question, classify_request
from .safety import DESTRUCTIVE_COMMANDS, SafetyLevel, confirm, evaluate_argv
from .apps_data import (
    COMMON_APPS, UNSUPPORTED_APPS, UNSUPPORTED_APP_ALIASES,
    _normalise_app_name, _resolve_package_name, _lookup_unsupported_app,
    _extract_package_target, _format_unsupported_app_message,
    _format_package_not_found_message, _format_conversational_package_message,
)

_RUNTIME_EXPORTS = {
    "box": ("rich", "box"), "Console": ("rich.console", "Console"),
    "Prompt": ("rich.prompt", "Prompt"), "Table": ("rich.table", "Table"),
    "Text": ("rich.text", "Text"), "Panel": ("rich.panel", "Panel"),
    "AnswerProvider": ("aie.providers", "AnswerProvider"),
    "DEFAULT_MODEL": ("aie.providers", "DEFAULT_MODEL"),
    "ExtractiveProvider": ("aie.providers", "ExtractiveProvider"),
    "build_provider": ("aie.providers", "build_provider"),
    "LocalRag": ("aie.rag", "LocalRag"), "RagChunk": ("aie.rag", "RagChunk"),
    "RagRouter": ("aie.rag", "RagRouter"),
    "Session": ("aie.session", "Session"), "SessionManager": ("aie.session", "SessionManager"),
    "SystemContextCollector": ("aie.system_context", "SystemContextCollector"),
    "SystemFact": ("aie.system_context", "SystemFact"),
    "SHELL_BUILTINS": ("aie.shell", "SHELL_BUILTINS"),
    "logging": ("logging", None),
}


def __getattr__(name: str) -> Any:
    """Keep historical imports available without loading runtime UI on CLI help."""
    from importlib import import_module

    if name == "box":
        value = import_module("rich.box")
    elif name == "console":
        value = import_module("rich.console").Console()
    elif name == "logger":
        value = import_module("logging").getLogger(__name__)
    elif name in _RUNTIME_EXPORTS:
        module, attribute = _RUNTIME_EXPORTS[name]
        value = getattr(import_module(module), attribute) if attribute else import_module(module)
    elif name in {"fuzz", "rf_process"}:
        try:
            value = getattr(import_module("rapidfuzz"), "process" if name == "rf_process" else name)
        except ImportError:
            value = None
    else:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    globals()[name] = value
    return value


def _load_runtime(*names: str) -> None:
    # Do not overwrite dependencies replaced by callers (notably console).
    for name in names or ("box", "Console", "Prompt", "Table", "Text", "Panel"):
        if name not in globals():
            __getattr__(name)
    if "console" not in globals():
        __getattr__("console")


def get_knowledge_db_path() -> Path:
    from .knowledge_db import get_knowledge_db_path as resolve
    return resolve()


def search_knowledge_db(query: str, db_path: Path | None = None, limit: int = 4):
    from .knowledge_db import search_knowledge_db as search
    return search(query, db_path=db_path, limit=limit)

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


def _apt_search_package(query: str) -> str | None:
    """Search apt-cache for a package matching *query*.

    Returns the first matching package name, or *None*.  Swallows all errors
    so this is safe to call even when apt-cache is unavailable.
    """
    if not shutil.which("apt-cache"):
        return None
    try:
        # Exact match first
        res = subprocess.run(
            ["apt-cache", "search", f"^{query}$"],
            capture_output=True, text=True, timeout=10,
        )
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip().splitlines()[0].partition(" - ")[0].strip()
        # Broad match
        res = subprocess.run(
            ["apt-cache", "search", query],
            capture_output=True, text=True, timeout=10,
        )
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip().splitlines()[0].partition(" - ")[0].strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def _build_package_plan(action: str, package: str) -> PackagePlan:
    """Construct a PackagePlan for a resolved *package* and *action*."""
    manager = "nala" if package != "nala" and shutil.which("nala") else "apt"
    return PackagePlan(action, package, (("sudo", manager, action, package),))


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

    # ---- Single-word package name (e.g. "install cmake") ----
    match = re.fullmatch(r"\s*(?:sudo\s+)?(?:apt\s+|nala\s+)?(install|remove|uninstall|purge)\s+([A-Za-z0-9][A-Za-z0-9+._:-]*)\s*", text, re.IGNORECASE)
    if match:
        requested_action, package = match.groups()
        if _lookup_unsupported_app(package):
            return None
        action = {"install": "install", "remove": "remove", "uninstall": "remove", "purge": "purge"}[requested_action.casefold()]
        resolved_package = _resolve_package_name(package) or package
        return _build_package_plan(action, resolved_package)

    # ---- Multi-word package name (e.g. "install libre office") ----
    multi_match = re.fullmatch(
        r"\s*(?:sudo\s+)?(?:apt\s+|nala\s+)?(install|remove|uninstall|purge)\s+(.+?)\s*",
        text, re.IGNORECASE,
    )
    if multi_match:
        requested_action, raw_name = multi_match.groups()
        if _lookup_unsupported_app(raw_name):
            return None
        # Only accept multi-word names we can positively resolve — don't guess.
        resolved = _resolve_package_name(raw_name)
        if resolved:
            action = {"install": "install", "remove": "remove", "uninstall": "remove", "purge": "purge"}[requested_action.casefold()]
            return _build_package_plan(action, resolved)

    return None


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
    if "rf_process" not in globals():
        __getattr__("rf_process")
        __getattr__("fuzz")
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
    if re.fullmatch(r"(?:hi|hello|hey|hiya|howdy|greetings|good morning|good afternoon|good evening)(?:\s+(?:there|aie|assistant))?", normalized):
        return "greeting"
    if re.fullmatch(r"(?:thanks|thank you|thx|ty|cheers)(?:\s+(?:aie|assistant|a lot|very much))?", normalized):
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


def _is_creation_or_code_request(query: str) -> bool:
    """Return True if *query* asks to write, build, generate, or code programs/scripts/web pages."""
    lowered = query.casefold().strip()
    if re.search(
        r"\b(make|build|create|write|generate|design|develop|code)\s+(a|an|the|me|us|some|my)\b",
        lowered,
    ):
        return True
    tech_keywords = {
        "html", "css", "javascript", "js", "python", "script", "scripting",
        "bash script", "shell script", "c++", "cpp", "java", "rust", "golang",
        "php", "ruby", "sql", "react", "vue", "dockerfile", "web page", "webpage", "website",
    }
    has_tech = any(re.search(rf"\b{re.escape(tech)}\b", lowered) for tech in tech_keywords)
    if has_tech:
        action_words = {"make", "write", "create", "build", "generate", "code", "how", "example", "sample", "template"}
        words = set(re.findall(r"[a-z0-9]+", lowered))
        if words & action_words:
            return True
    return False


def _is_kb_result_relevant(query: str, title: str) -> bool:
    """Check if a knowledge db result is relevant to the query based on title/command matching."""
    clean_title = re.sub(r"\s*\([0-9a-zA-Z]+\)$", "", title).strip().casefold()
    title_words = set(re.findall(r"[a-z0-9_.-]+", clean_title))
    query_words = {
        w.casefold() for w in re.findall(r"[a-z0-9_.-]+", query)
        if len(w) > 1 and w.casefold() not in STOP_WORDS
    }
    if query_words & title_words:
        return True
    for qw in query_words:
        if len(qw) >= 3 and (qw in clean_title or any(qw in tw for tw in title_words)):
            return True
    return False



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
        show_time: bool = True,
        stream: bool = True,
        knowledge_db_path: Path | str | None = None,
        use_knowledge_db: bool = True,
        extended_knowledge_db_path: Path | str | None = None,
    ):
        _load_runtime()
        _load_runtime("RagRouter")
        self.knowledge_dir = knowledge_dir
        self.mode = mode
        self.enable_profiling = enable_profiling
        self.show_time = show_time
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
        self.extended_knowledge_db_path = (
            Path(extended_knowledge_db_path) if use_knowledge_db and extended_knowledge_db_path else None
        )
        if not use_knowledge_db:
            self.knowledge_db_path = None
        elif knowledge_db_path is not None:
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
            _load_runtime("LocalRag")
            self._rag = LocalRag(self.knowledge_roots)
        return self._rag

    @rag.setter
    def rag(self, val: LocalRag) -> None:
        self._rag = val

    @property
    def system_context(self) -> SystemContextCollector:
        if self._system_context is None:
            _load_runtime("SystemContextCollector")
            self._system_context = SystemContextCollector()
        return self._system_context

    @system_context.setter
    def system_context(self, val: SystemContextCollector) -> None:
        self._system_context = val

    @property
    def provider(self) -> AnswerProvider:
        if self._provider is None:
            _load_runtime("build_provider")
            self._provider = build_provider()
        return self._provider

    @provider.setter
    def provider(self, val: AnswerProvider) -> None:
        self._provider = val

    @property
    def model(self) -> str:
        return getattr(self.provider, "model", "unknown")

    def set_model(self, model_name: str) -> None:
        _load_runtime("ExtractiveProvider", "build_provider")
        cleaned = model_name.strip()
        if not cleaned:
            raise ValueError("Model name cannot be empty.")
        if isinstance(self.provider, ExtractiveProvider):
            self.provider = build_provider(name="ollama", model=cleaned)
        elif hasattr(self.provider, "model"):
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

    def _confirm_corrections(
        self, text: str, candidates: tuple[Correction, ...],
        spans: tuple[tuple[int, int, Correction], ...] | None = None,
    ) -> tuple[str, bool]:
        if not self._custom_confirm_fn and not sys.stdin.isatty():
            return text, False
        if spans is None:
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

    def _show_time_taken(self, total_ms: float) -> None:
        if not getattr(self, "show_time", True):
            return
        if os.getenv("AIE_SHOW_TIME", "1") == "0":
            return
        if total_ms < 1000:
            time_str = f"{total_ms:.0f} ms" if total_ms >= 1 else f"{total_ms:.2f} ms"
        else:
            time_str = f"{total_ms / 1000:.2f} s"
        console.print(f"[dim]⚡ Time taken: {time_str}[/dim]")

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

        spans = _correction_spans(original)
        candidates = tuple(candidate for _, _, candidate in spans)
        query, corrected = self._confirm_corrections(original, candidates, spans)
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
            msg = "Hello! Ask me a Linux question or describe what you need. Type /help for AIE controls."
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
            else:
                self._show_time_taken(profile["total_ms"])
            self.history.append(turn)
            if session is not None:
                session.add_user_message(original)
                session.add_assistant_message(f"Executed package plan for {plan.package}: {plan.action}")
                session.save()
            return True
        is_how_to = _is_question(query)
        if not is_how_to and classify_request(query) is RequestKind.PACKAGE_REQUEST:
            action, raw_name = _extract_package_target(query)

            # 1. Unsupported applications on Linux (e.g. MS Word, Photoshop)
            unsupported = _lookup_unsupported_app(raw_name)
            if unsupported:
                msg = _format_unsupported_app_message(unsupported)
                console.print(Panel(
                    _safe_text(msg),
                    title="🤖 Assistant — unsupported application",
                    border_style="yellow",
                ))
                turn.update({"status": "package_request_needs_clarification", "unsupported_app": unsupported["name"]})
                self.history.append(turn)
                return True

            # 2. Check if raw_name resolves via COMMON_APPS or apt-cache
            norm = _normalise_app_name(raw_name)
            resolved = _resolve_package_name(raw_name)
            if not resolved and norm:
                for search_term in dict.fromkeys((norm, raw_name)):
                    resolved = _apt_search_package(search_term)
                    if resolved:
                        break

            # Direct commands that can be planned and confirmed directly
            is_direct = query.strip().lower().startswith(
                ("sudo ", "apt ", "nala ", "aie ", "install ", "remove ", "uninstall ", "purge ")
            )

            if resolved and is_direct:
                plan = _build_package_plan(action, resolved)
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
                else:
                    self._show_time_taken(profile["total_ms"])
                self.history.append(turn)
                if session is not None:
                    session.add_user_message(original)
                    session.add_assistant_message(f"Resolved package for {raw_name}: {resolved}")
                    session.save()
                return True

            # Conversational or unresolved package request
            if resolved:
                msg = _format_conversational_package_message(action, resolved, raw_name)
            else:
                msg = _format_package_not_found_message(raw_name, action)

            console.print(Panel(
                _safe_text(msg),
                title="🤖 Assistant — package request",
                border_style="yellow",
            ))
            turn.update({"status": "package_request_needs_clarification"})
            self.history.append(turn)
            return True

        _load_runtime("ExtractiveProvider", "RagChunk")
        direct_model = (self.mode == "code" or _is_creation_or_code_request(query)) and not isinstance(self.provider, ExtractiveProvider)
        route = self.rag_router.route(query)
        t_route = time.perf_counter()

        rag_chunks = self.rag.search(query) if not direct_model and route in {"rag", "system"} else ()
        t_rag = time.perf_counter()

        facts = self.system_context.collect(query, intent) if not direct_model and route == "system" else ()
        t_context = time.perf_counter()

        turn.update({"route": route, "rag_sources": [str(chunk.source) for chunk in rag_chunks], "system_context": [fact.name for fact in facts]})

        history_seq = session.get_history() if session is not None else None
        answer_text = ""

        if direct_model:
            answer_text = self._show_model_fallback(query, extra_context=extra_context, history=history_seq)
            turn.update({"status": "answer", "topic": "model", "confidence": "model"})
        elif rag_chunks:
            answer_text = self._show_rag_result(rag_chunks, facts, query, extra_context=extra_context, history=history_seq)
            turn.update({"status": "answer", "topic": rag_chunks[0].document, "confidence": "retrieved"})
        else:
            result = self.pagetree.lookup_detailed(query, intent)
            if result is None or result.confidence == "low" or (not isinstance(self.provider, ExtractiveProvider) and result.confidence != "high"):
                raw_kb_results = []
                for db_path in dict.fromkeys((self.knowledge_db_path, self.extended_knowledge_db_path)):
                    if db_path and db_path.is_file():
                        raw_kb_results.extend(search_knowledge_db(query, db_path=db_path, limit=3))
                # Prefer host-specific guidance; scores from separate FTS indexes are not comparable.
                seen = set()
                kb_results = []
                for result_row in raw_kb_results:
                    key = (result_row["title"], result_row["content"])
                    if key not in seen and _is_kb_result_relevant(query, result_row.get("title", "")):
                        seen.add(key)
                        kb_results.append(result_row)
                kb_results = kb_results[:3]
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
                elif isinstance(self.provider, ExtractiveProvider) and result is not None and result.confidence == "low":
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
        else:
            self._show_time_taken(profile["total_ms"])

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
        from .rendering import answer_panel, stream_answer
        _load_runtime("ExtractiveProvider")

        def render(answer: str):
            return answer_panel(answer, header, title, self.mode)

        def display(answer: str) -> None:
            if console.is_terminal:
                console.print(render(answer))
            else:
                # Pipes and batch requests need the text, without the costly
                # Markdown layout or a terminal-width box around every line.
                console.print(f"{title}\n{header}\n\n{answer}", markup=False, highlight=False, soft_wrap=True)

        if (not self.stream or not console.is_terminal or isinstance(self.provider, ExtractiveProvider)
                or not callable(getattr(self.provider, "stream_answer", None))):
            try:
                answer = _call_provider_answer(self.provider, query, context, self.mode, history=history)
            except RuntimeError as error:
                answer = context + f"\n\n> Local model unavailable: {error}"
            display(answer)
            return answer

        try:
            with console.status("[bold cyan]Consulting AI model...[/bold cyan]", spinner="dots") as status:
                token_iter = iter(_call_provider_stream(self.provider, query, context, self.mode, history=history))
                try:
                    first = next(token_iter)
                except StopIteration:
                    first = None
                status.stop()

            if first is None:
                answer = _call_provider_answer(self.provider, query, context, self.mode, history=history)
                display(answer)
                return answer

            return stream_answer(token_iter, first, console=console, render=render)
        except RuntimeError as error:
            answer = context + f"\n\n> AI model unavailable: {error}"
            display(answer)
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
        source_names = ", ".join(dict.fromkeys(str(chunk.source).replace("\\", "/") for chunk in chunks))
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
    _load_runtime()
    from .shell import install_shell_integration as install
    return install(console=console)


def uninstall_shell_integration() -> int:
    _load_runtime()
    from .shell import uninstall_shell_integration as uninstall
    return uninstall(console=console)


def setup_readline_history(history_filename: str = "history") -> Path | None:
    from .shell import setup_readline_history as setup
    return setup(history_filename)


def format_prompt(cwd_display: str) -> str:
    from .shell import format_prompt as format_shell_prompt
    return format_shell_prompt(cwd_display)


def format_continuation_prompt() -> str:
    from .shell import format_continuation_prompt as continuation
    return continuation()


def is_shell_command(text: str) -> bool:
    from .shell import is_shell_command as classify_shell
    return classify_shell(text, package_plan=package_plan)


def handle_shell_command(cmd_str: str) -> int:
    _load_runtime()
    from .shell import handle_shell_command as execute
    return execute(cmd_str, console=console, change_directory=handle_cd)


def handle_cd(arg: str) -> None:
    _load_runtime()
    from .shell import handle_cd as change_directory
    change_directory(arg, console=console)


def choose_model_interactive(assistant: SimpleModeAssistant) -> str | None:
    _load_runtime()
    from .repl import choose_model_interactive as choose
    return choose(assistant, console=console)


def run_repl(assistant: SimpleModeAssistant, session: Session | None, *, interactive: bool = False) -> int:
    _load_runtime()
    from .repl import run_repl as run
    return run(
        assistant, session, console=console, setup_history=setup_readline_history,
        format_prompt=format_prompt,
        handle_shell_command=handle_shell_command, handle_cd=handle_cd,
        choose_model=choose_model_interactive, interactive=interactive,
    )


def main():
    from aie import __version__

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
    parser.add_argument("--repl", "--shell", action="store_true", dest="repl", help="Start an interactive standalone AIE shell/REPL session")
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
    parser.add_argument("--index-mandb", "--sync-mandb", action="store_true", help="Read and index all system manual pages (mandb) into knowledge database")
    parser.add_argument("--knowledge-stats", action="store_true", help="Display knowledge base data point statistics")
    parser.add_argument("--optimize-db", action="store_true", help="Optimize and compact the knowledge database")
    parser.add_argument("--download-knowledge", action="store_true", help="Download the optional extended knowledge pack")
    parser.add_argument("--knowledge-db", metavar="DB_FILE", default=None, help="Path to SQLite knowledge database file")
    parser.add_argument("--no-knowledge-db", action="store_true", help="Disable SQLite knowledge database retrieval")
    parser.add_argument("--ask", metavar="QUESTION", help="Answer one question and exit")
    parser.add_argument("--no-stream", action="store_true", help="Disable live token streaming")
    parser.add_argument("--profile", action="store_true", help="Display execution latency breakdown across processing stages")
    parser.add_argument("--no-time", action="store_true", help="Do not display the elapsed execution time at the end")
    parser.add_argument("--debug", action="store_true", help="Show diagnostic logging")
    parser.add_argument("query", nargs="*", help="Optional question or command to run directly")
    args = parser.parse_args()
    _load_runtime()
    _load_runtime("logging", "logger")
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    if args.debug:
        logging.basicConfig(level=logging.DEBUG)

    if args.optimize_db or args.download_knowledge:
        operation = "download knowledge pack" if args.download_knowledge else "optimize knowledge database"
        try:
            from .knowledge_db import optimize_knowledge_db, download_knowledge_pack, get_extended_knowledge_db_path

            target = Path(args.knowledge_db).expanduser().resolve() if args.knowledge_db else (
                get_extended_knowledge_db_path() if args.download_knowledge else get_knowledge_db_path()
            )
            with console.status(f"Working: {operation}...", spinner="dots") as status:
                if args.download_knowledge:
                    def progress(received: int, total: int | None = None) -> None:
                        detail = f"{received:,} bytes" + (f" / {total:,}" if total else "")
                        status.update(f"Downloading knowledge pack: {detail}")
                    download_knowledge_pack(target, progress)
                    message = f"Knowledge pack downloaded to {target}."
                else:
                    if not target.is_file():
                        console.print(_safe_text(f"No knowledge database at {target}; built-in guides remain available."))
                        return 0
                    saved_mb = optimize_knowledge_db(target)
                    message = f"Knowledge database optimized: {target}\nSpace reclaimed: {saved_mb:.2f} MB."
            console.print(Panel(_safe_text(message), border_style="green"))
            return 0
        except KeyboardInterrupt:
            console.print(_safe_text("Cancelled."))
            return 130
        except Exception as error:
            console.print(Panel(_safe_text(f"Failed to {operation}: {error}"), border_style="red"))
            return 1

    if args.install_integration:
        return install_shell_integration()
    if args.uninstall_integration:
        return uninstall_shell_integration()

    if args.list_chats:
        _load_runtime("SessionManager")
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
        _load_runtime("SessionManager")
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
        _load_runtime("DEFAULT_MODEL")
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
            target_db = Path(args.knowledge_db).expanduser().resolve() if args.knowledge_db else None
            with console.status(f"[bold cyan]Importing data points from {args.add_data}...[/bold cyan]", spinner="dots"):
                count = import_jsonl_data(args.add_data, db_path=target_db)
            stats = get_knowledge_db_stats(target_db)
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
        stats = get_knowledge_db_stats(Path(args.knowledge_db).expanduser().resolve() if args.knowledge_db else None)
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

    if args.index_mandb:
        from aie.knowledge_db import index_mandb, get_knowledge_db_stats
        try:
            target_db = Path(args.knowledge_db).expanduser().resolve() if args.knowledge_db else None
            with console.status("[bold cyan]Reading and indexing all system manual pages (mandb)...[/bold cyan]", spinner="dots"):
                count = index_mandb(db_path=target_db)
            stats = get_knowledge_db_stats(target_db)
            console.print(Panel(
                f"[bold green]Successfully indexed {count:,} manual pages from mandb![/bold green]\n\n"
                f"• Total Data Points: [bold cyan]{stats['count']:,}[/bold cyan]\n"
                f"• Database Size: [magenta]{stats['size_mb']} MB[/magenta]\n"
                f"• Location: [dim]{stats['path']}[/dim]",
                title="📚 Manual Pages (mandb) Indexed",
                border_style="green",
            ))
            return 0
        except Exception as err:
            console.print(Panel(f"Failed to index mandb: {err}", border_style="red"))
            return 1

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
        from aie.profile import run_wizard
        run_wizard()
        if sys.stdin.isatty():
            from .knowledge_db import index_mandb
            try:
                if Prompt.ask("Index installed manual pages locally (no download)?", choices=["y", "n"], default="n") == "y":
                    target_db = Path(args.knowledge_db).expanduser().resolve() if args.knowledge_db else None
                    with console.status("Indexing local manual pages..."):
                        count = index_mandb(db_path=target_db)
                    console.print(_safe_text(f"Indexed {count:,} manual pages."))
            except (KeyboardInterrupt, EOFError):
                console.print(_safe_text("Indexing cancelled; built-in guides remain available."))
            except (OSError, ValueError) as error:
                console.print(_safe_text(f"Indexing failed: {error}. Retry with aie --index-mandb."))
        return 0

    effective_mode = "code" if args.code else args.mode

    # Fast-path for package requests: requires no knowledge base or model loading
    if query_text and package_plan(query_text) is not None:
        try:
            assistant = SimpleModeAssistant(
                knowledge_dir="",
                mode=effective_mode,
                enable_profiling=args.profile,
                show_time=not args.no_time,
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
        _load_runtime("DEFAULT_MODEL", "build_provider")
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
        extended_db = None
        if not args.no_knowledge_db:
            if args.knowledge_db:
                effective_db = Path(args.knowledge_db).expanduser().resolve()
            else:
                db_cand = get_knowledge_db_path()
                if db_cand.is_file():
                    effective_db = db_cand
                if not os.getenv("AIE_KNOWLEDGE_DB"):
                    from .knowledge_db import get_extended_knowledge_db_path
                    extended_db = get_extended_knowledge_db_path()

        assistant = SimpleModeAssistant(
            knowledge_dir,
            effective_mode,
            provider=provider,
            rag_knowledge_dirs=rag_dirs,
            enable_profiling=args.profile,
            show_time=not args.no_time,
            stream=not args.no_stream,
            knowledge_db_path=effective_db,
            use_knowledge_db=not args.no_knowledge_db,
            extended_knowledge_db_path=extended_db,
        )
    except (OSError, ValueError) as error:
        console.print(_safe_text(f"Error: Knowledge base is unavailable: {error}"))
        return 1

    active_session: Session | None = None
    if args.chat or args.repl:
        _load_runtime("SessionManager")
        session_mgr = SessionManager()
        session_id = args.chat or f"repl_{int(time.time())}"
        try:
            active_session = session_mgr.get_or_create(session_id)
        except ValueError as err:
            console.print(Panel(str(err), border_style="red"))
            return 1

    if args.repl or query_text in {"shell", "repl"}:
        return run_repl(assistant, session=active_session, interactive=True)

    if query_text in {"/model", ":model", "model", "/models", ":models", "models"}:
        choose_model_interactive(assistant)
        return 0

    if query_text and query_text.startswith(("/model ", ":model ", "model ")):
        parts = query_text.split(maxsplit=1)
        if len(parts) > 1:
            from aie.config import set_configured_model
            new_model = parts[1].strip()
            try:
                assistant.set_model(new_model)
                set_configured_model(new_model)
                console.print(Panel(
                    f"[bold green]✓ Active model set to:[/bold green] [bold cyan]{new_model}[/bold cyan]\n"
                    f"[dim]Saved to ~/.config/aie/config.json[/dim]",
                    title="⚙️ Model Updated",
                    border_style="green",
                ))
            except Exception as err:
                console.print(Panel(f"Failed to switch model: {err}", border_style="red"))
            return 0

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

    from aie.profile import has_valid_profile, run_wizard
    if sys.stdin.isatty() and not has_valid_profile():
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

    return run_repl(assistant, active_session, interactive=True)


if __name__ == "__main__":
    raise SystemExit(main())
