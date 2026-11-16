# SMOS system and workflow check

Captured **2026-10-30T22:09:44.883058+05:30**. All checks were read-only except writing these diagnostic
artifacts and ordinary test/cache files. This is a diagnostic snapshot, **not a
bootable image, filesystem snapshot, or rollback backup**.

## Outcome

**976 automated tests passed; 14 skipped; no test failures.** All six offline CLI
smoke workflows passed. The project passes the checks available here, but overall
interactive desktop and local-model operation cannot be certified from this
restricted execution session.

The highest-priority unresolved finding is the mouse-rendering problem:
Hyprland's configuration still contains `no_hardware_cursors = false`. Its last
256 KiB of readable log contains **1038 cursor blit failures**
and the same number of framebuffer failures. These are counts within a retained
log sample, not a measured error rate. A later check found no additional log
bytes during this diagnostic interval. Actual pointer behaviour and effective
runtime cursor settings could not be inspected through the blocked compositor
socket.

## Automated tests

| Check | Passed | Skipped | Failed | Duration |
| --- | ---: | ---: | ---: | ---: |
| SMOS assistant, onboarding, and tool tests | 153 | 12 | 0 | 17.32 s |
| Standalone AIE suite | 823 | 2 | 0 | 66.21 s |
| Combined automated suites | 976 | 14 | 0 | Separate runs |

Installer preflight, generated-launcher syntax, and installer/setup shell syntax
checks passed. AIE skipped optional Hypothesis coverage and a Hatchling-dependent
build check because those dependencies are absent. SMOS skips include the real
hybrid integration test and unavailable optional integrations. Passing unit tests
and mocked contracts do not establish target-image or real-model compatibility.

## System resources

| Observation | Result |
| --- | --- |
| Total visible RAM | 10.97 GiB |
| Available RAM | 5.50 GiB (50.1%) |
| Allocated swap | 225.2 MiB of 1908 MiB |
| Root filesystem | 105 GiB total; 72 GiB used; 28 GiB available; 72% used |
| Load averages | 2.53 / 2.19 / 2.47 |
| CPU samples after vmstat's first cumulative row | 71–74% idle; 2% I/O wait |
| Swap-in/out in the two one-second samples | Both zero |

Measurements were taken while project tests were running. There was no sustained
memory or CPU saturation evident in these brief samples; this does not rule out
intermittent pressure or graphics-driver latency. Free RAM alone is misleading;
Linux cache is reclaimable, so available RAM is reported instead. Swap allocation
does not by itself mean active thrashing.

## Process snapshot and access limits

The visible `ps` snapshot contains only this execution namespace: `codex`, the
collector's `python3`, and `ps`. This is **not a complete host process list** and
must not be used to identify the desktop's most expensive application. Process
names, PID/PPID and resource counters are captured; argument strings and process
environments are excluded.

- System service health: unverified; `systemctl` cannot access the host system bus.
- Hyprland version, monitor state and live cursor mode: unverified; IPC blocked.
- Ollama model listing and generation: unverified; loopback socket access blocked.
- Desktop screenshot: attempted with `grim`; failed with `failed to create display`.
  No screenshot was captured and no simulated desktop image is included.
- Haystack/FastEmbed/ONNX Runtime: missing, so genuine hybrid retrieval is unverified.
- PyTorch/Transformers/PEFT: missing; base language-model RL training remains unavailable.

## Offline workflow checks

| Workflow | Result | Expected guide found | End-to-end CLI time |
| --- | --- | --- | ---: |
| wifi_help | PASS | wifi.md | 948 ms |
| ocr_help | PASS | ocr.md | 889 ms |
| performance_help | PASS | performance.md | 865 ms |
| display_help | PASS | display.md | 822 ms |
| hybrid_fallback | PASS | wifi.md | 810 ms |
| trained_rag_policy | PASS | performance.md | 903 ms |

These check process exit status and expected source attribution, not the factual
correctness of every generated sentence. The provider was offline, so the checks
do not measure LLM generation. OCR was tested as a help/retrieval workflow, not
actual image recognition. The hybrid case verified lexical fallback, not semantic
embedding inference. Settings help was tested without rotating any display.

## Standalone AIE retrieval evaluation

- Existing retrieval fixtures: 32 cases; all expected retrieval outcomes matched. Warm uncached median 0.198 ms; p95 0.356 ms.
- Existing holdout fixtures: 12 cases; all expected retrieval outcomes matched. Warm uncached median 0.221 ms; p95 0.354 ms.

These are repository fixtures, not newly collected independent user evaluations.
Source-level AIE is distinct from the SMOS Python assistant and its optional
Haystack backend. Their scores are not interchangeable.

## Next actions

1. Apply the prepared mouse workaround from the real desktop terminal, then test
   pointer motion and new compositor errors. It was not applied by this check.
2. Install/provision Haystack, FastEmbed and the local embedding model from an
   environment with package/model access; run the opt-in real integration test
   and quality comparison before enabling hybrid retrieval globally.
3. Validate real Ollama answers and memory/latency on the intended hardware.
4. Repeat desktop/service/process checks in an unrestricted desktop session,
   including settings rollback, real OCR and installer/boot testing in a VM.

## Files

- `system-snapshot.json`: raw bounded system commands, memory counters, cursor
  configuration values, compositor log sample and access errors.
- `test-summary.json`: test suite counts and command scope.
- `workflow-results.json`: smoke-check exit codes, source checks and timings.
- `aie_retrieval*.json`: per-query retrieval results and timings.
- Workflow `.txt` files: captured terminal output, including fallback warnings.

No settings were restored, packages installed, services restarted, generated
commands executed, or application processes killed by this health check.
