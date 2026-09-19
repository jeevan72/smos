# SimpleMode OS (SMOS) — Development Roadmap

## Phase 1 ✅ (Implemented — Demo Ready)

### 1. OS Customization & Branding (Cubic)
- ✅ Ubuntu-based SimpleMode branding in `os-release`, GRUB, and the first-boot flow
- ✅ Pre-installed applications & tools (via `chroot-setup.sh`)
- ✅ Automated ISO generation scripts

### 2. Adaptive Desktop Experience
- ✅ **First-Boot Onboarding Wizard**: Terminal UI (whiptail) to select preferences
- ✅ **Dynamic Desktop Morphing**: 
  - *Windows Style*: Installs/enables `dash-to-panel` for bottom taskbar
  - *macOS Style*: Enables `ubuntu-dock` bottom-centered with top-panel
  - *Linux Style*: Native GNOME layout
- ✅ **Elder Mode**: Automatically scales fonts by 125% and doubles cursor size
- ✅ **Beginner/Advanced Modes**: Intelligent layout scaling

### 3. Global Terminal Interceptor (Typo Engine)
- ✅ Smart CLI typo correction using Levenshtein distance & RapidFuzz
- ✅ Global Bash Hook: Intercepts `command_not_found_handle` in `/etc/bash.bashrc`
- ✅ **3-Second Countdown**: Read-only corrected commands run after a 3-second abort countdown; destructive actions require explicit confirmation
- ✅ Examples: `instal htop` → interactive package search, `updat` → suggests `sudo apt update && sudo apt upgrade`

### 4. PageTree Knowledge System
- ✅ Local documentation for WiFi, Printer, Updates, Software, Permissions
- ✅ Keyword → document mapping without relying on heavy Local LLMs

### 5. Linutil System Toolbox
- ✅ Pre-installed **Linutil** (Chris Titus Tech's Rust toolbox) in the ISO and dev setup
- ✅ Pre-installed release binary with checksum verification
- 🚧 Dedicated **SimpleMode tab** in the Linutil catalog (planned as an upstream contribution)
- ✅ Assistant + interceptor integration for the `toolbox` / `linutil` keyword
- 🔄 Track Linutil releases and bump the pinned binary version in `chroot-setup.sh`/`setup.sh`
- 🚀 Build Linutil from source in the image (offline, reproducible) instead of downloading the release binary

---

## Phase 2 🔄 (Professional Distro Upgrades)

### 1. Performance & Latency (The Interceptor)
- Rewrite the Python-based Terminal Interceptor in **Go** or **Rust** to reduce bash execution delay from ~150ms to < 5ms.

### 2. Graphical UX (The Wizard)
- ✅ GTK4 first-boot app with experience modes, Windows/macOS/Linux-inspired layout presets, and software selection.
- ✅ **SimpleMode Hub**: one graphical surface for curated applications, mode/layout settings, and help.
- ✅ Terminal `whiptail` wizard retained as a recovery and headless fallback.
- ✅ Add richer desktop previews and a high-contrast accessibility control.

### 3. Complete Immersion (Branding)
- ✅ **Plymouth Boot Splash**: SiMod loading screen replaces the Ubuntu spinner after firmware control passes to the OS.
- **Custom Installer**: Integrate Calamares with SMOS branding to replace the default Ubiquity installer.

### 4. Automated Build Pipeline
- Transition away from Cubic (manual GUI) to an automated CI/CD pipeline using **live-build** or **mkosi** for headless nightly ISO releases.

---

## Phase 3 🔄 (AI & Advanced Features)

### 1. Hybrid AI Architecture (Smart Router)
- ✅ Route common help requests through a local TF-IDF intent classifier and reviewed knowledge retrieval.
- Route complex queries ("Explain Linux permissions") to a Local LLM.

### 2. Local LLM Integration
- ✅ Optional local Ollama provider added; the reviewed offline knowledge provider remains the default.
- 🔄 Test Qwen2.5 (1.5B) or Phi-3 Mini on the target hardware and define response-quality limits.
- 🔄 Enable the terminal assistant to dynamically rewrite documentation into beginner-friendly explanations after local-model evaluation.

### 3. Voice Commands
- Speech-to-Text using Vosk or Whisper Small.
- Full Voice Assistant workflow: Speech → Intent Detection → Action Execution → Text-to-Speech.

---

## Future Distribution Port

The current reference build is Ubuntu-based. A future Arch edition must use an `archiso` image profile and a Pacman package backend; see [future-arch.md](future-arch.md) for the scoped migration plan.
