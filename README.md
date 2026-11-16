# SimpleMode OS

> An Ubuntu-based, adaptive Linux distribution with intelligent onboarding, a beginner-friendly hub, customizable desktop styles, and an offline-first AI assistant.

![Phase](https://img.shields.io/badge/Phase-1%20(Prototype)-blue)
![Platform](https://img.shields.io/badge/Platform-SimpleMode%20OS-orange)
![License](https://img.shields.io/badge/License-MIT-green)

## 🎯 Overview

SimpleMode OS is a customized **Ubuntu-based** operating system (built with **Cubic**) that adapts its interface based on user expertise level. It features:

- **Adaptive Onboarding** — GTK4 first-boot setup for mode, layout, and software, with a terminal wizard fallback
- **3 User Modes** — Elder (large icons, high contrast), Beginner (simplified with help), Advanced (full Linux)
- **3 Desktop Styles** — Windows-inspired, macOS-inspired, or native Linux layout
- **Built-in Software Setup** — curated optional apps with safe package installation
- **Universal software installer** — GNOME Software provides APT, Snap, and Flatpak apps in one GUI and opens downloaded `.deb`, `.snap`, `.flatpak`, and `.flatpakref` packages for review; downloaded Windows `.exe` files open with Wine when available
- **Built-in System Toolbox** — Pre-installed [Linutil](https://github.com/ChrisTitusTech/linutil) (Chris Titus Tech's Rust toolbox) for system setup and maintenance
- **Built-in Terminal Assistant** — Local chat-based help with confidence-aware knowledge retrieval
- **Smart Typo Suggestions** — Conservative Levenshtein/RapidFuzz suggestions with confirmation
- **Local OCR** — Extract text from images with Tesseract OCR, entirely on-device
- **SimpleMode Hub** — One graphical place for curated applications, desktop preferences, and help
- **On-demand local RAG** — Retrieves reviewed Linux and distro documentation only when a question needs it; no background service or vector database
- **Opt-in MCP server** — Lets compatible AI clients search SimpleMode help and request allow-listed, read-only diagnostics over local stdio
- **Compact Qwen by default** — Local Qwen 3.5 reasoning over retrieved guidance, with an explicit offline fallback
- **PageTree Knowledge System** — Keyword-mapped documentation (no LLM required)

## 🚀 One-command install

Install the complete SimpleMode desktop experience on Ubuntu or Debian with one command:

```bash
curl -fsSL https://raw.githubusercontent.com/jeevan72/smos/main/install.sh | sh
```

Pinned install (provide the commit and its SHA-256 digest):

```bash
curl -fsSL https://raw.githubusercontent.com/jeevan72/smos/main/install.sh | \
  SMOS_REF=<commit-or-tag> SMOS_SHA256=<64-character-sha256> sh
```

The installer verifies the source archive whenever `SMOS_SHA256` is supplied. The bootstrap script itself is fetched from the main branch and is not covered by that digest; review or verify it separately before running it.

The installer adds the GTK onboarding app, terminal wizard fallback, assistant, knowledge base, typed Bash interceptor hook (for example, `instal vlc` opens a safe package search and confirmation flow), and checksum-verified Linutil toolbox. It installs per-user launchers under `~/.local/bin` and only uses `sudo` for system packages.

### Installing downloaded applications

Double-click a `.deb` file to review and install it in Software; approve the installation and enter your password when prompted. Snap and Flatpak files also open in Software when their plugins are available. Double-click a Windows `.exe` to start it with Wine: its own installer may ask for further steps, and installed programs can be launched from the applications menu when the installer creates a shortcut. Wine is optional and Windows compatibility varies; some applications need 32-bit Wine support or do not work. Only run files you trust. If Wine was unavailable during setup, install it through Software and select Wine with **Open With**.

### Installer interface

The bootstrap installer remains safe for `curl | sh` and reads confirmations from `/dev/tty`, never from the piped script input. Set the interaction mode explicitly when needed:

```bash
curl -fsSL https://raw.githubusercontent.com/jeevan72/smos/main/install.sh | SMOS_INTERACTIVE=auto sh
curl -fsSL https://raw.githubusercontent.com/jeevan72/smos/main/install.sh | SMOS_INTERACTIVE=always sh
curl -fsSL https://raw.githubusercontent.com/jeevan72/smos/main/install.sh | SMOS_INTERACTIVE=never sh
```

`auto` prompts only when a controlling terminal is available, `always` requires one, and `never` installs without prompts or onboarding. After a successful install, GTK onboarding is preferred and the whiptail wizard remains the fallback; declining or postponing onboarding does not invalidate the installation.

After installation, open a new terminal and run:

```bash
simplemode
```

Or any of these individually:

```bash
simplemode-onboarding   # GTK graphical setup
simplemode-wizard       # Terminal wizard fallback
simplemode-assistant    # Knowledge base + typo assistant
simplemode-mcp          # MCP server for a configured AI client (starts only when launched)
aie hello               # Ask the AI assistant one question
ocr ~/Pictures/receipt.png      # Extract text from an image anywhere in the system
simplemode-center       # Applications, settings, and help hub
linutil                 # System toolbox
```

`simplemode` is the smart entry point — it launches the wizard if you haven't configured yet, otherwise drops you into the assistant. You can also launch **SimpleMode setup** from the application menu.

Use `aie`, not `/aie`: the leading `/` means “look for a file at the filesystem root,” while `aie` runs the installed command from your PATH.

See the [AIE user manual](docs/aie-user-manual.md) for examples, offline mode, and custom local knowledge.
See [local agent setup](docs/agent-ready.md) for Ollama readiness and OpenClaw, Hermes, Paperclip, and OpenAI-compatible configuration.
See [AI integration with MCP](docs/ai-integration.md) to connect a compatible client.
See [Optional hybrid RAG](docs/hybrid-rag.md) for Haystack + FastEmbed installation, offline provisioning, fallback, and evaluation.
See the [user and demonstration guide](docs/USER_GUIDE.md) for Settings, offline dictation, troubleshooting, and final-year demonstration steps.
The [audit and benchmark report](docs/FINAL_YEAR_AUDIT.md) records measured results, fixed defects, and checks that still require the target desktop.
See the [7 November 2026 development audit](docs/AUDIT_2026-11-07.md) for the latest test results and measurement limits.
See [follow-up fixes and current blockers](docs/FIX_FOLLOWUP_2026-10-30.md) for GTK environment repair, native settings controls, working MCP configuration, and target validation.

### Offline dictation

Open **Dictation / Speech Note** in the Hub, or run `simplemode-dictation launch` after installation.
Speech Note must already be installed and configured with a local speech model.
From a developer checkout, use `python3 tools/dictation.py doctor` to check available backends.
Local WAV transcription is also supported with an existing whisper.cpp model:

```bash
python3 tools/dictation.py transcribe recording.wav --model /path/to/ggml-base.bin
```

The adapter never downloads a model automatically. On Wayland, use Speech Note and copy the recognized text; the default nerd-dictation typing adapter is restricted to X11.

### Developer checkout

For development or ISO creation:

```bash
git clone https://github.com/jeevan72/smos.git
cd smos
./setup.sh
```

> `setup.sh` installs dependencies into the checkout and is intended for development. The one-command installer is the recommended end-user path.

## 🛠️ How to Build the OS ISO (For Developers)

SimpleMode OS is designed to be built using **Cubic** (Custom Ubuntu ISO Creator). You can use any existing Ubuntu 24.04 ISO.

### 1. Launch Cubic
On your host machine, run Cubic and select your base Ubuntu ISO. Proceed through the wizard until you reach the **Virtual Environment (Chroot)** terminal page.

### 2. Clone Repository Inside Cubic
Inside the Cubic chroot terminal, run:

```bash
git clone https://github.com/jeevan72/smos.git /opt/simplemode-src
cd /opt/simplemode-src
```

### 3. Run the OS Integration Script
Execute the chroot configuration script to bake SimpleMode OS natively into the system:

```bash
chmod +x chroot-setup.sh
./chroot-setup.sh
```

This automatically:
- Installs all necessary dependencies (Python, Whiptail, accessibility tools)
- Removes bloatware
- Installs the **Linutil System Toolbox** for system setup and maintenance
- Configures the **Global Command Interceptor** in `/etc/bash.bashrc`
- Installs the **PageTree Knowledge Base** and **Typo Correction Engine**
- Sets the adaptive onboarding wizard to run automatically on first-boot

### 4. Generate ISO
Click **Next** in Cubic to compress the filesystem and generate your custom, bootable `simplemode-os.iso`.

---

## 💻 End-User Experience (Once Installed)

When an end-user installs and boots SimpleMode OS, everything works automatically. **The user does not need to run any manual setup scripts.**

- **Adaptive First Boot**: A GTK setup app launches automatically and guides you through experience mode, desktop layout, and optional software. The `simplemode-wizard` terminal flow remains available as a fallback.
- **Built-in Software Setup**: Included apps are detected automatically, while optional software such as Thunderbird, OBS Studio, and Chromium can be selected and installed from the setup screen.
- **System Toolbox**: `linutil` is pre-installed — a terminal toolbox with hundreds of tasks for app installs, system optimization, and maintenance.
- **Smart Terminal**: If the user opens a terminal and types a bad command (e.g., `updat` or `instal vlc`), the OS suggests a correction. Read-only corrections use a 3-second countdown; destructive actions such as reboot, shutdown, or autoremove require explicit confirmation.
- **Safer Assistant Queries**: Ordinary questions are not treated as commands, typo suggestions can be declined, and uncertain knowledge matches are shown as choices instead of confident answers.
- **AI Assistant**: The user can type `help` at any time in the terminal to invoke the adaptive chat assistant. It uses the compact local Qwen 3.5 model with retrieved WiFi, printer, permissions, update, and distro guidance. For troubleshooting it adds only safe, live diagnostic facts; it never executes a repair without confirmation.

## 📁 Project Structure

```
simplemode-os/
├── setup.sh                    # Dev setup (installs deps into the checkout)
├── install.sh                  # One-command curl installer with interceptor hook
├── simplemode-wizard.sh        # Terminal onboarding wizard (whiptail)
├── simplemode-assistant.sh     # Terminal assistant launcher
├── simplemode-onboarding       # GTK first-boot setup launcher
├── run.sh                      # Wizard → assistant auto-runner
├── onboarding/                 # GTK app, desktop adapter, and software catalog
├── chroot-setup.sh             # Runs inside Cubic chroot
│
├── assistant/
│   ├── assistant.py            # Python terminal assistant (Rich TUI + RAG router)
│   ├── rag.py                  # In-process, on-demand local documentation retrieval
│   ├── system_context.py        # Allow-listed read-only troubleshooting facts
│   └── interceptor.py          # Bash command_not_found_handle typo engine
│
├── knowledge/                  # PageTree knowledge base
│   ├── index.json              # Keyword → document mapping
│   ├── wifi.md                 # WiFi guide
│   ├── printer.md              # Printer setup
│   ├── updates.md              # System updates
│   ├── software.md             # Software management
│   ├── permissions.md          # File permissions
│   ├── files.md                # File management
│   ├── qwen.md                 # Local AI model guide
│   └── terminal.md             # Terminal basics
│
├── debian/                     # Cubic customization files
│   ├── cubic-config.md         # Cubic setup guide
│   ├── packages.list           # Pre-installed packages
│   ├── branding/os-release     # OS branding
│   └── welcome/welcome.sh     # First-boot script
│
├── demo/                       # Optional web demo (bonus)
│   ├── index.html
│   ├── css/ & js/
│
└── docs/
    └── roadmap.md              # Phase breakdown for examiners
```

## 🏗️ Architecture

```
User Question
     ↓
Typo Fix (Levenshtein + RapidFuzz)
     ↓
Intent Detection (TF-IDF + explicit routes)
     ↓
RAG Router ──→ local documentation retrieval (when needed)
     │
     └──────→ read-only live system facts (troubleshooting only)
     ↓
Qwen 3.5 → Adaptive Response (mode-aware)
```

### Local RAG and compact Qwen

The assistant does not keep an AI service running. Each request builds a small in-memory index of local Markdown, text, and reStructuredText files, retrieves the most relevant sections, asks the local model to reason only from those sections, then exits with the assistant.

Install the model once on a machine that will use AI responses:

```bash
ollama pull qwen3.5:0.8b
```

`simplemode-assistant` uses the compact 1.0 GB `qwen3.5:0.8b` model with a 256K context window by default. Use `--provider offline` for reviewed-document-only responses. You can also add your operating system's documentation without modifying the project:

```bash
simplemode-assistant --rag-knowledge /etc/aie/knowledge
```

For a single non-interactive request, use `--ask`:

```bash
simplemode-assistant --ask "How do I connect to Wi-Fi?"
```

The short form is equivalent:

```bash
aie "How do I connect to Wi-Fi?"
```

If Ollama is unavailable, keep the same command but use reviewed local documents only:

```bash
AIE_PROVIDER=offline aie "How do I connect to Wi-Fi?"
```

`/etc/aie/knowledge` is discovered automatically when it exists. Use subfolders such as `distro/`, `commands/`, `packages/`, `networking/`, `troubleshooting/`, and `policies/`; they are indexed only for the request being answered.

## 📋 Development Roadmap

| Phase | Features | Status |
|-------|----------|--------|
| Phase 1 | Onboarding, Adaptive UI, Typo Fix, PageTree, Assistant | ✅ Done |
| Phase 2 | Hub, TF-IDF intent classifier, command safety policy | ✅ Done |
| Phase 3 | Optional local LLM (Ollama), enhanced responses | 🔄 Started |
| Phase 4 | Hybrid AI (smart router), query optimization | 🚀 Planned |
| Phase 5 | On-demand local RAG, User Learning Engine, Voice Assistant | 🔄 Started |

See [docs/roadmap.md](docs/roadmap.md) for detailed breakdown, [docs/evaluation.md](docs/evaluation.md) for the user-study plan, and [docs/future-arch.md](docs/future-arch.md) for the future Arch-based port.

## 🧪 Testing

Run a reproducible audit from the developer checkout (no software installation or model downloads):

```bash
python3 tools/audit_runner.py --output /tmp/smos-audit-new
```

Use a new output directory for each run. Read its JSON and logs for failures and skipped or unavailable checks; mocked GUI/backend tests do not establish live desktop or microphone performance.

```bash
# Test the wizard
./simplemode-wizard.sh

# Test the assistant
./simplemode-assistant.sh

# Test with specific mode
source venv/bin/activate
python3 assistant/assistant.py --knowledge knowledge --mode elder
```

### Test Typo Correction

```
Input:  how do i instal wfi
Output: how do i install wifi
        → Shows WiFi connection guide

Input:  upadte my sofware
Output: update my software
        → Shows update guide
```

## 📄 License

MIT License
