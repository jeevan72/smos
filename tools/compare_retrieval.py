#!/usr/bin/env python3
"""Compare lexical and optional hybrid retrieval, distinguishing fallback runs."""
import argparse
import json
from pathlib import Path
import statistics
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from assistant.retrieval import build_retriever


def measure(retriever, cases):
    rows = []
    durations = []
    for case in cases:
        start = time.perf_counter()
        matches = retriever.search(case['query'], limit=3)
        elapsed = (time.perf_counter() - start) * 1000
        durations.append(elapsed)
        documents = [chunk.source.name for chunk in matches]
        relevant = case['relevant']
        rank = next((i+1 for i, doc in enumerate(documents) if doc in relevant), None)
        rows.append({'query': case['query'], 'relevant': relevant, 'results': documents,
                     'top1': bool(documents and documents[0] in relevant) if relevant else not documents,
                     'recall3': len(set(documents) & set(relevant)) / len(set(relevant)) if relevant else not documents,
                     'rr': 1/rank if rank else 0.0, 'ms': elapsed})
    positive = [row for row in rows if row['relevant']]
    negative = [row for row in rows if not row['relevant']]
    warm = durations[1:]
    return {'actual_backend': retriever.backend, 'fallback_reason': getattr(retriever, 'fallback_reason', None),
            'top1_accuracy': sum(row['top1'] for row in positive)/len(positive) if positive else None,
            'recall_at_3': sum(row['recall3'] for row in positive)/len(positive) if positive else None,
            'mrr_at_3': sum(row['rr'] for row in positive)/len(positive) if positive else None,
            'negative_rejection': sum(row['top1'] for row in negative)/len(negative) if negative else None,
            'first_request_ms': durations[0], 'subsequent_median_ms': statistics.median(warm) if warm else None,
            'results': rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--knowledge', type=Path, required=True)
    parser.add_argument('--data', type=Path, required=True)
    parser.add_argument('--split', choices=('validation', 'test'), default='test')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Choose a new output path; previous results are preserved.')
    cases = json.loads(args.data.read_text())[args.split]
    if not cases:
        parser.error('Dataset split is empty')
    engines = {}
    for engine in ('lexical', 'hybrid'):
        engines[engine] = measure(build_retriever([args.knowledge], engine=engine), cases)
    valid = engines['hybrid']['actual_backend'] == 'haystack-fastembed'
    report = {'genuine_hybrid_comparison': valid, 'split': args.split,
              'note': 'Synthetic development dataset; no general quality claim. A lexical fallback is not a hybrid benchmark.',
              'engines': engines}
    with args.output.open('x') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(json.dumps({'genuine_hybrid_comparison': valid,
                      'engines': {engine: {k:v for k,v in result.items() if k != 'results'}
                                  for engine,result in engines.items()}}, indent=2))
    return 0 if valid else 2


if __name__ == '__main__':
    raise SystemExit(main())
