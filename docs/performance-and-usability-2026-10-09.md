# Performance and usability fixes — 2026-10-09

Changes are in the development checkouts; no live desktop settings, installed applications, or OS image were replaced. Existing uncommitted changes were preserved.

## Fixed problems

- The SimpleMode RAG search tokenized and normalized every document on every question. It now builds reusable sparse vectors and a term-to-section index once per session, scoring only matching sections. Tests compare scores, ordering, filename matches, and learned-document priority with the original full scan. Learning rebuilds the index so newly saved lessons remain discoverable.
- Greetings, package plans, and other short actions eagerly loaded the full RAG index. Retrieval now loads on first use, and learning creates its storage only when a lesson is saved.
- Troubleshooting subprocesses ran sequentially. Up to six allow-listed checks now run concurrently with the existing four-second subprocess timeouts. MCP topic requests skip commands whose facts would be discarded, and individual diagnostic failures preserve other results.
- Standalone and bundled AIE spent substantial time loading and rendering Markdown for redirected output. Batch answers now preserve literal text and code lines without constructing terminal panels. Interactive rendering remains available. The existing 85 ms pipeline test passes without changing its threshold.
- Hub desktop settings blocked the GTK event loop. Settings apply in a worker, with GTK updates dispatched to the main thread. Controls are disabled until completion, and duplicate package-install confirmations cannot launch competing transactions.
- Desktop subprocesses could stall indefinitely. They now have five-second timeouts, and detection, application, and rollback report failures.
- Native model clients used indefinite model retention and lacked limits for stalled connections or oversized response lines. They now use a five-minute model retention period, inactivity timeouts, and response-line limits. The Rust daemon limits active clients to four and initial query lines to 64 KiB. The C++ client handles partial sends and broken connections. The fetch helper uses a non-blocking five-millisecond status probe.
- The High Contrast checkbox sent the invalid `prefer-high-contrast` value to GNOME's color-scheme setting. It now uses `org.gnome.desktop.a11y.interface high-contrast`, snapshots its prior value, and restores it during rollback.

## Window usability

- Hub navigation and home tiles wrap as the window narrows. The active page is highlighted.
- Settings, help, software guidance, setup choices, and setup review scroll vertically rather than imposing their content height on the window.
- Setup no longer requires a 720-pixel-wide window. Both apps support a 360-pixel minimum width, with wrapped headings and choice descriptions.
- Header artwork uses an icon-sized image rather than requesting the source artwork's full natural size.
- Settings includes GNOME window arrangement instructions: Super + Left/Right to tile and Alt + F8 followed by arrow keys to resize.

GNOME references: [move and resize windows](https://help.gnome.org/gnome-help/shell-windows-states.html), [tile windows](https://help.gnome.org/gnome-help/shell-windows-tiled.html). Layout behavior follows the [GTK FlowBox documentation](https://docs.gtk.org/gtk4/class.FlowBox.html).

## Measurements

Local synthetic measurements on this development host, using Python 3.14.4. Timing varies with CPU contention and these numbers do not predict whole-OS performance. The initial measurement overlapped baseline test runs.

| Workload | Before | After |
|---|---:|---:|
| Search across 1,000 synthetic documents, median | 321.082 ms | 0.039 ms |
| Same search, p95 across 100 queries | 547.353 ms | 0.078 ms |
| Five diagnostic commands, each simulated at 40 ms | 201.118 ms, one sample | 43.055 ms median across five samples |

Building the optimized 1,000-document index took 953.841 ms in the recorded run. This cost is deferred until the first retrieval and is reused for the session. A separate cold AIE Wi-Fi turn with redirected output measured 51.74 ms total, including 11.8 ms in the answer stage; it excludes constructing the assistant itself.

Reproduce the synthetic measurements from the OS checkout:

```sh
python3 tools/benchmark_performance.py --documents 1000 --queries 100
```

## Validation

- SimpleMode assistant/onboarding suite: **108 passed**. The real GTK test module skips in the isolated environment without PyGObject.
- Real GTK tests run separately in the graphical session: **7 passed**, covering Hub/setup at widths of 360, 640, and 1024 pixels, navigation wrapping, active navigation, and bounded header icon size. Small-window screenshots were inspected.
- Standalone AIE suite: **768 passed, 1 skipped** initially after the fix. Its distribution module was then rerun after provisioning the temporary build dependency: **13 passed**, resolving the skipped build check. Total covered cases: **769**.
- Bundled AIE suite: **766 passed, 1 skipped**, followed by the same **13 passed** distribution checks. Total covered cases: **767**.
- Rust daemon: **4 unit tests passed** for client limits/release, UTF-8 line framing, bounded unterminated input, and JSON control characters.
- Native C++ builds passed with warnings enabled; fetch helper smoke test passed.
- Installer preflight and generated-launcher tests, shell syntax, Python compilation, and Git whitespace checks passed.
- The project code graph was rebuilt using `graphify update .`, with AST extraction only.

## Remaining target validation

No fresh ISO was built or booted. Boot time, desktop idle RAM/CPU, GPU behavior, and real model latency require the target image and hardware. GUI layout was tested with the host's GTK 4.22; the Ubuntu image's GTK/GNOME combination still needs a smoke test. Accessibility and desktop rollback were tested with an injected command runner, without changing the user's current desktop. MCP diagnostic function changes were not validated through an installed MCP SDK/stdio transport. Native network timeout behavior still needs an integration test against a stalled model server; its inactivity timeout is not an overall request deadline.
