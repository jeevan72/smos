# SimpleMode user and evaluation guide

## Finish optional setup from the desktop

For the missing network-dependent components, run this from a normal terminal
on the target desktop with working internet access:

```bash
python3 tools/finish_setup.py --apply --with-llm --output /tmp/smos-setup-recovery
```

Use a new log directory for a repeat run. Without `--apply`, the tool only prints
its plan. The applied plan prepares the checkout venv, installs base and hybrid
dependencies, downloads the embedding model, builds/validates native RAG,
installs Speech Note from an already configured Flathub remote, optionally pulls
the Ollama model, and runs protocol/readiness checks. It uses no sudo and does
not modify desktop preferences or start services. Cargo, Flatpak/Flathub and a
running Ollama service must be available for their corresponding steps. Speech
Note still needs its first-run microphone/model selection in the app.

Every step has a deadline and a separate log; `setup.json` remains false if any
step fails. Missing network access stops before provisioning begins. This does
not certify speech accuracy, human usability, or a booted ISO.

This guide describes the working checkout evaluated on 2026-10-30. Run checkout
commands below from your cloned repository root. Installed launchers require a
completed installation; benchmark success does not establish that a fresh ISO or
desktop installation works. See [the audit](FINAL_YEAR_AUDIT.md) for measured
coverage and remaining checks.

## Start and choose preferences

On an installed system, open **SimpleMode setup**, or run
`simplemode-onboarding`. Use `simplemode-wizard` for terminal setup. Choose an
experience mode (`elder`, `beginner`, `advanced`) and a desktop style (`windows`,
`macos`, `linux`). The GNOME desktop adapter needs a supported graphical session.
Use the Hub (`simplemode-center`) to review applications and settings. Desktop
changes and package installation require confirmation; wait for completion and
read any failure message before trying again.

The Hub also offers native System settings, Network / Wi-Fi, Sound, Bluetooth,
and display controls. On Hyprland/Sway, use the individual controls; the GNOME
Windows/macOS layout presets require a GNOME session. Missing tools are named
in the status message. A settings change is rolled back if saving the profile
fails, and a failed rollback is reported.

The setup scripts create the virtual environment with `--system-site-packages`
so the system-installed `python3-gi` GTK bindings remain available. To repair an
older developer environment without downloading packages:

```bash
python3 -m venv --system-site-packages --without-pip venv
venv/bin/python -c 'import gi; gi.require_version("Gtk", "4.0"); from gi.repository import Gtk'
```

This only exposes already installed system packages; it does not install GTK or
make an inaccessible display usable.

For a checkout without a graphical session, preferences can be saved explicitly:

```bash
venv/bin/python -m onboarding.cli --user-type beginner --desktop-style linux --skip-desktop
```

This writes your profile, and does not demonstrate that a desktop layout was
applied. The profile is `~/.config/simplemode/profile.json`; compatibility mode
information is also written to `~/.simplemode-profile`. Invalid JSON or wrong
field types can make a profile unusable; rerun setup to create a valid profile.
Keep a copy before changing preferences if you need to compare configurations.

## Ask for local help

Open **SimpleMode Hub → Help**, type a question, and press **Enter** or select
**Ask SimpleMode**. A matching offline guide opens one step at a time. Use the
section menu to jump to a topic and **Back**, **Next**, or **Skip step** to move
through it. The window can stay open while you work in another app.

The Wi-Fi walkthrough can detect an active Wi-Fi connection through
NetworkManager. On GNOME, asking **“How do I make text bigger?”** highlights the
Large Text switch in SimpleMode and detects changes from **Settings →
Accessibility → Seeing**. You can undo a Large Text change made through the
walkthrough before you close it. Press **Esc** to close either kind of guide.

The checkout can answer from its local guides without a model or network:

```bash
AIE_PROVIDER=offline ./aie 'How do I connect to Wi-Fi?'
venv/bin/python assistant/assistant.py --knowledge knowledge --provider offline --ask 'How do I connect to Wi-Fi?'
./simplemode-assistant.sh --provider offline
```

`./aie` defaults to Ollama unless `AIE_PROVIDER=offline` is set. Use `aie`, not
`/aie`, after installation. Offline answers return reviewed local guide text;
they do not generate a model explanation or prove that a suggested repair was
performed. A missing relevant guide can produce no useful answer.

For an already provisioned local Ollama model:

```bash
venv/bin/python assistant/assistant.py --knowledge knowledge --provider ollama --ollama-model qwen3.5:0.8b --ask 'How do I connect to Wi-Fi?'
```

Ollama must be installed and the named model available locally. Provision models
separately when network access is available. The audit environment could not
open a loopback socket, so model service availability and inference speed were
not established. A failed socket probe does not prove Ollama is stopped.

Package requests such as `install vlc` enter a separate review/confirmation
path. Review the full proposed action. Unknown, composed, or privileged commands
can be blocked; do not treat a safety classification as permission to run
arbitrary arguments. Local learning is explicit:

```bash
./aie learn 'printer: use the reviewed printer settings guide'
```

Only store guidance you have checked; avoid secrets and personal information.

## Retrieval options

Lexical retrieval is the default and needs no embedding model. Python builds the
index; the optional native Rust builder can be selected with
`SIMPLEMODE_RAG_BACKEND=rust` after provisioning a compatible native extension.
An unavailable explicitly requested Rust backend is an error. The audit measured
a pre-existing native binary; the offline native build could not resolve PyO3.

For optional hybrid retrieval, follow [hybrid provisioning](hybrid-rag.md), then:

```bash
venv/bin/python assistant/assistant.py --knowledge knowledge --provider offline --retrieval hybrid --ask 'Extract words from a photo'
```

Missing Haystack, FastEmbed, or cached weights causes lexical fallback. A working
answer after fallback is not evidence of embedding quality. Inspect
`actual_backend` and `fallback_reason` in comparison results. Leave hybrid mode
disabled until it has been measured on your target machine and questions.

## OCR

```bash
./aie ocr /absolute/path/to/image.png --ocr-lang eng --ocr-psm 6
```

OCR needs the system Tesseract executable and language data. The product uses
`pytesseract` when installed, otherwise the bounded system CLI fallback. The
Python wrapper is optional. The API defaults to a 30-second timeout and rejects
nonpositive or nonfinite timeouts. A language such as `eng+deu` requires both
language packs. Use page mode 6 for one uniform text block; other layouts may
need another supported mode. Missing images, missing executables, timeouts, and
recognition failures are reported as errors. Review recognized text before use.
The audit's clean generated image is a smoke test, not a scan/photo accuracy
study.

## Dictation

The adapters use existing installations and local models; they do not install or
download them. To install the open-source Speech Note GUI from Flathub, first
[set up Flatpak and Flathub](https://flatpak.org/setup/Ubuntu), then run:

```bash
flatpak install flathub net.mkiol.SpeechNote
```

Open Speech Note, select a speech-to-text model and download it in its Models
settings, then select the microphone and language. The initial model download
needs internet access; subsequent recognition uses the local model. See the
[Speech Note project](https://github.com/mkiol/dsnote) for installation and usage.
Check and launch the adapter with:

```bash
venv/bin/python tools/dictation.py doctor
venv/bin/python tools/dictation.py launch
venv/bin/python tools/dictation.py transcribe recording.wav --model /absolute/path/to/ggml-base.bin
```

`doctor` returns exit code 1 if no usable adapter is available; use `doctor --json`
for machine-readable readiness. An installed Flatpak runtime alone does not mean
Speech Note is installed. GUI startup failures are reported instead of claiming
that recognition has started.

On an installed system, `simplemode-dictation launch` and the Hub's dictation
button open the same integration. Their presence does not provision a speech
backend or model.

`launch` opens Speech Note in a graphical session; configure its microphone and
model there and copy recognized text. File transcription uses an existing
`whisper-cli`/`whisper-cpp` executable and requires a nonempty 16 kHz mono 16-bit
PCM WAV and local model. It prints text without typing into another application.
`--language` and `--timeout` configure transcription.

For an already configured nerd-dictation/Vosk installation on X11, run
`venv/bin/python tools/dictation.py begin`, then `end` from another terminal.
The live adapter can type into the focused application; choose the destination
before starting. On Wayland use Speech Note and copy text instead. Contract
tests use mocks; microphone quality and speech accuracy require a real test on
the target system. The [nerd-dictation documentation](https://github.com/ideasman42/nerd-dictation)
explains its Vosk model and audio dependencies. The adapter uses its default X11
typing backend; upstream also offers separately configured Wayland backends.

## Optional MCP client integration

`./simplemode-mcp` starts the local stdio server only when launched. Configure
that executable in a compatible client's MCP settings. It exposes help search,
guide resources, and allow-listed read-only diagnostics; it is not a repair or
package-installation interface. The main Python 3.14 environment lacks the MCP
package. The follow-up provisioned a separate cached Python 3.11 environment and
validated its real stdio protocol; see [follow-up status](FIX_FOLLOWUP_2026-10-30.md). See
[AI integration](ai-integration.md) for setup. Do not add arbitrary command
execution to work around a missing capability.

If MCP dependencies are provisioned in a separate compatible environment, select
it explicitly rather than changing the assistant/GTK interpreter:

```bash
SIMPLEMODE_MCP_PYTHON=/absolute/path/to/mcp-venv/bin/python ./simplemode-mcp
```

This override is also supported by installed and ISO-generated launchers. The
server reports missing or incompatible SDK versions on stderr and leaves stdout
for the MCP protocol. Dependency import success alone does not validate stdio
initialization; run `tests/test_mcp.py` with the selected interpreter.
In this checkout the provisioned compatible interpreter is
`$PWD/.venv-mcp/bin/python`. A sandbox-specific selector workaround is enabled
only when the server detects denied asyncio socket wakeup writes; its diagnostic
goes to stderr.

## Reproduce the audit

Use the existing checkout environment. The runner does not install dependencies
or download models, and intentionally returns a nonzero exit code if a command
fails or is unavailable:

```bash
venv/bin/python tools/audit_runner.py --output tools/benchmarks/my-new-audit
```

The output directory must not exist. `audit.json` records command arguments,
exit codes, timestamps, package versions, source fingerprints, and changes during
the run. Individual logs, test XML, native benchmark JSON, and relevance JSON
retain the evidence. Tests run sequentially with deadlines. The native build
uses a temporary target directory and offline Cargo resolution. The runner
checks shell files individually, includes dictation/tool tests, and never opens
desktop benchmark windows or generates model answers automatically.

For a manually chosen, already installed Ollama model on a host where loopback
access works:

```bash
venv/bin/python vendor/aie/scripts/benchmark_models.py --models qwen3.5:0.8b --repeats 3 --tokens 96 --output /tmp/smos-model-new.json
```

Use a new output path. This is the vendored AIE HTTP provider benchmark, separate
from the product's subprocess provider. It retains answers and timing, uses
heuristic answer checks, and never executes generated text. First request timing
is not guaranteed cold; do not use `--unload-between` during other model sessions.

The live desktop benchmark is a separate opt-in:

```bash
venv/bin/python tools/benchmark_desktop.py --repetitions 7 --output /tmp/smos-desktop-new.json
```

Run it only in the matching Hyprland/Quickshell session with the launcher closed.
It opens test terminals and toggles their floating state. Mapping and dispatcher
times measure IPC/polling, not visible frame presentation. Existing historical
desktop reports are not fresh measurements of this checkout. ISO boot time,
idle OS memory, GPU memory, accessibility, and participant task completion require
separate target-hardware and user studies using [the evaluation plan](evaluation.md).

## Five-minute examiner demonstration

Use a prepared target desktop; do not spend the demonstration installing models.
Record pass/fail and elapsed seconds for each step. This is a demonstration
protocol, not a claim that a participant study has been completed.

| Time | Action | Observable evidence |
| --- | --- | --- |
| 0:00–1:00 | Open Hub, review modes, style, and settings; apply a chosen supported preference with consent. | Controls remain usable, result message is visible, saved preference survives reopening. State honestly when no graphical session is available. |
| 1:00–1:45 | Ask to install a package and decline its confirmation. | No install transaction starts after declining. Do not accept a software change just to demonstrate a prompt. |
| 1:45–2:45 | Run the offline Wi-Fi example above. | Answer references the local guide/source; identify the reviewed source text. No model or network is required for this step. |
| 2:45–3:45 | Run `venv/bin/python tools/audit_runner.py --ocr-worker`. | Generated clean English image is processed by real Tesseract; show expected text, actual text, backend, and timing. Missing Pillow/Tesseract is an unavailable check. |
| 3:45–5:00 | Run `venv/bin/python tools/dictation.py doctor`; show the Hub button or `simplemode-dictation launch` on an installed desktop. | Show installed backends and local model requirement. If absent, show the actionable missing-backend message. Do not claim a transcript or microphone test occurred. |

## Measurements still needed on target hardware

Run the read-only capability and measurement validator from a real desktop:

```bash
venv/bin/python tools/validate_target.py --output /tmp/smos-target-check.json
```

It records actual CPU/memory, boot/GPU probes when available, GTK display access,
dependency imports and Ollama connectivity. A nonzero exit means required probes
are unavailable or failed; consult `missing_required` and individual evidence.
It does not install software, change settings, record audio, or download models.
With prepared local audio and a checked reference, measure dictation explicitly:

```bash
venv/bin/python tools/validate_target.py --require speech --audio recording.wav --model /absolute/path/to/ggml-base.bin --reference transcript.txt --output /tmp/smos-speech-check.json
```

The speech report includes word-error rate and real-time factor from actual
recognition. With no audio/model/reference, speech is marked unmeasured.

Rebuild the optional native extension with bounded, explicit dependency access:

```bash
venv/bin/python tools/build_rag_native.py --offline --timeout 180
```

Offline builds require the locked Cargo/PyO3 dependencies in the local cache.
Successful builds are smoke-tested in a subprocess before replacing the installed
binary and save a source/binary hash manifest. Missing dependencies remain an
error; they do not disable the Python indexer.

Keep hardware, OS image/hash, power mode, display configuration, software/model
versions, input fixtures, and cold/warm state with every result. Use repeated
runs and retain raw samples; report sample count, median, and p95 where useful.

| Measurement | Units and calculation | Required setup / boundary |
| --- | --- | --- |
| Boot | seconds from power-on to usable desktop | Booted target image; external timestamp/video or clearly defined firmware and systemd boundaries; repeated cold boots |
| Idle RAM | MiB resident/system used, named accounting source | Stable desktop after a fixed idle interval; record services, buffers/cache definition, and swap; not benchmark-worker RSS |
| Idle GPU memory | MiB allocated, per GPU and accounting tool | Real GPU/driver; distinguish dedicated and shared memory; unsupported counters are unavailable |
| Dictation WER | `(substitutions + deletions + insertions) / reference words`, percent | Fixed consented audio and manually checked reference; document normalization, language, microphone, noise and model |
| Dictation RTF | processing seconds / audio seconds | Real local ASR model/backend; state whether model loading and live audio capture are included; less than 1 means faster than real time |
| Model TTFT | milliseconds to first generated response token | Real installed model and local service; retain model digest/quantization, prompt, token limits, seed, cold/warm state; distinguish reasoning and visible tokens |
| Model generation | generated tokens/second | Use server token counts and generation duration; exclude load/prompt time only when explicitly stated; include total request latency separately |
| GUI task success | completed tasks / attempted tasks, percent; task time in seconds | Real users and supported desktop; predefined tasks, assistance rules and accessibility conditions; mocked GUI contracts do not count |
