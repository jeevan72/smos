# Follow-up fixes and remaining blockers

The changes below follow the original audit. Historical benchmark results in
FINAL_YEAR_AUDIT.md are preserved; these fixes do not turn synthetic development
scores into independent research evidence.

| Area | Fix or observed result |
| --- | --- |
| GTK installation | Installer, ISO and developer setup now expose system-installed PyGObject with `--system-site-packages`. The checkout environment was repaired; GTK4 imports successfully. |
| Settings | Native System settings plus Network/Wi-Fi, Sound, Bluetooth and display actions select tools for the active desktop. Missing tools and early process exits produce actionable errors. GNOME layout presets are not applied to Hyprland. |
| Settings consistency | Failed preference saves attempt desktop rollback; failed worker startup restores controls. Rollback failures remain visible. |
| Dictation | Startup checks detect an immediately failing Speech Note process. `doctor --json` checks adapter/model availability and returns nonzero when no adapter is usable. |
| Native build | Explicit offline mode, bounded build duration, subprocess load/index smoke tests, atomic binary replacement and source/binary manifests for new successful builds. Existing extension passes an isolated load/index smoke. |
| MCP startup and protocol | Supported SDK 2.x API verified from the cached SDK source. A conditional bounded-selector workaround fixes sandbox-denied asyncio wakeup writes. Six cached-environment tests pass, including real stdio initialization, tools/resources/prompts, invalid requests and shutdown. Canonical, installed and ISO launchers accept `SIMPLEMODE_MCP_PYTHON`. |
| Machine measurements | `tools/validate_target.py` records real CPU/memory, boot/GPU capability, GTK4 connection, imports and local model-service availability. Explicit speech fixtures enable WER and real-time-factor measurement. |

## Verification

The combined regression run passed **300 tests**, skipped 15 and passed four
subtests, with one PyGObject deprecation warning (16.71 seconds). Additional
validator/retrieval-metric checks passed 15 tests. Installer preflight, generated
launcher syntax and the three dictation launcher/rollback fixtures passed.
Settings/desktop tests passed independently. Unavailable graphical checks and
SDK protocol tests skipped by the main interpreter must not be counted as successful
integration tests. Separately, all six tests pass using `.venv-mcp/bin/python`;
see [the protocol evidence](diagnostics/mcp-protocol-2026-10-30.log).

See [the current target-readiness evidence](diagnostics/target-readiness-2026-10-30-final.json)
and [the updated user guide](USER_GUIDE.md). Earlier readiness JSON files preserve
intermediate observations; use the final file for the current probe behavior.

## Still blocked

- PyPI and GitHub DNS/network access are unavailable. The attempted hybrid
  dependency installation failed; no Haystack/FastEmbed/model was installed.
- Speech Note, whisper.cpp, nerd-dictation and speech models are absent. A real
  microphone/recognition run requires a provisioned backend and local model.
- GTK4 imports, but this sandbox cannot connect to the advertised desktop.
  Native panels and layout usability remain unverified visually.
- Cargo's offline cache lacks PyO3. No new native binary was built; the existing
  tested binary remains installed, and the Python backend remains available.
- The main Python 3.14 environment lacks compatible cached MCP dependencies.
  A separate Python 3.11 cached-SDK environment is provisioned and protocol-tested.
  Launch from this checkout with
  `SIMPLEMODE_MCP_PYTHON="$PWD/.venv-mcp/bin/python" ./simplemode-mcp`.
  The readiness JSON probes the main interpreter, so its MCP dependency check
  remains unavailable; that does not describe the separate tested environment.
- Local Ollama sockets are denied in this sandbox. Boot timing is unavailable
  and the NVIDIA probe fails; these observations do not establish the host's
  actual model-service or GPU health.
- Independent human-labelled retrieval evaluation, microphone accuracy,
  participant usability and a clean Ubuntu/ISO installation require real inputs
  and target-system runs. No results have been invented for these checks.

Graph query/update were attempted, but `graphify` is not installed.

## Recovery command for network-dependent setup

`tools/finish_setup.py` now provides one explicit, logged provisioning plan for
the remaining optional dependencies/models/native build and subsequent checks.
Eight tests pass, covering plan-only safety, DNS failure, dependency gating,
venv failure, failed readiness, deadlines, offline-mode removal for explicit
downloads and opt-in LLM provisioning. See [the guide](USER_GUIDE.md) for the command.

The real attempted apply run stopped at the network preflight, before any setup
step, because PyPI DNS resolution failed. Its actual result is preserved at
[finish-setup-2026-10-30/setup.json](diagnostics/finish-setup-2026-10-30/setup.json).
The recovery command is prepared and tested; missing packages/models have **not**
been installed by that failed run. Run it from the unrestricted desktop terminal
to perform those steps. No independent evaluation or microphone result is claimed.
