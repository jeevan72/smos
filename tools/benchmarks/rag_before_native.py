# Frozen pre-change implementation used only for reproducible benchmarks.
"""On-demand, local retrieval for the SimpleMode assistant.

This is deliberately a small lexical RAG implementation.  It has no server,
database, embedding download, or network dependency: documents are chunked and
ranked only while a user request is being handled.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from math import log, sqrt
from pathlib import Path
import re
from typing import Iterable


STOP_WORDS = frozenset({
    "a", "an", "and", "are", "at", "be", "can", "do", "for", "from", "how",
    "i", "in", "is", "it", "me", "my", "of", "on", "or", "please", "the",
    "this", "to", "what", "when", "where", "why", "with", "you", "your",
})


def tokenize(text: str) -> tuple[str, ...]:
    text = text.casefold().replace("wi-fi", "wifi")
    return tuple(
        word for word in re.findall(r"[a-z0-9][a-z0-9+._-]*", text)
        if len(word) > 1 and word not in STOP_WORDS
    )


@dataclass(frozen=True)
class RagChunk:
    """A retrieved, reviewable section of a local knowledge document."""

    document: str
    source: Path
    content: str
    score: float


class LocalRag:
    """Build a compact sparse index in memory for one request session."""

    def __init__(self, knowledge_dirs: Iterable[str | Path], chunk_words: int = 220) -> None:
        self.knowledge_dirs = tuple(Path(path).resolve() for path in knowledge_dirs)
        self.chunk_words = chunk_words
        self.reload()

    def reload(self) -> None:
        """Re-scan knowledge directories to pick up newly learned documents."""
        self._chunks = self._load_chunks()
        self._idf = self._build_idf()
        self._features: list[tuple[dict[str, float], frozenset[str], bool]] = []
        self._postings: dict[str, set[int]] = {}
        for index, chunk in enumerate(self._chunks):
            tokens = tokenize(chunk.content)
            stems = frozenset(tokenize(chunk.source.stem))
            self._features.append((self._vector(tokens), stems, "learned" in str(chunk.source).lower()))
            # Filename matches also contribute to the original score, even
            # when that term is absent from this particular section.
            for token in set(tokens) | stems:
                self._postings.setdefault(token, set()).add(index)

    @property
    def document_count(self) -> int:
        return len({chunk.source for chunk in self._chunks})

    def _load_chunks(self) -> tuple[RagChunk, ...]:
        chunks: list[RagChunk] = []
        seen: set[Path] = set()
        for root in self.knowledge_dirs:
            if not root.is_dir():
                continue
            for source in sorted(path for path in root.rglob("*") if path.is_file() and path.suffix.lower() in {".md", ".txt", ".rst"}):
                source = source.resolve()
                if source in seen:
                    continue
                seen.add(source)
                try:
                    text = source.read_text(encoding="utf-8", errors="replace")
                except (OSError, UnicodeError):
                    continue
                is_learned = "learned" in str(source).lower()
                doc_name = f"🧠 Learned: {source.stem}" if is_learned else source.stem
                for content in self._chunk_document(text):
                    chunks.append(RagChunk(doc_name, source, content, 0.0))
        return tuple(chunks)

    def _chunk_document(self, text: str) -> tuple[str, ...]:
        paragraphs = [paragraph.strip() for paragraph in re.split(r"\n\s*\n", text) if paragraph.strip()]
        chunks: list[str] = []
        current: list[str] = []
        current_words = 0
        for paragraph in paragraphs:
            word_count = len(paragraph.split())
            if current and current_words + word_count > self.chunk_words:
                chunks.append("\n\n".join(current))
                current, current_words = [], 0
            current.append(paragraph)
            current_words += word_count
        if current:
            chunks.append("\n\n".join(current))
        return tuple(chunks)

    def _build_idf(self) -> dict[str, float]:
        total = len(self._chunks)
        counts: Counter[str] = Counter(
            token for chunk in self._chunks for token in set(tokenize(chunk.content))
        )
        return {token: log((total + 1) / (count + 1)) + 1 for token, count in counts.items()}

    def search(self, query: str, limit: int = 3) -> tuple[RagChunk, ...]:
        if limit <= 0:
            return ()
        query_tokens = tokenize(query)
        if not query_tokens or not self._chunks:
            return ()
        query_vector = self._vector(query_tokens)
        if not query_vector:
            return ()
        ranked: list[RagChunk] = []
        query_set = set(query_tokens)
        candidates: set[int] = set()
        for token in query_set:
            candidates.update(self._postings.get(token, ()))
        # Preserve section order for equal scores within a document.
        for index in sorted(candidates):
            chunk = self._chunks[index]
            chunk_vector, stems, learned = self._features[index]
            score = sum(query_vector.get(token, 0.0) * chunk_vector.get(token, 0.0) for token in query_vector)
            # A document named after the requested feature is almost always a
            # better guide than an incidental body-text match.
            score += 0.2 * len(query_set & stems)
            if score > 0:
                # Priority boost for locally learned knowledge from the user
                if learned:
                    score += 0.35
                ranked.append(RagChunk(chunk.document, chunk.source, chunk.content, round(score, 4)))
        ordered = sorted(ranked, key=lambda item: (-item.score, str(item.source)))
        # Do not dilute the prompt with a tangential document that happened to
        # share one common word.  The relative cutoff keeps genuinely related
        # guides together while favouring a precise answer.
        cutoff = max(0.08, ordered[0].score * 0.35) if ordered else 0.08
        return tuple(item for item in ordered if item.score >= cutoff)[:limit]

    def _vector(self, tokens: Iterable[str]) -> dict[str, float]:
        counts = Counter(tokens)
        values = {token: count * self._idf.get(token, 0.0) for token, count in counts.items() if token in self._idf}
        length = sqrt(sum(value * value for value in values.values()))
        return {token: value / length for token, value in values.items()} if length else {}


class RagRouter:
    """Choose retrieval only when it adds information beyond a short command request."""

    TROUBLESHOOTING_TERMS = frozenset({"broken", "diagnose", "error", "failed", "issue", "not", "problem", "troubleshoot", "why", "working"})
    KNOWLEDGE_TERMS = frozenset({"can", "configure", "enable", "explain", "how", "setup", "should", "what", "why"})

    def route(self, query: str) -> str:
        # Routing needs question words such as "how" and "why", which the
        # retrieval tokenizer intentionally removes as stop words.
        words = set(re.findall(r"[a-z0-9][a-z0-9+._-]*", query.casefold()))
        if words & self.TROUBLESHOOTING_TERMS and ({"not", "working"} <= words or words & (self.TROUBLESHOOTING_TERMS - {"not", "working"})):
            return "system"
        if words & self.KNOWLEDGE_TERMS or len(words) > 3:
            return "rag"
        return "simple"
