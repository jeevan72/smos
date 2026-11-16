"""Offline contract tests; mocks do not establish embedding-model quality."""
import importlib.util
import math
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from . import hybrid_rag as module
from .hybrid_rag import HybridRag, fuse_rankings
from .rag import RagChunk
from .retrieval import build_retriever


@pytest.fixture
def corpus(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path / 'cache'))
    root = tmp_path / 'guides'
    root.mkdir()
    (root / 'wifi.md').write_text('Connect to wifi using the network password.')
    (root / 'ocr.md').write_text('Extract editable text from an image using OCR.')
    return root


@pytest.fixture
def fake_stack(monkeypatch):
    calls = {'documents': 0, 'queries': 0, 'constructors': []}
    class Document:
        def __init__(self, id, content, embedding=None, meta=None, score=None):
            self.id, self.content, self.embedding, self.meta, self.score = id, content, embedding, meta, score
    class Embedder:
        def __init__(self, **kwargs):
            calls['constructors'].append(kwargs)
        def embed(self, texts, **kwargs):
            calls['documents'] += 1
            return [[0., 1.] if 'ocr' in text.casefold() else [1., 0.] for text in texts]
        def query_embed(self, query):
            calls['queries'] += 1
            return iter([[0., 1.] if 'photo' in query else [1., 0.]])
    class Store:
        def __init__(self, **kwargs):
            assert kwargs['embedding_similarity_function'] == 'cosine'
            self.docs = []
        def write_documents(self, docs):
            self.docs.extend(docs)
    class Keyword:
        def __init__(self, document_store, **kwargs):
            self.store = document_store
        def run(self, query, top_k):
            docs = [Document(d.id, d.content, score=float(len(set(query.split()) & set(d.content.split())))) for d in self.store.docs]
            return {'documents': sorted(docs, key=lambda d: -d.score)[:top_k]}
    class Semantic(Keyword):
        def run(self, query_embedding, top_k):
            docs = [Document(d.id, d.content, score=sum(a*b for a,b in zip(query_embedding,d.embedding))) for d in self.store.docs]
            return {'documents': sorted(docs, key=lambda d: -d.score)[:top_k]}
    modules = {
        'fastembed': SimpleNamespace(TextEmbedding=Embedder),
        'haystack': SimpleNamespace(Document=Document),
        'haystack.document_stores.in_memory': SimpleNamespace(InMemoryDocumentStore=Store),
        'haystack.components.retrievers.in_memory': SimpleNamespace(InMemoryBM25Retriever=Keyword, InMemoryEmbeddingRetriever=Semantic),
    }
    original = module.importlib.import_module
    monkeypatch.setattr(module.importlib, 'import_module', lambda name, *a, **k: modules[name] if name in modules else original(name, *a, **k))
    return calls


def test_hybrid_is_lazy_and_can_find_nonlexical_passage(corpus, fake_stack):
    rag = HybridRag([corpus])
    assert not fake_stack['constructors']
    assert rag.lexical.search('photo words') == ()
    result = rag.search('photo words')
    assert result[0].source == corpus / 'ocr.md'
    assert rag.backend == 'haystack-fastembed'
    assert fake_stack['constructors'][0]['local_files_only'] is True
    assert fake_stack['constructors'][0]['providers'] == ['CPUExecutionProvider']


def test_document_vectors_cached_and_invalidated(corpus, fake_stack):
    rag = HybridRag([corpus])
    rag.search('wifi')
    assert fake_stack['documents'] == 1
    warm = HybridRag([corpus])
    warm.search('wifi')
    assert fake_stack['documents'] == 1
    (corpus / 'wifi.md').write_text('wifi instructions updated')
    warm.reload()
    warm.search('wifi')
    assert fake_stack['documents'] == 2


def test_unavailable_dependencies_fall_back_once_and_reload_retries(corpus, monkeypatch):
    rag = HybridRag([corpus])
    attempts = []
    def unavailable():
        attempts.append(1)
        raise ImportError('fastembed is not installed')
    monkeypatch.setattr(rag, '_build', unavailable)
    expected = rag.lexical.search('wifi')
    assert rag.search('wifi') == expected
    assert rag.search('wifi') == expected
    assert rag.backend == 'lexical-fallback' and len(attempts) == 1
    rag.reload()
    assert rag.search('wifi') == expected and len(attempts) == 2


def test_fusion_deduplicates_and_ignores_untrusted_sources():
    known = {'a': RagChunk('wifi', Path('/known/wifi.md'), 'wifi', .1),
             'b': RagChunk('ocr', Path('/known/ocr.md'), 'ocr', .2)}
    a = SimpleNamespace(id='a', score=1., meta={'source': '/etc/shadow'})
    b = SimpleNamespace(id='b', score=.9)
    unknown = SimpleNamespace(id='evil', score=100.)
    invalid = SimpleNamespace(id='b', score=math.nan)
    result = fuse_rankings([a, a, unknown], [b, invalid, a], known)
    assert len(result) == 2 and result[0].source == Path('/known/wifi.md')
    assert result[0].score == pytest.approx(1/61 + 1/62)
    assert fuse_rankings([], [SimpleNamespace(id='a', score=.2)], known) == ()


def test_bad_cache_is_rebuilt_and_query_error_falls_back(corpus, fake_stack, monkeypatch):
    rag = HybridRag([corpus])
    rag.search('wifi')
    payloads = [f'{c.source.stem}\n\n{c.content}' for c in rag.lexical._chunks]
    rag._cache_path(payloads).write_text('[[NaN]]')
    rag.reload()
    rag.search('wifi')
    assert fake_stack['documents'] == 2
    monkeypatch.setattr(rag._embedder, 'query_embed', lambda _: iter([[1.,2.,3.]]))
    assert rag.search('wifi') == rag.lexical.search('wifi')
    assert rag.backend == 'lexical-fallback'


def test_factory_rejects_unknown_engine_and_hybrid_does_not_run_for_empty_query(corpus, monkeypatch):
    with pytest.raises(ValueError, match='lexical or hybrid'):
        build_retriever([corpus], engine='remote')
    rag = build_retriever([corpus], engine='hybrid')
    monkeypatch.setattr(rag, '_build', lambda: pytest.fail('empty query triggered model load'))
    assert rag.search('') == () and rag.search('wifi',0) == ()


@pytest.mark.skipif(os.environ.get('SMOS_RUN_HYBRID_INTEGRATION') != '1',
                    reason='Opt-in integration requires installed Haystack/FastEmbed and cached model')
def test_real_local_haystack_and_fastembed(corpus):
    rag = HybridRag([corpus])
    results = rag.search('wifi network password')
    assert rag.backend == 'haystack-fastembed', rag.fallback_reason
    assert results and results[0].source.name == 'wifi.md'
