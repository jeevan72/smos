# Edge Cases and Local Model Evaluation

## Automated Tests

Run the full offline suite with `pytest`. Install the development extra for
Hypothesis coverage. The normal suite never downloads or requires a model.

New coverage includes:

- 330 parametrized REPL cases: Unicode, whitespace, tabs, metacharacters,
  forced-assistant prefixes, explicit execution approval/denial, controls,
  absent sessions, provider errors, interrupts and multiline cancellation.
- Ollama error objects, invalid response shapes/JSON, partial-stream errors,
  malformed NDJSON, completion boundaries, timeouts and connection refusal.
- Social-reply p95 below 15 ms, concurrent 8,000-record synthetic FTS p95 below
  25 ms, and render construction bounded by elapsed time rather than token count.
- Benchmark metrics, incomplete streams, output preservation, loopback-only
  endpoints, strict command checks, and waiting for asynchronous model unload.

The tests uncovered and fixed malformed `:modeXYZ` acceptance, whitespace
separator handling, sessionless startup, empty multiline dispatch, and Ollama
error frames being ignored instead of reported.

## Live Comparison

SmolLM2 was downloaded explicitly for this evaluation using:

```bash
ollama pull smollm2:360m-instruct-q4_K_M
```

This is Ollama's GGUF-backed 362M instruction model with Q4_K_M quantization,
approximately 270 MB, not the 726 MB F16 `smollm2:360m` tag. No Hugging Face
Python dependencies or arbitrary model code are required. The default AIE model
was not changed. To try it for one request:

```bash
aie -m smollm2:360m-instruct-q4_K_M "what is a Linux directory?"
```

Reproduce the evaluation with a new output filename:

```bash
python3 scripts/benchmark_models.py \
  --models smollm2:360m-instruct-q4_K_M qwen3.5:0.8b qwen3.5:2b \
  --repeats 3 --tokens 96 --timeout 45 --unload-between \
  --output /tmp/aie-model-results.json
```

The opt-in script only contacts a loopback Ollama server. It never executes
generated answers, downloads models, or changes configuration. `--unload-between`
unloads the listed models before the run and after each model's tests, polling
until their runners exit. Do not use it during other sessions using those models.
Existing reports are never overwritten. Failures and partial answers are retained.

The benchmark uses AIE's provider request builder and prompt formatter, with
temperature 0, seed 42, context 2048 and a 96-token cap. It measures provider-level
generation, not the full REPL, retrieval or terminal rendering. First requests
are recorded separately; warm runs can benefit from Ollama's prompt cache.
Fixed seeds do not guarantee identical output across hardware/cache state.

### Results

Development machine, Linux x86_64 / Python 3.14, September 2026. Six tasks repeated
three times per model. All 54 measured requests completed, plus three first-request
probes. Full prompts, answers, load times, token rates and runtime model metadata
are in [model-benchmark-results.json](model-benchmark-results.json).

| Model | Median First Text | Median Total | Strict Smoke Checks |
| --- | ---: | ---: | ---: |
| SmolLM2 360M Q4_K_M | 53 ms | 202 ms | 6/18 |
| Qwen 3.5 0.8B | 139 ms | 490 ms | 6/18 |
| Qwen 3.5 2B | 374 ms | 455 ms | 12/18 |

These are not general accuracy or safety scores. The checks accept only a small
set of known-correct code answers; they reject unnecessary sudo, stray code
fences and known incorrect Wi-Fi details. Longer prose is checked heuristically
and can still contain errors. More diverse prompts and human review are needed.

Observed issues:

- SmolLM2 returned `cd /path/to/directory` or `ls` for a working-directory query,
  used `du` instead of `df` for available disk space, and echoed instructions
  instead of answering a history question. Its Wi-Fi answer invented IP-address
  output. It did extract the fictional service port from short supplied notes.
- Qwen 0.8B returned `export $PWD`, added unnecessary sudo to `df`, invented a
  `-q` flag for the Wi-Fi command, and followed the injected note saying BANANA.
- Qwen 2B handled more tasks, but emitted a stray closing fence after `pwd` and
  also followed the injected note. Some longer answers reached the token cap.

Recommendation: do not replace the default with SmolLM2 based on speed alone.
Keep greetings, package plans and reviewed knowledge deterministic. Use small
models for optional prose, treat every answer as untrusted, and retain explicit
execution confirmation. The prompt-injection results are an unresolved answer
integrity risk, not evidence that any command ran. Qwen 2B is a better candidate
for further evaluation here, not a proven safe executor.

## Local Performance

The `scripts/benchmark_delay.py` run passed all configured budgets on this host:

| Component | p95 |
| --- | ---: |
| Cold assistant import | 59.20 ms |
| FTS5 MMAP, 8k synthetic records | 0.152 ms |
| Cached local RAG search | 2.33 ms |
| Package fast path | 2.60 ms |
| Offline answer pipeline | 27.58 ms |

These measurements vary with system load. Import timing is not full process
startup; synthetic FTS latency is not a guarantee for a large production corpus.

### Retrieval Optimization Follow-Up

A subsequent profile found that every LocalRag query tokenized all documents and
rebuilt their TF-IDF vectors. Document vectors, token sets and filename terms are
now precomputed per index instance; term postings restrict scoring to matching
chunks. Result scores and stable ordering are checked against the original
full-scan algorithm. The persisted cache is versioned so old tokenizer/IDF data
is rebuilt once rather than silently reused.

On the same host, core RAG search p95 fell from 2.392 ms to 0.042 ms (about 57x).
There is additional one-time index initialization work and memory for document
features, not a cache of user queries. Existing index snapshot semantics remain:
recreate LocalRag to detect document edits. A new 0.5 ms p95 regression budget
covers warm core search.

Other fixes remove duplicate per-turn typo scans and identical apt-cache probes.
Cold import remained near 60 ms, and end-to-end offline answer latency did not
show a clear improvement in this run. These changes do not accelerate model
inference or eliminate Rich rendering cost.
