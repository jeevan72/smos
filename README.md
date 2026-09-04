# AIE — Local AI Terminal Assistant

**AIE** is a secure, offline-first terminal assistant designed for Linux environments. It answers questions from local documentation, helps troubleshoot network and storage issues, safely handles package management requests, and explains Linux concepts using a local Small Language Model (SLM) or offline extractive guides.

---

## Key Features

* **Zero Hallucination Grounding**: Answers are synthesized strictly from local curated markdown documentation.
* **Strict Trust Boundary**:
  * Changing system commands (`install`, `remove`, `update`, `reboot`, etc.) are intercepted **deterministically** before reaching any AI model.
  * Displays the exact proposed command (prefers `nala` over `apt`) and requires explicit interactive confirmation (`[y/N]`).
  * Unrecognized, piped, or redirected shell commands fail closed and are blocked.
* **Dual Providers**:
  * **Ollama (Default)**: Uses local `qwen3.5:0.8b` for conversational and context-aware explanations.
  * **Offline Mode**: Operates without any AI model or Ollama daemon, extracting reviewed knowledge directly.
* **In-Memory Lexical RAG**: TF-IDF document chunking and search without requiring vector databases or heavy external embeddings.
* **Typo Tolerance & Interceptor**: Built-in fuzzy spelling correction and Bash command-not-found hook.

---

## Directory Structure

```text
aie/
├── aie                     # Main CLI launcher
├── install.sh              # Installation script (symlinks to ~/.local/bin/aie)
├── requirements.txt        # Python dependencies
├── assistant/              # Assistant core engine
│   ├── assistant.py        # Interactive CLI and query pipeline
│   ├── intents.py          # TF-IDF intent classifier & package filter
│   ├── safety.py           # Command safety classification & confirmation gate
│   ├── providers.py        # Ollama (Qwen) and Offline extractive backends
│   ├── rag.py              # In-memory document chunking & lexical retriever
│   ├── system_context.py   # Read-only system state collector (nmcli, df, ip)
│   ├── interceptor.py      # Shell typo hook & command suggestions
│   └── test_*.py           # Comprehensive pytest suite
├── knowledge/              # Built-in markdown knowledge base
│   ├── index.json          # Topic index
│   ├── files.md            # File management guide
│   ├── permissions.md      # Permissions & sudo guide
│   ├── software.md         # Package management guide
│   ├── wifi.md             # Networking guide
│   └── ...
├── onboarding/             # Profile and user-type detection
│   └── profile.py          # Resolves beginner/advanced user settings
└── docs/
    └── aie-user-manual.md  # Complete user manual
```

---

## Quick Start

### 1. Requirements

* Linux (Ubuntu / Debian / Arch / etc.)
* Python >= 3.8
* `rich`, `rapidfuzz`, `markdown`
* *(Optional)* [Ollama](https://ollama.com) with the `qwen3.5:0.8b` model:
  ```bash
  ollama pull qwen3.5:0.8b
  ```

### 2. Installation

Run the installation script:

```bash
./install.sh
```

This creates a symlink to `aie` in `~/.local/bin/aie`. Ensure `~/.local/bin` is in your `$PATH`.

---

## Usage Examples

### Ask a question
```bash
aie "How do I connect to Wi-Fi?"
aie "Explain file permissions in simple words"
aie "Why is my internet not working?"
```

### Safe Package Management
Package actions are parsed deterministically and show the exact command before execution:
```bash
aie install cmake
aie update
aie remove htop
```

### Run Fully Offline (Without Ollama/Model)
```bash
AIE_PROVIDER=offline aie "How do I check disk space?"
```

### Start Interactive Chat Session
```bash
aie
```

Inside the interactive session, you can use:
* `topics` — List available local knowledge topics
* `commands` — Show supported safe package commands
* `quit` / `exit` — Exit the assistant

---

## Adding Custom Knowledge

You can extend AIE's knowledge base by placing Markdown (`.md`) files in:
* `knowledge/` inside this repository, or
* System-wide at `/etc/aie/knowledge/` (e.g. `/etc/aie/knowledge/distro/`, `/etc/aie/knowledge/policies/`)

Documents are indexed and ranked on-demand in memory.

---

## Running Tests

Run the full test suite with `pytest`:

```bash
pytest
```
