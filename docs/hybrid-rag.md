# Optional local hybrid RAG

SMOS can combine Haystack's in-memory BM25 and cosine embedding retrievers with
FastEmbed CPU embeddings. Equal-weight reciprocal rank fusion merges passages
while retaining the original source paths. This is an optional integration, not
a claim that a new production backend has already passed model-level evaluation.
Ollama and the existing command/diagnostic policies are unchanged. Qdrant and
Ragas are not installed: this small corpus needs no vector service, and the
comparison tool supports independently reviewed relevance labels directly.

## Install and provision

Use the same Python environment that launches the assistant:

```bash
smos/venv/bin/python -m pip install -r smos/requirements-hybrid.txt
smos/venv/bin/python smos/tools/prepare_hybrid_model.py --download
```

The second command explicitly allows an embedding-model download. The default is
`BAAI/bge-small-en-v1.5`. Normal assistant requests use `local_files_only=True`
and never intentionally download weights or packages. Check provisioning offline
by running the preparation command again without `--download`. Review the chosen
model's license and language/domain coverage for your deployment. The default
English embedding model is not an evaluated multilingual solution.

New installer/setup runs can opt into package installation with
`SMOS_INSTALL_HYBRID=1`. This does not download weights or enable hybrid retrieval.
The optional requirements specify API version ranges, not a validated lockfile.
Select a Python/platform combination supported by FastEmbed's ONNX Runtime wheels;
verify compatibility before including it in an OS image. The development session
used Python 3.14 and could not obtain the optional packages.

## Run

```bash
smos/venv/bin/python smos/assistant/assistant.py \
  --knowledge /home/j/Desktop/smos/smos/knowledge \
  --provider offline --retrieval hybrid \
  --ask 'How do I get editable words from a photo?'
```

For launchers and MCP, set `SIMPLEMODE_RETRIEVAL=hybrid`. The default remains
`lexical`. Omit the CLI flag/unset the environment variable to revert. Existing
`--provider ollama` model explanations remain available with either retriever.

Configuration:

| Variable | Default | Purpose |
| --- | --- | --- |
| `SIMPLEMODE_RETRIEVAL` | `lexical` | Select lexical or hybrid retrieval |
| `SIMPLEMODE_EMBEDDING_MODEL` | `BAAI/bge-small-en-v1.5` | FastEmbed model identifier |
| `SIMPLEMODE_EMBEDDING_CACHE` | `$XDG_CACHE_HOME/simplemode/embedding-models` | Local model cache; defaults under `~/.cache` |
| `SIMPLEMODE_SEMANTIC_THRESHOLD` | `0.45` | Minimum raw cosine score for semantic candidates |

The similarity threshold is an initial configurable value, not a calibrated
answerability guarantee. Evaluate it on representative validation questions and
out-of-domain negatives. Keyword candidates require actual query-token overlap.
The existing learned lexical policy affects only fallback retrieval, not fused
Haystack rankings; its previous results must not be attributed to this backend.

## Resource and failure behavior

The model loads on the first substantive retrieval request, with at most two CPU
threads and embedding batches of 16. Document vectors are cached by model name,
model-cache location and exact chunk text. A changed document changes the cache
key. If replacing model weights in place under the same identifier, delete the
`simplemode/hybrid-vectors` cache to avoid old document embeddings.

This implementation limits hybrid indexing to 2,000 chunks. Larger corpora fall
back to lexical retrieval rather than silently indexing a subset. There is no
background indexer or vector database. Haystack telemetry is disabled by default
before importing Haystack. A first model load/index build can still be slower
than lexical retrieval; do not enable it globally before measuring cold-start and
memory use on your minimum supported hardware.

Missing packages/weights, invalid vectors, storage setup errors and query failures
produce a warning and use the existing lexical retriever. A failed backend is not
repeatedly initialized until its knowledge is reloaded or the process restarts.
Explicitly learned documents trigger reload. Invalid embedding caches are rebuilt;
cache-write failure does not prevent retrieval. `backend` and `fallback_reason`
are exposed so tests/benchmarks can distinguish real hybrid execution from fallback.

## Evaluate before enabling globally

```bash
smos/venv/bin/python smos/tools/compare_retrieval.py \
  --knowledge smos/knowledge \
  --data smos/training/rag_relevance.json \
  --output /tmp/smos-hybrid-comparison.json

SMOS_RUN_HYBRID_INTEGRATION=1 smos/venv/bin/python -m pytest \
  smos/assistant/test_hybrid_rag.py -q
```

The comparison command returns exit code 2 if hybrid retrieval fell back. It
records cold-request time, subsequent request median, top-1 correctness, recall
within three, MRR within three, out-of-domain rejection, source filenames and the
actual backend. The bundled data is a small synthetic development set, not an
independent research benchmark. Bring a larger manually reviewed set before
making quality claims. Ragas/LLM-judge evaluation can be added separately after
local-model availability is established.

In this editing environment the dependency installation attempt failed. Six
mocked contract tests verified fusion, source preservation, lazy startup, vector
cache invalidation, dependency/query failure recovery and offline model settings.
The genuine integration test was skipped because real dependencies/weights were
unavailable. The comparison report explicitly identifies lexical fallback; no
hybrid quality improvement was measured.
