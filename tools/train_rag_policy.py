#!/usr/bin/env python3
"""Train an offline contextual-bandit reranker; evaluate before enabling."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import random
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from assistant.rag import LocalRag
from assistant.rag_policy import VERSION, RagPolicy, features, probabilities


def validate(data):
    seen = set()
    for split in ('train', 'validation', 'test'):
        cases = data[split]
        if not isinstance(cases, list) or not cases:
            raise ValueError(f'{split} must contain cases')
        for case in cases:
            query, relevant = case['query'], case['relevant']
            if not isinstance(query, str) or not query.strip() or len(query) > 1000:
                raise ValueError('Invalid query')
            key = ' '.join(query.casefold().split())
            if key in seen:
                raise ValueError('Repeated question across dataset splits')
            seen.add(key)
            if not isinstance(relevant, list) or not all(isinstance(x, str) and Path(x).name == x for x in relevant):
                raise ValueError('Expected document filenames, or [] for an unanswerable query')


def prepare(index, cases, *, training_negatives=False):
    rows = []
    for case in cases:
        chunks = index.search(case['query'], limit=12)
        if training_negatives:
            # Present negatives from the local corpus so easy lexical matches
            # also produce a learning signal. Never use relevance labels here.
            seen = {(chunk.source, chunk.content) for chunk in chunks}
            extras = tuple(chunk for chunk in index._chunks
                           if (chunk.source, chunk.content) not in seen)
            chunks = (chunks + extras)[:64]
        rows.append(({**case, '_corpus': index._chunks}, chunks))
    return rows


def evaluate(rows, policy=None):
    results = []
    times = []
    for case, candidates in rows:
        start = time.perf_counter()
        chunks = policy.rerank(case['query'], candidates, corpus=case.get('_corpus', ())) if policy else candidates
        times.append((time.perf_counter() - start) * 1000)
        docs = [Path(chunk.source).name for chunk in chunks]
        expected = case['relevant']
        rank = next((i + 1 for i, doc in enumerate(docs) if doc in expected), None)
        results.append({'query': case['query'], 'relevant': expected, 'results': docs[:3],
                        'top1': docs[0] in expected if docs and expected else not docs and not expected,
                        'recall3': bool(set(docs[:3]) & set(expected)) if expected else not docs,
                        'rr': 1 / rank if rank else 0.0})
    positive = [r for r in results if r['relevant']]
    negative = [r for r in results if not r['relevant']]
    return {'top1_accuracy': sum(r['top1'] for r in positive) / len(positive),
            'recall_at_3': sum(r['recall3'] for r in positive) / len(positive),
            'mrr': sum(r['rr'] for r in positive) / len(positive),
            'negative_rejection': sum(r['top1'] for r in negative) / len(negative) if negative else None,
            'mean_rerank_ms': sum(times) / len(times), 'cases': len(results), 'results': results}


def learn(rows, validation, seed=42, epochs=200):
    rng = random.Random(seed)
    weights = {'lexical_score': 4.0}
    best = dict(weights)
    best_dev = evaluate(validation)['top1_accuracy']
    eligible = []
    skipped = []
    for case, chunks in rows:
        rewards = [float(Path(c.source).name in case['relevant']) for c in chunks]
        if not rewards or not any(rewards) or all(rewards):
            skipped.append(case['query'])
            continue
        eligible.append((case, [features(case['query'], c) for c in chunks], rewards))
    if not eligible:
        raise ValueError('No training queries have both relevant and irrelevant retrieved candidates')
    baselines = {}
    updates = 0
    sampled_rewards = []
    for epoch in range(epochs):
        rng.shuffle(eligible)
        for case, vectors, rewards in eligible:
            probs = probabilities(weights, vectors)
            chosen = rng.choices(range(len(probs)), weights=probs, k=1)[0]
            reward = rewards[chosen]
            baseline = baselines.get(case['query'], 0.5)
            advantage = reward - baseline
            baselines[case['query']] = .9 * baseline + .1 * reward
            keys = set().union(*(v.keys() for v in vectors))
            for key in keys:
                expected = sum(p * vector.get(key, 0.0) for p, vector in zip(probs, vectors))
                gradient = advantage * (vectors[chosen].get(key, 0.0) - expected)
                prior = 4.0 if key == 'lexical_score' else 0.0
                weights[key] = max(-20.0, min(20.0, weights.get(key, 0.0) + .12 * gradient
                                            - .00001 * (weights.get(key, 0.0) - prior)))
            sampled_rewards.append(reward)
            updates += 1
        if (epoch + 1) % 10 == 0:
            metric = evaluate(validation, RagPolicy(weights))['top1_accuracy']
            if metric > best_dev:
                best_dev, best = metric, dict(weights)
    return best, {'seed': seed, 'epochs': epochs, 'policy_updates': updates,
                  'learnable_queries': len(eligible), 'skipped_training_queries': skipped,
                  'mean_sampled_reward': sum(sampled_rewards) / len(sampled_rewards),
                  'selected_validation_top1': best_dev}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--knowledge', type=Path, required=True)
    parser.add_argument('--data', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--epochs', type=int, default=200)
    parser.add_argument('--seed', type=int, default=42)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Use a fresh output directory; previous experiments are preserved.')
    if not 1 <= args.epochs <= 10000:
        parser.error('epochs must be 1..10000')
    data = json.loads(args.data.read_text())
    validate(data)
    index = LocalRag([args.knowledge], backend='python', cache_path=False)
    index.policy = None
    names = {p.name for p, *_ in index._sources}
    if any(doc not in names for split in ('train', 'validation', 'test') for c in data[split] for doc in c['relevant']):
        parser.error('A relevance label refers to a document outside the corpus.')
    train = prepare(index, data['train'], training_negatives=True)
    validation = prepare(index, data['validation'])
    weights, training = learn(train, validation, args.seed, args.epochs)
    policy = RagPolicy(weights)
    # The test split is used only after checkpoint selection is complete.
    test = prepare(index, data['test'])
    baseline = evaluate(test)
    trained = evaluate(test, policy)
    dev_baseline, dev_trained = evaluate(validation), evaluate(validation, policy)
    accepted = (dev_trained['top1_accuracy'] > dev_baseline['top1_accuracy']
                and trained['top1_accuracy'] > baseline['top1_accuracy']
                and trained['recall_at_3'] >= baseline['recall_at_3']
                and trained['negative_rejection'] == baseline['negative_rejection'])
    args.output.mkdir(parents=True)
    artifact = {'version': VERSION, 'algorithm': 'contextual-bandit REINFORCE', 'weights': weights,
                'dataset_sha256': hashlib.sha256(args.data.read_bytes()).hexdigest(),
                'provenance': data.get('provenance'), 'training': training,
                'passed_small_evaluation': accepted, 'llm_weights_changed': False}
    (args.output / 'policy.json').write_text(json.dumps(artifact, indent=2) + '\n')
    report = {'training': training, 'provenance': data.get('provenance'),
              'validation': {'baseline': dev_baseline, 'trained': dev_trained},
              'test': {'baseline': baseline, 'trained': trained},
              'passed_small_evaluation': accepted, 'automatically_enabled': False}
    (args.output / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({'training': training, 'test_baseline': {k:v for k,v in baseline.items() if k != 'results'},
                      'test_trained': {k:v for k,v in trained.items() if k != 'results'},
                      'passed_small_evaluation': accepted}, indent=2))


if __name__ == '__main__':
    main()
