# Final-year technical audit — 2026-10-30

## Status and provenance

This is an evidence record for a changing development checkout, **not a pristine
baseline or a released-ISO certification**. Feature code was not changed by the
benchmark owner. Owned changes are the audit runner, retrieval comparison metric
and its regression tests, raw evidence under `tools/benchmarks/`, and this report
and [user guide](USER_GUIDE.md).

The first interactive test snapshot returned **152 passed, 3 skipped, 1 failed**
in 14.50 seconds. The failure was
`onboarding/test_hub_performance.py::test_duplicate_install_confirmations_start_one_transaction`:
`_finish_install` accessed `self.catalog`, absent in the fixture, at
`onboarding/hub.py:291` at that time. This was reported early to the parent/settings
owner. Later onboarding suites passed. The initial interactive output was not
archived as a log; do not mistake it for the later automated evidence.

The first automated snapshot is preserved at
[`audit-2026-10-30/audit.json`](../tools/benchmarks/audit-2026-10-30/audit.json).
It observed source changes during execution in `assistant/ocr.py`,
`assistant/test_ocr.py`, `install.sh`, `onboarding/hub.py`,
`onboarding/software.py`, `onboarding/test_hub_performance.py`,
`onboarding/test_software.py`, and `tools/audit_runner.py`. Its old OCR dependency
probe incorrectly required optional `pytesseract`; that failure does not describe
the completed system-Tesseract fallback. Preserve these logs as history rather
than relabeling them after changes.

The next snapshot lives at
[`audit-2026-10-30-final/audit.json`](../tools/benchmarks/audit-2026-10-30-final/audit.json).
It includes corrected recall, expanded tooling tests, actual OCR smoke, and
individual shell checks. A completed stable verification after the last launcher-test
integration is recorded below. Source hashes before/after identify
whether the measured source set remained stable; they do not prove stability at
every instant or cover arbitrary machine state.

## Environment and method

Host CPU: Intel Core i5-10300H at nominal 2.50 GHz. Python: checkout venv 3.14.4.
Exact platform, CPU count, package versions, executable, Git HEAD/status, command
arguments, timestamps, exit codes and source SHA-256 values are in each
`audit.json`. Git HEAD alone cannot reproduce this dirty checkout; retain the
working-tree files and matching hashes. No web/GitHub documentation was fetched;
DNS/network access was blocked as reported by the parent. Graphify was absent.

Run from the repository root:

```bash
venv/bin/python tools/audit_runner.py --output tools/benchmarks/new-run
```

The directory must be new. The runner executes suites sequentially, stores logs
and JUnit XML, and gives every subprocess a deadline. Failed or unavailable
commands make the final exit status nonzero; that does not mean passing product
tests failed. Cargo uses `--locked --offline` and a temporary target directory.
No dependency installation, model download, inference, desktop window changes,
or generated-command execution occurs automatically. Each shell is syntax-checked
in its own invocation: `bash -n file1 file2` would only check `file1`.

Retrieval uses a fresh temporary cache root per audit, default lexical selection,
automatic native selection where applicable, and no trained policy environment
override. Each native comparison sample uses a fresh subprocess in seeded
shuffled order (seed 42), three repeats, 30 filename queries and 40 broad queries,
plus an independent process-startup measurement. Corpora are the real local
guides and 100/1,000 generated documents. Filesystem page caches are warm; this
is not a cold boot or model load experiment. The existing script's `original`
case is a saved algorithm implementation, not a clean historical OS baseline.

The new metric worker measures 200 warmed filename searches per backend/corpus,
1,000 intent-route and safety calls, and 20 temporary profile write/read cycles.
Throughput is serial operations divided by summed measured operation time;
fixture creation, indexing and loop overhead are outside that denominator. It
is not concurrent service capacity. p95 uses nearest-rank order statistics in
the new worker; the vendored delay script uses interpolation. Three native
repeats are too few for a reliable tail estimate; use the retained samples and
more repetitions for performance decisions.

## Test results

The first automated run passed 128 assistant tests (1 skipped), 61 onboarding
tests (2 skipped), 8 tooling tests, and 766 vendored AIE tests (1 skipped).
Shell installer preflight/generated-launcher checks, C++ syntax, and the Rust
daemon test build passed. These counts precede the final feature/test additions.

The next venv snapshot passed **130 assistant, 80 onboarding and 21 tooling
tests**, with 3 skips across those suites and 2 passing subtests. The new
launcher-integration suite is also checked separately. Final stable counts and
performance tables appear below.

The parent independently reported a system-Python run of
`python3 -m pytest -q assistant onboarding tools/test_local_improvements.py tools/test_dictation.py`:
**229 passed, 12 skipped, 2 subtests passed**, one GI deprecation warning, 15.94 s.
This is a parent-reported result, not the runner's venv result: system Python
can import GI; no graphical display was available. Venv GTK module-level skips
produce different skip/test counts. Never add these overlapping runs together.

## Coverage and unavailable checks

| Subsystem | Evidence exercised | What the result establishes / limits |
| --- | --- | --- |
| Assistant routing, package review, intent, safety | Python regression suites; route/safety latency worker | Real policy/routing code on synthetic inputs; package actions and model providers are mocked/declined in contract tests, no live install certification |
| Local lexical RAG | Filename oracle, full-scan parity tests, synthetic relevance split | Real CPU search and native indexing; filename correctness differs from semantic answer correctness |
| Native/cache paths | Seven cases, fresh subprocesses, cache state assertions, result digests | Actual pre-existing binary runs and Python parity; binary is hashed, but its source provenance is not established by a fresh build |
| Hybrid retrieval | Mocked stack tests plus lexical/hybrid comparison | Missing Haystack/FastEmbed means lexical fallback; no genuine embedding/model quality result |
| Diagnostics | Real read-only uname/df/os-release; injected slow-runner benchmark | Host fact collection is real; five 40 ms sleeps are a concurrency fixture, not real command timings |
| Profiles, catalogue, software transactions | Validation/rollback/transaction tests; temporary profile persistence timings | Local contracts and file writes; no package manager installation or real desktop rollback test |
| Onboarding, Hub, desktop shortcuts/layout | Unit/worker tests; GTK checks skipped without prerequisites | Mocked widgets/settings do not establish frame rate, compositor responsiveness or accessibility |
| OCR | Mock contracts, system binary capability, three real clean-image runs | Real Tesseract product path on a generated English fixture only; wrapper optional |
| Dictation | Tool tests and generated installed-launcher tests | Mocked backend dispatch, validation and error handling; no microphone, ASR WER/RTF or model run |
| MCP | Import smoke | Missing `mcp` blocks import; no stdio protocol/session measurement |
| Vendored AIE | Separate full test suite and delay script | Covers its session/history, FTS5, safety, providers and local pipeline; distinct from the product subprocess provider |
| Rust daemon / C++ tools | Offline Cargo tests; C++ syntax-only compiler | Compilation/test harness evidence; syntax-only is not linking or runtime/daemon integration |
| Installer | Preflight, generated shell syntax, dictation launcher fixtures | No actual privileged package install, image creation, upgrade or boot |
| Target OS and user study | Not run | Boot, idle RAM/GPU, displayed GUI latency and participant outcomes remain unavailable |

## Findings handed to the parent

| Finding | Ownership/status | Evidence boundary |
| --- | --- | --- |
| Hub `_finish_install` fixture lacked catalogue | Reported early; later onboarding suite passes after owner changes | First interactive failure above; later per-suite logs |
| Broad `nmcli` policy, composed argv precedence | Parent fixed reviewed read operations and blocks composition before confirmation | Parent-reported change; completed safety tests exercise updated code |
| Profile object/type validation | Parent tightened object, contrast, schema and software validation | Parent-reported change; profile tests in onboarding suite |
| OCR deadline and optional wrapper dependency | Parent added finite positive timeout validation and bounded system CLI fallback; default 30 s | OCR contract suite plus actual fixture; absence of wrapper is optional, not failure |
| Package option injection at transaction/catalogue boundary | Parent rejects package arguments beginning with options; 13 parameter regressions added | Parent-reported change; onboarding software suite |
| Retrieval `recall_at_3` was any-hit rate | Benchmark owner corrected unique-document recall and added duplicate/multiple-relevant regression | `tools/benchmarks/test_audit_metrics.py`; comparison labels now truthful |
| Offline native rebuild | Unavailable: Cargo cannot resolve cached `pyo3` | `rust_rag-native.log`; no fresh compilation result or claim binary matches source |
| MCP import | Unavailable: missing package | `mcp_import.log`; no further API compatibility conclusion possible |
| Hybrid comparison exits 2 | Expected degraded-capability signal, not successful hybrid measurement | `quality.json`: `actual_backend=lexical-fallback`, missing Haystack |
| Ollama probe | Sandbox refused socket creation (`Operation not permitted`) | Cannot infer service stopped, model missing, latency or token throughput |

No unresolved product regression has been established by the passing later
suites; unavailable integration checks remain open. The initial audit's
nonzero exit also included a superseded wrapper-only probe. Fresh evidence
must use the corrected product capability check.

## Retrieval correctness interpretation

`training/rag_relevance.json` is manually authored synthetic development data,
not independent expert labels or a participant dataset. Test questions include
24 answerable and 3 unanswerable cases. Top-1 accuracy uses answerable cases;
MRR@3 uses the first relevant result rank; recall@3 counts unique relevant
documents among the first three returned chunks divided by all unique labelled
relevant documents. Duplicate chunks cannot inflate recall. Negative rejection
is reported separately. The initial comparison obtained 22/24 top-1 correct,
23/24 any-hit, MRR 0.93056 and 3/3 negatives rejected; the corrected final recall
must be read from the fresh report rather than carrying forward the old hit-rate
label. Equal lexical/fallback results do not show a hybrid improvement.

There is no measured generated-answer factuality, model safety score, multilingual
quality, broad scan OCR accuracy or speech accuracy. Historical desktop and model
JSON files elsewhere in the checkout are not presented as current measurements.
The user guide contains a five-minute examiner sequence and a target-hardware
measurement table defining boot, RAM/GPU, WER/RTF, TTFT/token throughput and GUI
task-success requirements.

## Completed stable verification and measurements

The completed [stable audit](../tools/benchmarks/audit-2026-10-30-stable/audit.json)
recorded **no source fingerprint changes during execution**. It passed 130 assistant,
80 onboarding, 21 tooling, 3 generated-launcher and 766 vendored AIE Python tests:
**1,000 passed, 4 skipped, plus 4 passing subtests** in the venv. Four Rust daemon
tests, C++ syntax, individual shell syntax, installer preflight, generated-launcher
checks, native retrieval benchmarks, and OCR capability/smoke checks also passed.
The overall audit remains nonzero because offline PyO3 resolution, missing MCP,
and the unavailable genuine hybrid backend remain open integration checks.

| Measurement | Stable result | Scope |
| --- | --- | --- |
| python_100: index / median query / p95 | 42.601 / 0.0296 / 0.0402 ms | 200/200 filename-oracle queries correct |
| rust_100: index / median query / p95 | 31.884 / 0.0296 / 0.0398 ms | 200/200 filename-oracle queries correct |
| python_1000: index / median query / p95 | 421.823 / 0.0300 / 0.0363 ms | 200/200 filename-oracle queries correct |
| rust_1000: index / median query / p95 | 315.709 / 0.0303 / 0.0353 ms | 200/200 filename-oracle queries correct |
| intent_route: median / p95 | 0.0056 / 0.0058 ms | 1000 serial operations |
| safety_gate: median / p95 | 0.0062 / 0.0065 ms | 1000 serial operations |
| profile_write_read: median / p95 | 0.8490 / 1.0036 ms | 20 serial operations |
| Worker peak RSS | 40.24 MiB | Whole worker high-water mark, not OS idle RAM |
| Relevance top-1 / recall@3 / MRR@3 | 91.67% / 95.83% / 0.93056 | 24 synthetic answerable development questions |
| Unanswerable rejection | 3/3 | Small synthetic negative set |
| Real OCR median | 447.13 ms | Three clean generated-image runs; 3/3 exact text matches |

The separate existing 1,000-document performance script measured 404.555 ms
index build, 0.037 ms median retrieval, and 0.073 ms p95 over 100 queries. Its
five injected 40 ms diagnostic tasks completed in 42.987 ms median, demonstrating
concurrency on the injected fixture. These timings differ from the worker because
the inputs and sampling differ; do not select whichever number looks fastest.

Three independent product CLI smoke requests (offline Wi-Fi, display orientation,
and OCR guidance) exited successfully with nonempty output and no stderr.
Single-request wall times including process startup were 650.6, 761.2 and 747.3 ms.
They are smoke observations, not a latency distribution; warmed retrieval timing
is only one small component of the user-visible request.

Settings/UI fixes include graceful startup with unusable profiles, visible launch
errors, refreshed installed-app selection state, invalid-selection handling and
display-panel fallback. Dictation is exposed on Home and Help and dispatched
from a worker; installer and ISO launchers preserve arguments and support rollback.
No full installation, target desktop update, microphone/model provisioning or
booted ISO validation was performed. Upstream URLs identify intended adapters;
network failures prevented current online verification. Graph updates were attempted
but `graphify` was unavailable.
