#!/usr/bin/env python3
"""Explicitly provision or check the local hybrid-retrieval embedding model."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from assistant.hybrid_rag import create_embedder, embedding_settings, vector_values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--download', action='store_true', help='Allow FastEmbed to download the configured model')
    args = parser.parse_args()
    try:
        embedder = create_embedder(allow_download=args.download)
        vector = vector_values(next(iter(embedder.query_embed('Linux help'))))
    except Exception as error:
        print(f'Embedding model unavailable: {type(error).__name__}: {error}', file=sys.stderr)
        return 1
    model, cache = embedding_settings()
    print(f'Model ready: {model}\nCache: {cache}\nEmbedding dimensions: {len(vector)}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
