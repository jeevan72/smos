# Rust knowledge indexing: implementation and measured comparison

## Implementation

The SimpleMode assistant now caches its complete lexical search index. Python
tokenizes each document once, retains compact term counts instead of all repeated
tokens, and reuses filename tokens across sections. The optional PyO3 extension
builds tokens, IDF weights, normalized document vectors, and postings in Rust in
one call. The Rust calculation releases Python's interpreter lock. Python still
reads/chunks documents, applies Unicode casefold, and performs search scoring,
rounding, cutoff filtering, and stable ordering.

`LocalRag` selects the native builder automatically on a cache miss when source
documents total at least 256 KiB and the extension is available. This threshold
is a conservative heuristic, not an experimentally determined crossover point.
Smaller libraries use Python because the current ten-guide library showed little
native benefit. Automatic cache hits do not import the native module. Explicit
`SIMPLEMODE_RAG_BACKEND=python` or `rust` overrides builder selection; explicit Rust
reports an error if the extension is unavailable, while automatic selection
falls back to Python.

Both builders share the same cache format. Cache validation includes resolved
source paths, file sizes, nanosecond modification/change times, chunk size,
Unicode version, and index-format version. Adding, deleting, editing, or learning
a document invalidates the cache. Invalid/incompatible caches rebuild. Cache
files are written atomically with private permissions and limited to 64 MiB;
storage failures and incomplete document reads do not prevent retrieval.
Default location: `$XDG_CACHE_HOME/simplemode/rag/`, or
`~/.cache/simplemode/rag/`.

## Method

Measurements use the development host's Intel Core i5-10300H, Linux x86_64,
Python 3.14.4, and an optimized release build of the Rust extension. The frozen
pre-change reference is `tools/benchmarks/rag_before_native.py`; it includes the
earlier search optimization and has no persistent cache.

Each of seven repetitions launches a fresh process. Variants run sequentially
in a seeded shuffled order, without test/build jobs running concurrently.
Filesystem pages are warm; these are not cold-disk measurements. All variants
see exactly the same files. Samples include the ten actual OS guides plus
synthetic libraries of 1,000 and 10,000 documents. Synthetic documents repeat
about 200 words of configuration text with a unique device identifier; they
represent a controlled scaling workload, not a diverse real-world corpus.

Index timings include file discovery, document reads/chunking, normalization,
feature construction or restoration, and native import when needed. Cache-miss
variants additionally include validation and writing the new cache. Separate
startup samples measure launching/importing/indexing/exiting the benchmark
process, without query work. Peak RSS is measured before search. Every sample
runs 200 specific-name queries and 40 broader queries and hashes returned
paths, content, scores, and order to verify parity.

All raw samples, ranges, p95 values, source/library hashes, and hardware details
are in [the benchmark data](benchmarks/rust-index-2026-10-09.json).

## Results

Median index times in milliseconds. Uncached builds exclude writing a new cache;
the cached reload column uses the shared Python loader, also used by automatic
selection on cache hits.

| Corpus | Original Python build | Optimized Python build | Rust build | Cached reload |
|---|---:|---:|---:|---:|
| Actual 10 OS guides | 16.14 | 13.02 | 11.38 | 11.06 |
| 1,000 synthetic documents | 930.58 | 655.38 | 362.57 | 251.72 |
| 10,000 synthetic documents | 7,037.33 | 5,284.42 | 3,124.56 | 1,884.76 |

Rust builds were **1.81× faster than optimized Python at 1,000 documents** and
**1.69× at 10,000**; relative to the original code, these were 2.57× and 2.25×.
Caching independently reduces reload time by about 3.7× versus the original
rebuild at both larger sizes. The actual small library saves only about 1.6 ms
by choosing Rust over optimized Python. Its process-startup ranges overlap
substantially, so there is no reliable claim of a noticeable launch improvement.

Writing the cache adds work on first use or after document changes:

| Corpus | Python build + cache write | Rust build + cache write | Cache size |
|---|---:|---:|---:|
| Actual guides | 25.69 ms | 22.55 ms | 0.07 MiB |
| 1,000 documents | 898.92 ms | 698.18 ms | 2.32 MiB |
| 10,000 documents | 8,139.35 ms | 5,714.64 ms | 23.38 MiB |

This is a time/memory tradeoff, rather than a RAM reduction. Peak process RSS
before search:

| Corpus | Original build | Optimized Python build | Rust build | Python + cache write | Rust + cache write | Cached reload |
|---|---:|---:|---:|---:|---:|---:|
| Actual guides | 23.18 MiB | 23.02 MiB | 23.87 MiB | 23.38 MiB | 24.29 MiB | 23.14 MiB |
| 1,000 documents | 27.35 MiB | 27.45 MiB | 33.35 MiB | 34.01 MiB | 39.84 MiB | 31.84 MiB |
| 10,000 documents | 71.05 MiB | 71.86 MiB | 123.37 MiB | 126.01 MiB | 178.40 MiB | 116.25 MiB |

The native boundary copies normalized text and returns Python feature objects;
JSON cache writes/restoration also allocate temporary representations. The Python
optimization initially retained every token and increased memory; using compact
counts removed that regression before this final comparison. For memory-sensitive
deployments, select `backend="python", cache_path=False`; a future binary/native
cache could reduce serialization and conversion overhead, but is not implemented.

At 10,000 documents, the median benchmark-process startup was 7.08 s for the
original code, 5.47 s for optimized Python without caching, 4.25 s for uncached
Rust, 5.97 s for Rust including writing a new cache, and 2.29 s for a shared cache
hit. These are independent samples, so their medians cannot be subtracted to
calculate exact import overhead. They are not measurements of the complete
assistant CLI, desktop login, or OS boot.

All backend/sample result hashes matched within each corpus. Search remains
essentially unchanged: at 1,000 documents, median specific-query times were
0.044 ms originally, 0.043 ms for optimized Python, and 0.045 ms after a Rust
build; broader queries were about 3.7–3.8 ms. This Rust change accelerates index
construction, not the Python query scorer.

## Build and reproduce

The build requires Rust 1.83+ and Python 3.12+. The compiled extension is about
618 KiB on this host. Rust is only needed to build it, and the normal Python
runtime does not require a compiler. Build against the target OS when packaging
an image; this host build has not been boot-tested in Ubuntu.

From the OS checkout, using the assistant's Python environment:

```sh
python tools/build_rag_native.py
python tools/benchmark_rag_native.py --documents 1000 10000 --repeats 7 --queries 200 --output docs/benchmarks/rust-index-2026-10-09.json
```

The builder uses the checked-in Cargo lockfile and copies an ABI3 extension into
`assistant/`. Compiled libraries and Cargo targets remain ignored build outputs.
The source, lockfile, and build helper are included in the project.
Install/setup/image scripts support `SMOS_BUILD_RAG_NATIVE=1` when the build
environment already has Rust; native build failures retain Python retrieval.
The option is off by default so standard installs do not add a compiler.

For controlled experiments:

```python
from assistant.rag import LocalRag

index = LocalRag(["knowledge"], backend="rust", cache_path=False)
```

The Python/Rust cache format is shared, so switching the selected builder does
not force a rebuild. Disable caching or remove the relevant cache when measuring
construction.

## Validation and limits

- Assistant/onboarding suite: **127 passed, 1 skipped**. The skipped module
  requires GTK bindings absent from the isolated Python environment; no UI code
  changed in this Rust work.
- Native crate: **2 Rust unit tests passed**.
- Generated Unicode/repeated-token/filename/learned-document corpora matched
  original full-scan scores and stable ordering across both builders.
- Cache hit, cross-backend reuse, edit/add/delete/learning invalidation,
  same-size edits with restored mtime, corrupt cache, unwritable storage,
  concurrent source edits during construction, transient read failure, and
  missing-native fallback checks passed.
- Release build, copying/importing the extension from an installation directory,
  an offline assistant CLI answer using the Rust builder,
  installer preflight/launcher checks, Python compilation, shell syntax, and
  whitespace checks passed.

This improves assistant indexing. It does not measure OS boot, GTK window
resizing, GPU/model inference, or total assistant interaction latency. Search
still uses the existing Python scorer; query performance is not expected to
improve materially from this module.

Binding reference: [PyO3 user guide](https://pyo3.rs/v0.29.3/).
