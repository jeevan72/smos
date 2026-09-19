# SimpleMode Development and Deployment State

**Purpose:** This is the persistent handoff file for development and later deployment work. Update the **Current state**, **Active development next**, **Next action**, **Validation**, and **Change log** sections after every meaningful action. A future Codex task should read this file first and continue from the first unchecked action.

**Last updated:** 2026-09-02 (Asia/Kolkata)

## Current state

- Repository: `E:\smos\smos`
- Product base: **Ubuntu-based** SimpleMode OS. It is not currently an Arch-based distribution.
- Implementation tests: `python -m pytest assistant onboarding` passed: **50 passed**.
- Code graph: refreshed successfully after the SimpleMode hub and assistant changes.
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

## Next action — after a Windows restart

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
| 2026-08-10 | Implemented Hub, TF-IDF classifier, safety policy, optional local provider, and evaluation/Arch documentation. | 33 focused tests passed. | Restart Windows and complete Ubuntu WSL setup. |
| 2026-08-10 | Started WSL Service and requested Ubuntu installation. | Ubuntu registered but first launch stalled. | Restart Windows, verify Ubuntu with the command above. |
| 2026-08-10 | Requested Ollama installation through winget. | Installer stalled; cancelled; Ollama not installed. | Retry only after Windows restart and healthy WSL verification. |
| 2026-08-10 | Added fixed-argument APT/Pacman package-backend abstraction. | 35 focused tests passed; Ubuntu catalogue behavior is unchanged. | Add a separate reviewed Arch catalogue and Hub decision tests. |
| 2026-08-10 | Added the separate Arch catalogue and explicit Hub Pacman selection. | 37 focused tests passed; APT remains the default. | Add Hub decision tests and an evaluation-results exporter. |
| 2026-08-10 | Extracted GUI-free Hub package-selection and settings decisions with targeted tests. | 45 focused tests passed; Hub behavior is unchanged and does not require GTK for decision coverage. | Add an evaluation-results exporter. |
| 2026-09-02 | Added Hub desktop layout previews, persistent high-contrast mode, and the no-AUR Archiso profile scaffold. | 47 Python tests passed; launcher and installer checks passed. Archiso boot validation remains pending. | Build on an Arch host and boot-test the generated ISO. |
| 2026-09-02 | Added Linutil/toolbox assistant and interceptor integration plus Arch image launchers and payload staging. | 50 Python tests passed; all local shell checks passed. | Build on an Arch host and boot-test the generated ISO. |
