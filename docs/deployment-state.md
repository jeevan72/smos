# SimpleMode Development and Deployment State

**Purpose:** This is the persistent handoff file for development and later deployment work. Update the **Current state**, **Active development next**, **Next action**, **Validation**, and **Change log** sections after every meaningful action. A future Codex task should read this file first and continue from the first unchecked action.

**Last updated:** 2026-10-30 (Asia/Kolkata)

## Current state

- **2026-10-30 read-only health check:** 153 SMOS tests and 823 standalone AIE tests passed (976 total); 14 skipped. Six offline CLI workflows and installer/shell checks passed. Existing AIE retrieval fixtures matched all 32 primary and 12 holdout cases. See [the current report](diagnostics/2026-10-30_220944_IST/REPORT.md) and its raw snapshot/bundle.
- **Current unresolved checks:** Hyprland configuration still enables hardware cursors; the sampled recent log contains cursor-blit/framebuffer failures. Runtime cursor state, complete host processes, service health, live Ollama generation and a desktop screenshot could not be verified from this restricted session. Optional Haystack/FastEmbed and language-model training packages are absent. Lexical fallback works; genuine hybrid retrieval is not yet evaluated. No desktop settings were changed by the health check.
- The dated entries below retain earlier development history; they do not establish current end-to-end desktop/model verification.

- AIE guide retrieval is improved in the standalone source and installed `/home/j/aie` checkout. Across 40 supported evaluation questions, first-guide accuracy increased from 28/40 to 40/40; four unrelated questions are rejected. Full suite: 829 passed. See `../../aie/docs/retrieval-quality-2026-10-09.md`; originals are saved in `/home/j/Desktop/smos/aie-rag-backup-2026-10-09.zip`.

- AIE terminal design is updated in the standalone source and installed `/home/j/aie` checkout: compact startup, grouped help, 100-column answers, code preservation and explicit `:run` confirmation. Clipboard controls remain available. Installed-file backups: `/home/j/Desktop/smos/aie-terminal-backup-2026-10-09`. See `../../aie/docs/terminal-design-2026-10-09.md`.

- Current development checkout: `/home/j/Desktop/smos/smos`; standalone assistant: `/home/j/Desktop/smos/aie`.
- Live Hyprland responsiveness changes are active: Rust Alacritty for Super+Enter (3404 → 434 ms median), Yaru GTK icons, shorter Quickshell transitions (828 → 436 ms), direct adjacent-window swapping, and accessibility-socket/cache repairs. See [installed desktop results and rollback](desktop-startup-2026-10-09.md). The source GNOME ISO was not installed or rebuilt.
- Super+S shortcut help and Super+D app-center toggling are implemented in the GNOME project and active on the owner's Hyprland desktop. Window arrangement and shortcut conflicts were corrected. See [shortcut changes and validation](keyboard-shortcuts-2026-10-09.md); 129 OS Python checks and 11 real GTK checks passed.
- Product base: **Ubuntu-based** SimpleMode OS. It is not currently an Arch-based distribution.
- Implementation tests: **127 Python checks passed**, plus **2 Rust indexer unit tests**. The earlier **7 real GTK layout checks** passed at 360, 640, and 1024 pixels; UI code did not change during the Rust work. Standalone and bundled AIE suites passed after fixing redirected rendering latency; package build checks also passed.
- Retrieval, diagnostic concurrency, native resource limits, responsive windows, asynchronous Hub settings, and GNOME high contrast were corrected. See [the validation report](performance-and-usability-2026-10-09.md) for measurements and remaining limits.
- Optional Rust knowledge indexing, compact Python term counts, and a validated shared index cache are implemented. Seven-repeat measurements show Rust builds 1.81× faster than optimized Python at 1,000 documents and 1.69× at 10,000, with higher peak memory. Small libraries stay on Python; cached loads avoid native imports. See [the Rust comparison](rust-index-performance-2026-10-09.md) for full time/memory figures and build instructions.
- Code graph: rebuilt with AST-only `graphify update .` at the workspace root.
- Current testing used a Linux graphical development host. The following WSL/Ollama/VM notes are historical deployment notes from the earlier Windows session.
- New Ubuntu WSL distribution: downloaded and registered as `Ubuntu`, but its first launch is stalled.
- Existing `kali-linux` WSL distribution: broken; its virtual disk is missing. Do not delete it unless the owner explicitly approves.
- WSL Service: started and configured as Automatic.
- Ollama: not installed. Its first `winget` installer attempt stalled and was cancelled; no package was registered.
- VM runtimes: QEMU, VirtualBox, and Docker are not installed.

## Implemented milestone

- `onboarding/hub.py`: GTK SimpleMode Hub with Home, Applications, Settings, and Help areas.
- `assistant/intents.py`: dependency-free TF-IDF intent classifier.
- `assistant/safety.py`: shared allow/confirm/block command policy.
- `assistant/providers.py`: reviewed offline answer provider and opt-in local Ollama provider.
- `docs/evaluation.md`: beginner-focused usability and technical evaluation protocol.
- `docs/future-arch.md`: scoped future Arch/`archiso` port plan.
- `onboarding/software.py`: fixed-argument APT and Pacman transaction backends; the current Ubuntu catalogue remains APT-only.
- `onboarding/catalog-arch.toml`: a separate reviewed Pacman catalogue, selected only with `simplemode-center --backend pacman`.

## Active development next

1. ✅ Add a local evaluation-results format and CLI exporter for the measures in `docs/evaluation.md`.
2. ✅ Add richer Hub desktop previews and a high-contrast accessibility control.
3. ✅ Create the `archiso` build profile; keep AUR unavailable by default.
4. 🔄 Boot-test the `archiso` profile on a fresh Arch VM.

## Next action — target OS validation

Before target-image validation: verify the mouse workaround in the actual desktop session, provision the optional hybrid packages/model, and run the real integration test. Do not interpret source tests or lexical fallback as successful live model/desktop validation.

1. Build the Ubuntu/Cubic image from the updated checkout and boot it in a fresh VM.
2. Measure boot time, idle RAM/CPU, native model responsiveness, and Settings/Hub startup on the target image.
3. Repeat resizing, high-contrast, settings rollback, and software-install flows on the image's GTK/GNOME versions.
4. Validate MCP stdio integration with its installed SDK and native client timeouts against a stalled test server.
5. Validate Super+S/D after GNOME onboarding and background login startup, keyboard tiling, and settings rollback on the target Ubuntu image.

The SimpleMode source changes have not been installed over the user's running desktop. Separately authorized Hyprland shortcut, terminal and launcher configuration changes are active, with backups recorded in the shortcut and installed-desktop performance reports.

## Historical follow-up — after a Windows restart

1. Confirm WSL is healthy:

   ```powershell
   Get-Service WSLService
   wsl --list --verbose
   wsl --distribution Ubuntu --user root -- sh -lc 'cat /etc/os-release; uname -sr; id'
   ```

2. If `Ubuntu` is still `Installing` or does not accept commands, stop only its incomplete instance and retry its installation. Do **not** delete `kali-linux`.

   ```powershell
   wsl --shutdown
   wsl --install --distribution Ubuntu
   ```

   Complete Ubuntu's first-run username/password setup in an interactive Windows terminal. Record the username below once created.

3. Install Ollama only after WSL is usable:

   ```powershell
   winget install --id Ollama.Ollama --exact --accept-package-agreements --accept-source-agreements
   ollama --version
   ```

4. Pull a small local model only after Ollama itself works. `qwen2.5:3b` is the first candidate; stop if the target device does not have enough RAM or storage.

   ```powershell
   ollama pull qwen2.5:3b
   ollama run qwen2.5:3b "Reply with exactly: SimpleMode local model ready"
   ```

5. Run the project tests from Windows before target deployment:

   ```powershell
   Set-Location E:\smos\smos
   python -m pytest assistant onboarding
   python -m compileall -q assistant onboarding
   git diff --check
   ```

## Ubuntu target validation

Run these only inside an Ubuntu graphical test environment after the project is installed:

1. Launch `simplemode-center`; verify Home, Applications, Settings, and Help.
2. In Settings, apply Elder, Beginner, and Advanced modes and each desktop layout. Confirm the profile is saved and the desktop adapter reports success.
3. In Applications, select one safe optional package and verify the Polkit confirmation and APT transaction.
4. Run `simplemode-assistant`; test Wi-Fi, printer, files, permissions, software, and updates questions while offline.
5. Verify terminal interception with `instal vlc`, `rebot`, and `updat`. Confirm that software-changing and system-changing actions require explicit confirmation.
6. When Ollama is installed, run:

   ```sh
   simplemode-assistant --provider ollama --ollama-model qwen2.5:3b
   ```

   Verify that responses remain grounded in local knowledge and that Ollama is never selected unless explicitly requested.

## ISO build and user evaluation

- Follow `debian/cubic-config.md` for the current Ubuntu/Cubic image build.
- Boot the generated ISO in a VM before using physical hardware.
- Follow `docs/evaluation.md` for the 5–10 participant study.
- Record boot time, idle memory, Hub startup, local retrieval latency, optional Ollama latency, task completion rate, errors, and user confidence.

## Future Arch port

The Arch profile is now a build scaffold, but it must not be treated as a release until the Ubuntu validation above passes and the generated image boots on a fresh Arch VM. Never reuse the APT installer as an Arch installer.

## Deployment log

| Date | Action | Result | Next step |
|---|---|---|---|
| 2026-10-09 | Restored the owner's original Fuzzel app menu on Super+D after clarification. | Original menu open/close helper preserves existing appearance and separate dmenu dialogs; Super+Tab remains the workspace overview. | Continue target Ubuntu/GNOME image validation. |
| 2026-10-09 | Corrected the live Hyprland Super+D mapping that initially opened the Super+Tab overview. | Dedicated applications-only launcher mode; separate workspace overview action; configuration backups retained. | Continue target Ubuntu/GNOME image validation. |
| 2026-10-09 | Measured and fixed installed desktop app opening/arrangement: user-local Rust terminal, faster icon theme, shorter launcher transitions, direct tile swaps, and broken accessibility socket. | Seven-repeat terminal mapping 3404 → 434 ms; launcher settlement 828 → 436 ms. Visible resize/swap checks, terminal definitions, config reload and 15-file rollback check passed. | Collect input-to-display tiling timing and repeat other-app/ISO measurements; see the live performance report. |
| 2026-10-09 | Added Super+S shortcut help, Super+D app-center toggling, persistent Hub actions, GNOME repeat/tiling defaults, and live Hyprland fixes. | 129 OS Python checks, 11 GTK checks, remote action/CLI checks, installer checks, and live 73-binding help validation passed. Warm desktop actions measured 61.9 ms median on the development host. | Boot-test GNOME shortcuts, background startup, and desktop rollback in the Ubuntu image. |
| 2026-10-09 | Added optional Rust index construction, compact Python counting, a validated persistent cache, and optional native installer builds. | 127 Python and 2 native indexer unit checks passed; release build, install-directory import, installer checks, and seven-repeat measurements with exact result parity passed. | Build the native extension inside the target Ubuntu image and boot-test; monitor memory with large knowledge packs. |
| 2026-10-09 | Fixed reproduced retrieval/rendering bottlenecks, sequential diagnostics, Hub UI blocking, native resource limits, high contrast, and narrow-window layouts. | 108 OS Python checks and 7 GTK checks passed; both assistant suites, native builds/tests, installer checks, and graph refresh passed. | Build and boot-test the updated Ubuntu image; measure hardware performance and native/MCP integration. |
| 2026-08-10 | Implemented Hub, TF-IDF classifier, safety policy, optional local provider, and evaluation/Arch documentation. | 33 focused tests passed. | Restart Windows and complete Ubuntu WSL setup. |
| 2026-08-10 | Started WSL Service and requested Ubuntu installation. | Ubuntu registered but first launch stalled. | Restart Windows, verify Ubuntu with the command above. |
| 2026-08-10 | Requested Ollama installation through winget. | Installer stalled; cancelled; Ollama not installed. | Retry only after Windows restart and healthy WSL verification. |
| 2026-08-10 | Added fixed-argument APT/Pacman package-backend abstraction. | 35 focused tests passed; Ubuntu catalogue behavior is unchanged. | Add a separate reviewed Arch catalogue and Hub decision tests. |
| 2026-08-10 | Added the separate Arch catalogue and explicit Hub Pacman selection. | 37 focused tests passed; APT remains the default. | Add Hub decision tests and an evaluation-results exporter. |
| 2026-08-10 | Extracted GUI-free Hub package-selection and settings decisions with targeted tests. | 45 focused tests passed; Hub behavior is unchanged and does not require GTK for decision coverage. | Add an evaluation-results exporter. |
| 2026-09-02 | Added Hub desktop layout previews, persistent high-contrast mode, and the no-AUR Archiso profile scaffold. | 47 Python tests passed; launcher and installer checks passed. Archiso boot validation remains pending. | Build on an Arch host and boot-test the generated ISO. |
| 2026-09-02 | Added Linutil/toolbox assistant and interceptor integration plus Arch image launchers and payload staging. | 50 Python tests passed; all local shell checks passed. | Build on an Arch host and boot-test the generated ISO. |

### 2026-10-09 — AIE terminal design

- Updated standalone and installed terminal screens; preserved installed clipboard controls and added confirmation to `:run`.
- Validation: 776 standalone tests passed; installed help, cancellation and copy state checked.
- Saved preview assets and persistent installed-file backups; refreshed the workspace code graph.

### 2026-10-09 — AIE retrieval quality

- Added section-aware chunks, conservative word variants, BM25/cosine ranking, stronger evidence coverage and bounded query caching.
- Short natural questions now consult retrieval; installed terminal and clipboard features are retained.
- Validated 829 tests, isolated latency checks, both query sets, and installed offline requests. Recorded before/after reports and refreshed the workspace graph.

### 2026-10-30 — System and process diagnostic snapshot

- Ran both source test suites, six offline CLI workflow checks, retrieval fixtures, and shell/installer checks; saved bounded raw observations and a verified diagnostic ZIP.
- RAM/load sampling showed no sustained saturation during the brief interval. Process visibility is namespace-restricted. This is a diagnostic snapshot, not a bootable/rollback backup.
- Screenshot capture and desktop/service/model IPC checks were blocked; mouse configuration and retained cursor error logs still require desktop-session verification. Graphify is unavailable in the session.
