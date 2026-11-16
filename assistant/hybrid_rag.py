"""Opt-in Haystack BM25 + FastEmbed semantic retrieval with lexical fallback.

Dependencies and model weights must be provisioned separately. Normal requests
never install packages or download a model. No vector service is started.
"""
from __future__ import annotations

import hashlib
import importlib
import json
import logging
import math
import os
from pathlib import Path
import tempfile
import threading

try:
    from .rag import LocalRag, RagChunk, tokenize
except ImportError:
    from rag import LocalRag, RagChunk, tokenize

logger = logging.getLogger(__name__)
DEFAULT_EMBEDDING_MODEL = 'BAAI/bge-small-en-v1.5'
MAX_CHUNKS = 2000
MAX_CACHE_BYTES = 32 * 1024 * 1024


def embedding_settings():
    model = os.environ.get('SIMPLEMODE_EMBEDDING_MODEL', DEFAULT_EMBEDDING_MODEL)
    root = Path(os.environ.get('XDG_CACHE_HOME') or Path.home() / '.cache') / 'simplemode'
    cache = Path(os.environ.get('SIMPLEMODE_EMBEDDING_CACHE', root / 'embedding-models'))
    return model, cache


def create_embedder(*, allow_download=False):
    # Import on demand: the basic OS assistant has no Haystack/ONNX dependency.
    module = importlib.import_module('fastembed')
    model, cache = embedding_settings()
    return module.TextEmbedding(model_name=model, cache_dir=str(cache), threads=2,
                                providers=['CPUExecutionProvider'], local_files_only=not allow_download)


def vector_values(vector):
    values = [float(value) for value in vector]
    if not values or len(values) > 8192 or not all(math.isfinite(v) for v in values):
        raise ValueError('Embedding must be a finite, nonempty numeric vector')
    return values


def fuse_rankings(keyword, semantic, known, *, minimum_similarity=.45, limit=3):
    """Equal-weight reciprocal rank fusion; never trust returned source metadata."""
    scores = {}
    for documents, dense in ((keyword, False), (semantic, True)):
        seen = set()
        rank = 0
        for document in documents:
            doc_id = document.id
            value = document.score
            if doc_id not in known or doc_id in seen or value is None or not math.isfinite(value):
                continue
            if (dense and value < minimum_similarity) or (not dense and value <= 0):
                continue
            seen.add(doc_id)
            rank += 1
            scores[doc_id] = scores.get(doc_id, 0.0) + 1 / (60 + rank)
    ordered = sorted(scores, key=lambda key: (-scores[key], str(known[key].source), key))
    return tuple(RagChunk(known[key].document, known[key].source, known[key].content, scores[key])
                 for key in ordered[:limit])


class HybridRag:
    def __init__(self, knowledge_dirs, *, policy_path=None):
        self.lexical = LocalRag(knowledge_dirs, policy_path=policy_path)
        self._lock = threading.RLock()
        self.minimum_similarity = float(os.environ.get('SIMPLEMODE_SEMANTIC_THRESHOLD', '.45'))
        if not math.isfinite(self.minimum_similarity) or not -1 <= self.minimum_similarity <= 1:
            raise ValueError('Semantic threshold must be between -1 and 1')
        self._reset()

    def _reset(self):
        self.backend = 'hybrid-pending'
        self.fallback_reason = None
        self._ready = False
        self._store = self._embedder = self._keyword = self._semantic = None
        self._known = {}

    @property
    def document_count(self):
        return self.lexical.document_count

    def reload(self):
        with self._lock:
            self.lexical.reload()
            self._reset()

    def _fallback(self, error):
        self.backend = 'lexical-fallback'
        self.fallback_reason = f'{type(error).__name__}: {error}'[:500]
        # Do not retain a partially built model/store after setup failure.
        self._store = self._embedder = self._keyword = self._semantic = None
        self._ready = False
        logger.warning('Hybrid retrieval unavailable; using local lexical retrieval: %s', self.fallback_reason)

    def _cache_path(self, payloads):
        model, cache = embedding_settings()
        key = hashlib.sha256(json.dumps([model, str(cache.resolve()), payloads],
                                        ensure_ascii=False).encode()).hexdigest()
        root = Path(os.environ.get('XDG_CACHE_HOME') or Path.home() / '.cache')
        return root / 'simplemode' / 'hybrid-vectors' / f'{key}.json'

    def _load_vectors(self, path, count):
        try:
            with path.open('rb') as stream:
                raw = stream.read(MAX_CACHE_BYTES + 1)
            if len(raw) > MAX_CACHE_BYTES:
                return None
            data = json.loads(raw)
            if not isinstance(data, list) or len(data) != count:
                return None
            vectors = [vector_values(vector) for vector in data]
            if len({len(vector) for vector in vectors}) != 1:
                return None
            return vectors
        except (OSError, ValueError, TypeError, RecursionError):
            return None

    def _save_vectors(self, path, vectors):
        temporary = None
        try:
            raw = json.dumps(vectors, separators=(',', ':'))
            if len(raw.encode()) > MAX_CACHE_BYTES:
                return
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(raw)
            temporary.replace(path)
        except OSError:
            pass  # Cache storage must never determine whether help works.
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass

    def _build(self):
        chunks = self.lexical._chunks
        if len(chunks) > MAX_CHUNKS:
            raise ValueError(f'Hybrid in-memory limit is {MAX_CHUNKS} chunks; use lexical retrieval or a larger-scale store')
        os.environ.setdefault('HAYSTACK_TELEMETRY_ENABLED', 'false')
        haystack = importlib.import_module('haystack')
        stores = importlib.import_module('haystack.document_stores.in_memory')
        retrievers = importlib.import_module('haystack.components.retrievers.in_memory')
        self._embedder = create_embedder()
        payloads = [f'{chunk.source.stem}\n\n{chunk.content}' for chunk in chunks]
        path = self._cache_path(payloads)
        vectors = self._load_vectors(path, len(chunks))
        if vectors is None:
            vectors = [vector_values(vector) for vector in self._embedder.embed(payloads, batch_size=16)]
            if len(vectors) != len(chunks) or len({len(v) for v in vectors}) != 1:
                raise ValueError('Embedding batch count or dimensions do not match documents')
            self._save_vectors(path, vectors)
        self._dimension = len(vectors[0])
        self._store = stores.InMemoryDocumentStore(embedding_similarity_function='cosine')
        documents = []
        for chunk, payload, vector in zip(chunks, payloads, vectors):
            doc_id = hashlib.sha256((str(chunk.source) + '\0' + chunk.content).encode()).hexdigest()
            if doc_id in self._known:
                continue
            self._known[doc_id] = chunk
            documents.append(haystack.Document(id=doc_id, content=payload, embedding=vector,
                                               meta={'source': str(chunk.source), 'document': chunk.document}))
        self._store.write_documents(documents)
        self._keyword = retrievers.InMemoryBM25Retriever(document_store=self._store)
        self._semantic = retrievers.InMemoryEmbeddingRetriever(document_store=self._store, scale_score=False)
        self._ready = True
        self.backend = 'haystack-fastembed'

    def search(self, query, limit=3):
        if limit <= 0 or not tokenize(query) or not self.lexical._chunks:
            return ()
        # Single writer/model invocation also protects MCP clients calling concurrently.
        with self._lock:
            if self.fallback_reason is not None:
                return self.lexical.search(query, limit)
            try:
                if not self._ready:
                    self._build()
                embedding = vector_values(next(iter(self._embedder.query_embed(query))))
                if len(embedding) != self._dimension:
                    raise ValueError('Query embedding dimension differs from the index')
                top_k = min(max(limit * 3, 6), 20)
                keyword = self._keyword.run(query=query, top_k=top_k)['documents']
                # BM25 can return zero-overlap documents; exclude those explicitly.
                terms = set(tokenize(query))
                keyword = [doc for doc in keyword if doc.id in self._known and terms & set(tokenize(
                    self._known[doc.id].source.stem + ' ' + self._known[doc.id].content))]
                semantic = self._semantic.run(query_embedding=embedding, top_k=top_k)['documents']
                return fuse_rankings(keyword, semantic, self._known,
                                     minimum_similarity=self.minimum_similarity, limit=limit)
            except Exception as error:
                self._fallback(error)
                return self.lexical.search(query, limit)
