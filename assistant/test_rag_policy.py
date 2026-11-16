"""Contracts for opt-in trained reranking and lexical fallback."""
import json
from pathlib import Path

from .rag import LocalRag, RagChunk
from .rag_policy import RagPolicy, features, probabilities


def test_contextual_policy_uses_query_and_never_changes_passage():
    first = RagChunk('printer', Path('printer.md'), 'scan paper with a printer', .8)
    second = RagChunk('ocr', Path('ocr.md'), 'extract text from a scanned image', .4)
    policy = RagPolicy({'term:text|topic:ocr': 20.0})
    assert policy.rerank('extract text', (first, second)) == (second, first)
    assert policy.rerank('printer', (first, second)) == (first, second)
    assert probabilities({}, [features('scan', first), features('scan', second)]) == [.5, .5]


def test_invalid_policy_fails_closed(tmp_path):
    policy = tmp_path / 'policy.json'
    for content in ('{}', '[]', '{"version":1,"weights":{"x":NaN}}',
                    '{"version":1,"weights":{"x":999999}}', '{"version":99,"weights":{}}'):
        policy.write_text(content)
        assert RagPolicy.load(policy) is None


def test_opt_in_policy_and_fallback(tmp_path, monkeypatch):
    root = tmp_path / 'guides'
    root.mkdir()
    (root / 'printer.md').write_text('scan scan paper scan')
    (root / 'ocr.md').write_text('scan image text')
    monkeypatch.delenv('SIMPLEMODE_RAG_POLICY', raising=False)
    baseline = LocalRag([root], cache_path=False)
    expected = baseline.search('scan')
    policy = tmp_path / 'policy.json'
    policy.write_text(json.dumps({'version': 1, 'weights': {'term:scan|topic:ocr': 10.0}}))
    monkeypatch.setenv('SIMPLEMODE_RAG_POLICY', str(policy))
    adapted = LocalRag([root], cache_path=False)
    result = adapted.search('scan')
    assert result[0].source.name == 'ocr.md'
    assert set(result) == set(expected)
    policy.write_text('broken')
    assert LocalRag([root], cache_path=False).search('scan') == expected


def test_learned_topic_can_recover_a_missing_lexical_candidate(tmp_path, monkeypatch):
    root = tmp_path / 'guides'
    root.mkdir()
    (root / 'ocr.md').write_text('extract text from images')
    policy = tmp_path / 'policy.json'
    policy.write_text(json.dumps({'version': 1, 'weights': {'term:photograph|topic:ocr': 5.0}}))
    monkeypatch.setenv('SIMPLEMODE_RAG_POLICY', str(policy))
    index = LocalRag([root], cache_path=False)
    assert index.search('photograph')[0].source.name == 'ocr.md'
    assert index.search('volcano') == ()
