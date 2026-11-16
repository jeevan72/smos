"""Small locally trained contextual-bandit policy for passage reranking.

The policy changes retrieval order only. It cannot execute commands or modify an
LLM. Loading is explicit, bounded and falls back to lexical retrieval on error.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import re

VERSION = 1
MAX_BYTES = 512_000


def terms(text):
    return set(re.findall(r'[a-z0-9][a-z0-9+_-]*', text.casefold())) - {
        'a', 'an', 'the', 'how', 'to', 'i', 'my', 'is', 'it', 'for', 'and',
        'can', 'do', 'of', 'in', 'on', 'with', 'please', 'what', 'me', 'why',
    }


def features(query, chunk):
    query_terms = terms(query)
    body = terms(chunk.content)
    topic = Path(chunk.source).stem
    heading = terms(chunk.content.splitlines()[0]) if chunk.content else set()
    denominator = max(1, len(query_terms))
    values = {'lexical_score': chunk.score, 'coverage': len(query_terms & body) / denominator,
              'heading_overlap': len(query_terms & heading) / denominator,
              'filename_overlap': len(query_terms & terms(topic)) / denominator,
              'learned': float('learned' in str(chunk.source).lower()), f'topic:{topic}': 1.0}
    for word in query_terms:
        values[f'term:{word}|topic:{topic}'] = 1 / denominator
    return values


def score(weights, values):
    return sum(weights.get(key, 0.0) * value for key, value in values.items())


def probabilities(weights, candidates):
    logits = [score(weights, values) for values in candidates]
    maximum = max(logits)
    exp = [math.exp(value - maximum) for value in logits]
    total = sum(exp)
    return [value / total for value in exp]


class RagPolicy:
    def __init__(self, weights):
        self.weights = dict(weights)
        self._term_topics = {}
        for key, weight in self.weights.items():
            if key.startswith('term:') and '|topic:' in key:
                word, _, topic = key[5:].partition('|topic:')
                self._term_topics.setdefault(word, {})[topic] = weight

    @classmethod
    def load(cls, path):
        try:
            with Path(path).open('rb') as stream:
                raw = stream.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                return None
            data = json.loads(raw)
            weights = data['weights']
            if data['version'] != VERSION or not isinstance(weights, dict) or len(weights) > 10000:
                return None
            if not all(isinstance(k, str) and len(k) <= 256 and type(v) in (int, float)
                       and math.isfinite(v) and abs(v) <= 100 for k, v in weights.items()):
                return None
            return cls(weights)
        except (OSError, ValueError, TypeError, KeyError, RecursionError):
            return None

    def nominated_topics(self, query):
        # Learned query/topic associations can recover documents missed by the
        # lexical shortlist. Only positive evidence nominates a topic.
        words = terms(query)
        values = {}
        for word in words:
            for topic, weight in self._term_topics.get(word, {}).items():
                values[topic] = values.get(topic, 0.0) + weight / max(1, len(words))
        return tuple(topic for topic, value in sorted(values.items(), key=lambda x: -x[1])
                     if value > .15)[:3]

    def rerank(self, query, chunks, *, corpus=()):
        candidates = list(chunks)
        nominated = set(self.nominated_topics(query))
        seen = {(c.source, c.content) for c in candidates}
        added = {}
        for chunk in corpus:
            topic = Path(chunk.source).stem
            if topic in nominated and (chunk.source, chunk.content) not in seen and added.get(topic, 0) < 2:
                candidates.append(chunk)
                seen.add((chunk.source, chunk.content))
                added[topic] = added.get(topic, 0) + 1
        # Preserve lexical scores and stable tie ordering for downstream callers.
        return tuple(sorted(candidates, key=lambda chunk: -score(self.weights, features(query, chunk))))
