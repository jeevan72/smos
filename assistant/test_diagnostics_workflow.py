"""Regression coverage for bounded retrieval and slowdown diagnostics."""
from .rag import LocalRag, RagRouter
from .system_context import SystemContextCollector


def test_large_paragraph_is_bounded_and_searchable(tmp_path):
    (tmp_path / 'guide.md').write_text(' '.join(['memory'] * 501))
    rag = LocalRag([tmp_path], chunk_words=100, cache_path=False)
    assert len(rag._chunks) == 6
    assert all(len(c.content.split()) <= 100 for c in rag._chunks)
    assert rag.search('memory')


def test_symlink_outside_knowledge_root_is_not_indexed(tmp_path):
    root = tmp_path / 'guides'
    root.mkdir()
    secret = tmp_path / 'private.txt'
    secret.write_text('private material')
    (root / 'link.md').symlink_to(secret)
    assert LocalRag([root], cache_path=False).document_count == 0


def test_slow_request_collects_performance_facts_without_shell():
    calls = []
    def run(argv):
        calls.append(argv)
        return 'observed'
    assert RagRouter().route('OS slow!') == 'system'
    facts = SystemContextCollector(runner=run).collect('OS slow!', 'general')
    assert {'memory', 'system load', 'CPU processes'} <= {f.name for f in facts}
    assert ('free', '-h') in calls
    assert not any('sudo' in argv or 'sh' in argv for argv in calls)


def test_simple_request_does_not_construct_general_rag(tmp_path):
    from .assistant import SimpleModeAssistant
    from .providers import ExtractiveProvider
    (tmp_path / 'index.json').write_text('{"guide": ["guide"]}')
    (tmp_path / 'guide.md').write_text('Local reference guide.')
    assistant = SimpleModeAssistant(str(tmp_path), provider=ExtractiveProvider(), learned_dir=tmp_path / 'learned')
    assistant.process('widgetunknown')
    assert assistant._rag is None
