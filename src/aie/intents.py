"""Small offline TF-IDF intent classifier for SimpleMode requests."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from enum import Enum
from math import log, sqrt
import re


STOP_WORDS = frozenset({"a", "an", "and", "are", "can", "do", "for", "how", "i", "is", "me", "my", "please", "the", "to", "what", "with", "you"})
PACKAGE_VERBS = frozenset({"install", "remove", "uninstall", "purge", "update", "upgrade"})

# Patterns that signal conversational / question intent rather than a direct
# package command.  Checked against the lowered full text.
_QUESTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bhow\s+(to|do\s+i|can\s+i|should\s+i|would\s+i)\b"),
    re.compile(r"\bhow\s+(install|remove|uninstall|purge|update|upgrade)\b"),
    re.compile(r"\b(can|could|would|will)\s+(you|u)\s+(tell|show|explain|help)\b"),
    re.compile(r"\b(what\s+is|what\s+are|what\s+does|explain|tell\s+me)\b"),
    re.compile(r"\b(steps?\s+to|way\s+to|guide|tutorial|instructions?\s+for)\b"),
    re.compile(r"\b(why|when|where)\s+(to|did|does|do|is|are|was|were|can|could|should|would|won'?t|can'?t|not)\b"),
    re.compile(r"\b(is\s+it\s+safe\s+to|should\s+i|can\s+i|may\s+i|how\s+come)\b"),
)


class RequestKind(str, Enum):
    PACKAGE_REQUEST = "package_request"
    NEEDS_MODEL = "needs_model"


def _is_question(text: str) -> bool:
    """Return True when *text* reads like a conversational question."""
    lowered = text.casefold().strip()
    if lowered.endswith("?") and not any(lowered.startswith(verb) for verb in PACKAGE_VERBS):
        return True
    return any(pattern.search(lowered) for pattern in _QUESTION_PATTERNS)


def classify_request(text: str) -> RequestKind:
    """Route package-language deterministically before any model call.

    Direct commands (``install cmake``, ``sudo apt remove vim``) are routed to
    the package handler.  Conversational questions that merely *mention* a
    package verb (``can you tell me how to install chrome``) are sent to the
    model so the user gets a helpful answer instead of a safety wall.
    """
    if _is_question(text):
        return RequestKind.NEEDS_MODEL
    words = re.findall(r"[a-z0-9]+", text.casefold())
    if words and words[0] == "sudo":
        words = words[1:]
    if words[:1] in (["apt"], ["nala"]):
        words = words[1:]
    return RequestKind.PACKAGE_REQUEST if any(word in PACKAGE_VERBS for word in words) else RequestKind.NEEDS_MODEL

TRAINING_EXAMPLES: dict[str, tuple[str, ...]] = {
    "network": ("wifi will not connect", "internet is not working", "connect to wireless network", "ethernet has no connection"),
    "printer": ("printer will not print", "scanner is not detected", "install a printer driver", "printing problem"),
    "updates": ("update my computer", "install security updates", "upgrade installed packages", "system is outdated"),
    "software": ("install an application", "remove a program", "find a package", "software is not opening"),
    "permissions": ("permission denied", "need sudo access", "file ownership problem", "cannot access this folder"),
    "files": ("copy a file", "rename a folder", "find my documents", "free disk space"),
    "terminal": ("terminal command help", "bash command", "run a shell script", "use command line"),
}


def tokenize(text: str) -> tuple[str, ...]:
    return tuple(token for token in re.findall(r"[a-z0-9]+", text.casefold().replace("wi-fi", "wifi")) if token not in STOP_WORDS)


@dataclass(frozen=True)
class IntentResult:
    label: str
    confidence: float


class TfidfIntentClassifier:
    """A dependency-free classifier trained from a small, reviewable local corpus."""

    def __init__(self, examples: dict[str, tuple[str, ...]] = TRAINING_EXAMPLES) -> None:
        self.examples = examples
        documents = [set(tokenize(example)) for entries in examples.values() for example in entries]
        total = len(documents)
        counts: Counter[str] = Counter(token for document in documents for token in document)
        self.idf = {token: log((total + 1) / (count + 1)) + 1 for token, count in counts.items()}
        self.centroids = {label: self._vector(token for example in entries for token in tokenize(example)) for label, entries in examples.items()}

    def _vector(self, tokens: object) -> dict[str, float]:
        counts = Counter(tokens)  # type: ignore[arg-type]
        values = {token: count * self.idf.get(token, 0.0) for token, count in counts.items() if token in self.idf}
        length = sqrt(sum(value * value for value in values.values()))
        return {token: value / length for token, value in values.items()} if length else {}

    def classify(self, text: str) -> IntentResult:
        query = self._vector(tokenize(text))
        if not query:
            return IntentResult("unknown", 0.0)
        scores = {
            label: sum(query.get(token, 0.0) * centroid.get(token, 0.0) for token in query)
            for label, centroid in self.centroids.items()
        }
        label, score = max(scores.items(), key=lambda item: (item[1], item[0]))
        return IntentResult(label if score >= 0.18 else "unknown", round(score, 3))


DEFAULT_CLASSIFIER = TfidfIntentClassifier()
