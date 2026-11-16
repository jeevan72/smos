"""Select an optional retrieval engine without importing its heavy dependencies."""
from __future__ import annotations

import os

try:
    from .rag import LocalRag
except ImportError:
    from rag import LocalRag


def build_retriever(knowledge_dirs, *, engine=None, policy_path=None):
    selected = engine or os.environ.get('SIMPLEMODE_RETRIEVAL', 'lexical')
    if selected == 'lexical':
        return LocalRag(knowledge_dirs, policy_path=policy_path)
    if selected == 'hybrid':
        try:
            from .hybrid_rag import HybridRag
        except ImportError:
            from hybrid_rag import HybridRag
        return HybridRag(knowledge_dirs, policy_path=policy_path)
    raise ValueError('Retrieval engine must be lexical or hybrid')
