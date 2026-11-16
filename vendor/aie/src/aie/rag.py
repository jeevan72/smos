"""On-demand, local retrieval for the AIE assistant with persistent mtime index caching.

This is a compact lexical RAG implementation with an in-memory sparse index.
To optimize startup latency, chunked documents and IDF scores are cached to disk
under ~/.cache/aie/ and invalidated automatically whenever any source document's
mtime changes.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass
import json
from math import log, sqrt
import os
from pathlib import Path
import re
import tempfile
from typing import Iterable, Sequence

STOP_WORDS = frozenset({
    "a", "an", "and", "are", "at", "be", "can", "do", "for", "from", "how",
    "i", "in", "is", "it", "me", "my", "of", "on", "or", "please", "the",
    "this", "to", "what", "when", "where", "why", "with", "you", "your",
    "write", "script", "scripts", "code", "create", "make", "give", "show", "tell", "using",
})

CACHE_VERSION = 2


def tokenize(text: str) -> tuple[str, ...]:
    text = text.casefold().replace("wi-fi", "wifi")
    tokens: list[str] = []
    for raw in re.findall(r"[a-z0-9][a-z0-9+._-]*", text):
        word = raw.rstrip("._-")
        if word.endswith("s") and len(word) > 4 and not word.endswith("ss"):
            word = word[:-1]
        elif word.endswith("ing") and len(word) > 6:
            word = word[:-3]
        elif word.endswith("ed") and len(word) > 5:
            word = word[:-2]
        if len(word) > 1 and word not in STOP_WORDS:
            tokens.append(word)
    return tuple(tokens)


@dataclass(frozen=True)
class RagChunk:
    """A retrieved, reviewable section of a local knowledge document."""

    document: str
    source: Path | str
    content: str
    score: float


def default_cache_path() -> Path:
    base = os.getenv("XDG_CACHE_HOME")
    cache_dir = Path(base) / "aie" if base else Path.home() / ".cache" / "aie"
    return cache_dir / "rag_cache.json"


class LocalRag:
    """Build or load a compact sparse index with mtime-based disk caching."""

    def __init__(
        self,
        knowledge_dirs: Iterable[str | Path] | str | Path,
        chunk_words: int = 220,
        cache_path: Path | None = None,
    ) -> None:
        if isinstance(knowledge_dirs, (str, Path)):
            knowledge_dirs = [knowledge_dirs]
        self.knowledge_dirs = tuple(Path(path).resolve() for path in knowledge_dirs)
        self.chunk_words = chunk_words
        self.cache_path = cache_path or default_cache_path()
        self.loaded_from_cache: bool = False


        # Discover source files and compute signature for cache invalidation
        self._source_files = self._discover_sources()
        self._file_signatures = self._compute_signatures(self._source_files)

        cached = self._try_load_cache()
        if cached is not None:
            self._chunks, self._idf = cached
            self.loaded_from_cache = True
        else:
            self._chunks = self._load_chunks()
            self._idf = self._build_idf()
            self.loaded_from_cache = False
            self._save_cache()

        # Document features are immutable for this index snapshot. Build once,
        # then visit only chunks sharing a query term on subsequent searches.
        self._features = []
        self._postings: dict[str, set[int]] = {}
        for index, chunk in enumerate(self._chunks):
            tokens = tokenize(chunk.content)
            token_set = frozenset(tokens)
            stems = frozenset(tokenize(chunk.source.stem))
            self._features.append((token_set, stems, self._vector(tokens)))
            for token in token_set:
                self._postings.setdefault(token, set()).add(index)

    @property
    def document_count(self) -> int:
        return len({chunk.source for chunk in self._chunks})

    def _discover_sources(self) -> tuple[Path, ...]:
        sources: list[Path] = []
        seen: set[Path] = set()
        for root in self.knowledge_dirs:
            if not root.is_dir():
                continue
            for path in sorted(root.rglob("*")):
                if path.is_file() and path.suffix.lower() in {".md", ".txt", ".rst"}:
                    resolved = path.resolve()
                    if resolved not in seen:
                        seen.add(resolved)
                        sources.append(resolved)
        return tuple(sources)

    def _compute_signatures(self, sources: Sequence[Path]) -> dict[str, float]:
        signatures: dict[str, float] = {}
        for src in sources:
            try:
                signatures[str(src)] = src.stat().st_mtime
            except OSError:
                continue
        return signatures

    def _try_load_cache(self) -> tuple[tuple[RagChunk, ...], dict[str, float]] | None:
        if not self.cache_path.is_file():
            return None
        try:
            data = json.loads(self.cache_path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or data.get("version") != CACHE_VERSION:
                return None
            if data.get("chunk_words") != self.chunk_words:
                return None
            if data.get("knowledge_roots") != [str(d) for d in self.knowledge_dirs]:
                return None
            if data.get("file_signatures") != self._file_signatures:
                return None

            chunks = tuple(
                RagChunk(
                    document=c["document"],
                    source=Path(c["source"]),
                    content=c["content"],
                    score=float(c.get("score", 0.0)),
                )
                for c in data["chunks"]
            )
            idf = {k: float(v) for k, v in data["idf"].items()}
            return chunks, idf
        except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError):
            return None

    def _save_cache(self) -> None:
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            data = {
                "version": CACHE_VERSION,
                "chunk_words": self.chunk_words,
                "knowledge_roots": [str(d) for d in self.knowledge_dirs],
                "file_signatures": self._file_signatures,
                "chunks": [
                    {
                        "document": chunk.document,
                        "source": str(chunk.source),
                        "content": chunk.content,
                        "score": chunk.score,
                    }
                    for chunk in self._chunks
                ],
                "idf": self._idf,
            }
            # Write to a temporary file in the same directory before replacing atomically
            with tempfile.NamedTemporaryFile(
                "w",
                dir=self.cache_path.parent,
                delete=False,
                encoding="utf-8",
            ) as tmp:
                json.dump(data, tmp)
                tmp_path = Path(tmp.name)
            tmp_path.replace(self.cache_path)
        except OSError:
            # Cache failure (e.g. read-only system) should never prevent normal functioning
            pass

    def _load_chunks(self) -> tuple[RagChunk, ...]:
        chunks: list[RagChunk] = []
        for source in self._source_files:
            try:
                text = source.read_text(encoding="utf-8", errors="replace")
            except (OSError, UnicodeError):
                continue
            for content in self._chunk_document(text):

                chunks.append(RagChunk(source.stem, source, content, 0.0))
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
        if not query_tokens:
            return ()
        ranked: list[RagChunk] = []
        if self._chunks:
            query_vector = self._vector(query_tokens)
            if query_vector:
                query_set = set(query_tokens)
                candidates: set[int] = set()
                for token in query_set:
                    candidates.update(self._postings.get(token, ()))
                # Original chunk order remains the stable tie-break for one file.
                for index in sorted(candidates):
                    chunk = self._chunks[index]
                    token_set, stem_tokens, chunk_vector = self._features[index]
                    common_tokens = query_set & token_set
                    stem_match = bool(query_set & stem_tokens)
                    if len(query_tokens) >= 3 and len(common_tokens) < 2 and not stem_match:
                        continue
                    score = sum(query_vector.get(token, 0.0) * chunk_vector.get(token, 0.0) for token in query_vector)
                    if stem_match:
                        score += 0.2 * len(query_set & stem_tokens)
                    if score > 0:
                        ranked.append(RagChunk(chunk.document, chunk.source, chunk.content, round(score, 4)))
        ordered = sorted(ranked, key=lambda item: (-item.score, str(item.source)))
        cutoff = max(0.20, ordered[0].score * 0.35) if ordered else 0.20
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
        words = set(re.findall(r"[a-z0-9][a-z0-9+._-]*", query.casefold()))
        if words & self.TROUBLESHOOTING_TERMS and ({"not", "working"} <= words or words & (self.TROUBLESHOOTING_TERMS - {"not", "working"})):
            return "system"
        if words & self.KNOWLEDGE_TERMS or len(words) > 3:
            return "rag"
        return "simple"
