"""On-demand, local retrieval for the SimpleMode assistant.

This is deliberately a small lexical RAG implementation.  It has no server,
database, embedding download, or network dependency: documents are chunked and
ranked only while a user request is being handled.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import hashlib
import importlib
import json
from math import isfinite, log, sqrt
import os
from pathlib import Path
import re
import tempfile
from typing import Iterable
import unicodedata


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
    """Load cached features or build them once with Python or optional Rust."""

    CACHE_VERSION = 2
    MAX_CACHE_BYTES = 64 * 1024 * 1024
    # Small libraries showed negligible native benefit; avoid import overhead.
    MIN_NATIVE_BYTES = 256 * 1024

    def __init__(self, knowledge_dirs: Iterable[str | Path], chunk_words: int = 220,
                 *, backend: str | None = None, cache_path: str | Path | bool | None = None,
                 policy_path: str | Path | None = None) -> None:
        self.knowledge_dirs = tuple(Path(path).resolve() for path in knowledge_dirs)
        if chunk_words < 1:
            raise ValueError("chunk_words must be positive")
        self.chunk_words = chunk_words
        choice = backend or os.getenv("SIMPLEMODE_RAG_BACKEND", "auto")
        if choice not in {"auto", "python", "rust"}:
            raise ValueError("RAG backend must be auto, python, or rust")
        self._backend_choice = choice
        self._rust = self._native_module() if choice == "rust" else None
        if choice == "rust" and self._rust is None:
            raise RuntimeError("Rust indexer is unavailable; run tools/build_rag_native.py")
        self.backend = "rust" if self._rust is not None else "python"
        if cache_path is False:
            self.cache_path = None
        elif cache_path is None:
            key = hashlib.sha256(json.dumps([str(p) for p in self.knowledge_dirs]).encode()).hexdigest()[:24]
            base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
            self.cache_path = base / "simplemode" / "rag" / f"{key}.json"
        else:
            self.cache_path = Path(cache_path)
        # An explicit policy is optional; a corrupt file never breaks retrieval.
        policy_path = policy_path or os.environ.get("SIMPLEMODE_RAG_POLICY")
        self.policy = None
        if policy_path:
            try:
                from .rag_policy import RagPolicy
            except ImportError:
                from rag_policy import RagPolicy
            self.policy = RagPolicy.load(policy_path)
        self.reload()

    @staticmethod
    def _native_module():
        try:
            module = importlib.import_module(".smos_rag_native", __package__) if __package__ else importlib.import_module("smos_rag_native")
            return module if module.INDEX_VERSION == 1 else None
        except (ImportError, OSError, AttributeError):
            return None

    def reload(self) -> None:
        """Re-scan knowledge directories to pick up newly learned documents."""
        self.loaded_from_cache = False
        self._sources = self._discover_sources()
        if self._try_load_cache():
            self.loaded_from_cache = True
            return
        if self._backend_choice == "auto":
            self._rust = self._native_module() if sum(source[3] for source in self._sources) >= self.MIN_NATIVE_BYTES else None
            self.backend = "rust" if self._rust is not None else "python"
        self._chunks = self._load_chunks()
        if self._rust is None:
            self._build_python_index()
        else:
            # Python casefold has Unicode semantics beyond Rust's lowercase.
            # Normalize here, then cross the native boundary only once per build.
            documents = [(chunk.content.casefold().replace("wi-fi", "wifi"),
                          chunk.source.stem.casefold().replace("wi-fi", "wifi"),
                          "learned" in str(chunk.source).lower()) for chunk in self._chunks]
            self._idf, self._features, self._postings = self._rust.build_index(documents, STOP_WORDS)
        self._save_cache()

    def _build_python_index(self) -> None:
        # Retain compact counts rather than every repeated token in every chunk.
        document_counts = [Counter(tokenize(chunk.content)) for chunk in self._chunks]
        counts: Counter[str] = Counter(token for terms in document_counts for token in terms)
        total = len(self._chunks)
        self._idf = {token: log((total + 1) / (count + 1)) + 1 for token, count in counts.items()}
        self._features: list[tuple[dict[str, float], frozenset[str], bool]] = []
        self._postings: dict[str, list[int]] = {}
        stem_tokens: dict[Path, frozenset[str]] = {}
        for index, (chunk, tokens) in enumerate(zip(self._chunks, document_counts)):
            if chunk.source not in stem_tokens:
                stem_tokens[chunk.source] = frozenset(tokenize(chunk.source.stem))
            stems = stem_tokens[chunk.source]
            self._features.append((self._vector(tokens), stems, "learned" in str(chunk.source).lower()))
            # Filename matches also contribute to the original score, even
            # when that term is absent from this particular section.
            for token in set(tokens) | stems:
                self._postings.setdefault(token, []).append(index)

    def _discover_sources(self) -> tuple[tuple[Path, int, int, int], ...]:
        sources = []
        seen: set[Path] = set()
        for root in self.knowledge_dirs:
            if not root.is_dir():
                continue
            for path in sorted(root.rglob("*")):
                if path.suffix.lower() not in {".md", ".txt", ".rst"}:
                    continue
                try:
                    source = path.resolve()
                    if source in seen or not source.is_file() or not source.is_relative_to(root.resolve()):
                        continue
                    stat = source.stat()
                except (OSError, RuntimeError):
                    continue
                seen.add(source)
                sources.append((source, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size))
        return tuple(sources)

    def _signature(self) -> list:
        return [self.CACHE_VERSION, self.chunk_words, unicodedata.unidata_version,
                [str(p) for p in self.knowledge_dirs],
                [[str(path), mtime, ctime, size] for path, mtime, ctime, size in self._sources]]

    def _try_load_cache(self) -> bool:
        if self.cache_path is None:
            return False
        try:
            with self.cache_path.open("rb") as handle:
                raw = handle.read(self.MAX_CACHE_BYTES + 1)
            if len(raw) > self.MAX_CACHE_BYTES:
                return False
            data = json.loads(raw)
            if data["signature"] != self._signature():
                return False
            sources = {str(source[0]) for source in self._sources}
            chunks = data["chunks"]
            features = data["features"]
            idf, postings = data["idf"], data["postings"]
            if not isinstance(chunks, list) or not isinstance(features, list) or len(chunks) != len(features):
                return False
            if not isinstance(idf, dict) or not isinstance(postings, dict):
                return False
            if not all(isinstance(k, str) and isinstance(v, (int, float)) and isfinite(v) and v > 0 for k, v in idf.items()):
                return False
            restored_chunks = []
            restored_features = []
            for chunk, feature in zip(chunks, features):
                if (not isinstance(chunk, list) or len(chunk) != 3 or not all(isinstance(v, str) for v in chunk)
                        or chunk[1] not in sources):
                    return False
                vector, stems, learned = feature
                if (not isinstance(vector, dict) or not isinstance(stems, list) or type(learned) is not bool
                        or not all(isinstance(t, str) for t in stems)
                        or not all(t in idf and isinstance(v, (int, float)) and isfinite(v) and v > 0 for t, v in vector.items())):
                    return False
                restored_chunks.append(RagChunk(chunk[0], Path(chunk[1]), chunk[2], 0.0))
                restored_features.append((vector, frozenset(stems), learned))
            if not all(isinstance(t, str) and isinstance(indices, list)
                       and all(type(i) is int and 0 <= i < len(chunks) for i in indices)
                       for t, indices in postings.items()):
                return False
            self._chunks = tuple(restored_chunks)
            self._idf, self._features, self._postings = idf, restored_features, postings
            return True
        except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError):
            return False

    def _save_cache(self) -> None:
        if self.cache_path is None or not self._cacheable:
            return
        temporary = None
        try:
            # A concurrently edited source must never be stamped as a valid cache.
            if self._discover_sources() != self._sources:
                return
            data = {"signature": self._signature(),
                    "chunks": [(c.document, str(c.source), c.content) for c in self._chunks],
                    "idf": self._idf,
                    "features": [(vector, sorted(stems), learned) for vector, stems, learned in self._features],
                    "postings": self._postings}
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            serialized = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
            if len(serialized.encode("utf-8")) > self.MAX_CACHE_BYTES:
                return
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.cache_path.parent,
                                             prefix=".rag-", suffix=".tmp", delete=False) as handle:
                temporary = Path(handle.name)
                handle.write(serialized)
            temporary.replace(self.cache_path)
        except (OSError, ValueError):
            pass  # Read-only or full cache storage must not break retrieval.
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass

    @property
    def document_count(self) -> int:
        return len({chunk.source for chunk in self._chunks})

    def _load_chunks(self) -> tuple[RagChunk, ...]:
        chunks: list[RagChunk] = []
        self._cacheable = True
        for source, _, _, _ in self._sources:
            try:
                text = source.read_text(encoding="utf-8", errors="replace")
            except (OSError, UnicodeError):
                self._cacheable = False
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
        bounded = []
        for paragraph in paragraphs:
            words = paragraph.split()
            if len(words) > self.chunk_words:
                bounded.extend(" ".join(words[i:i + self.chunk_words])
                               for i in range(0, len(words), self.chunk_words))
            else:
                bounded.append(paragraph)
        for paragraph in bounded:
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
        if not query_vector and (self.policy is None or not self.policy.nominated_topics(query)):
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
        eligible = tuple(item for item in ordered if item.score >= cutoff)
        if self.policy is not None:
            # Bounded candidate set keeps the optional policy cheap at runtime.
            return self.policy.rerank(query, eligible[:12], corpus=self._chunks)[:limit]
        return eligible[:limit]

    def _vector(self, tokens: Iterable[str]) -> dict[str, float]:
        counts = Counter(tokens)
        values = {token: count * self._idf.get(token, 0.0) for token, count in counts.items() if token in self._idf}
        length = sqrt(sum(value * value for value in values.values()))
        return {token: value / length for token, value in values.items()} if length else {}


class RagRouter:
    """Choose retrieval only when it adds information beyond a short command request."""

    TROUBLESHOOTING_TERMS = frozenset({"slow", "sluggish", "lag", "lagging", "freeze", "freezing", "performance", "broken", "diagnose", "error", "failed", "issue", "not", "problem", "troubleshoot", "why", "working"})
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
