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
├── install.sh              # Standalone installer (~/.local/bin/aie & dedicated venv)
├── pyproject.toml          # Build configuration & dependencies
├── src/aie/                # Core engine
│   ├── assistant.py        # Interactive CLI, REPL, and query pipeline
│   ├── intents.py          # TF-IDF intent classifier & package filter
│   ├── safety.py           # Command safety classification & confirmation gate (100% coverage)
│   ├── session.py          # Multi-turn conversation sessions & sliding window persistence
│   ├── providers.py        # Ollama (Qwen) HTTP client and Offline extractive backends
│   ├── rag.py              # In-memory document chunking & lexical retriever with cache
│   ├── system_context.py   # Read-only parallelized diagnostic collector (nmcli, df, ip)
│   ├── interceptor.py      # Shell typo hook & command suggestions
│   └── knowledge/          # Built-in curated markdown knowledge base
├── scripts/
│   └── benchmark_delay.py  # Latency, delay time & throughput benchmark tool
└── tests/                  # 245+ unit, property, adversarial & stress tests
```

---

## Quick Start

### 1. Requirements

* Linux (Ubuntu / Debian / Arch / Fedora / etc.)
* Python >= 3.10
* `rich`, `rapidfuzz`
* *(Optional)* [Ollama](https://ollama.com) with the `qwen3.5:0.8b` model:
  ```bash
  ollama pull qwen3.5:0.8b
  ```

### 2. Installation

Run the automated standalone installer:

```bash
./install.sh
```

The installer detects `pipx` or provisions an isolated virtual environment in `~/.local/share/aie/venv` and symlinks the executable to `~/.local/bin/aie`.

To uninstall:
```bash
./install.sh --uninstall
```

---

## Usage Examples

### Ask a Question
```bash
aie "How do I connect to Wi-Fi?"
aie "Explain file permissions in simple words"
aie "Why is my internet not working?"
```

### Multi-Turn Conversation Sessions
Maintain context across continuous interactions:
```bash
# Start or continue a persistent session by name
aie --chat debug-net "why is my interface eth0 down?"
aie --chat debug-net "how do I bring it back up?"

# List and manage saved sessions
aie --list-chats
aie --delete-chat debug-net
```

### Interactive REPL Mode
```bash
# Launch interactive REPL (optionally bound to a session)
aie --repl
aie --repl --chat my-session
```

### Direct Generation Modes
```bash
# Generate pure code without conversational framing
aie --code "write a bash script to rotate logs older than 7 days"

# Generate executable shell commands directly
aie --shell "find files modified in the last 24 hours"
```

### Safe Package Management
Package actions are parsed deterministically and show the exact command before execution:
```bash
aie install cmake
aie update
aie remove htop
```

### Run Fully Offline (Zero Network / Zero Model)
```bash
AIE_PROVIDER=offline aie "How do I check disk space?"
```

---

## Adding Custom Knowledge

You can extend AIE's knowledge base by placing Markdown (`.md`) files in:
* `src/aie/knowledge/` inside this repository, or
* System-wide at `/etc/aie/knowledge/` (e.g. `/etc/aie/knowledge/distro/`, `/etc/aie/knowledge/policies/`)

Documents are indexed and ranked on-demand with persistent disk caching.

---

## Performance & Delay Benchmarks

AIE enforces strict millisecond latency budgets across all non-LLM pipelines:

```bash
python3 scripts/benchmark_delay.py
```

| Pipeline Component | Iterations | p95 Latency | Target Budget | Determinism |
| :--- | :---: | :---: | :---: | :---: |
| **Safety Gate** (`evaluate_argv`) | 1000 | **~0.003 ms** | < 0.5 ms | Fail-Closed |
| **Intent Classifier** (`detect_intent`) | 200 | **~0.038 ms** | < 2.0 ms | Sub-millisecond |
| **Local RAG Search** (sparse cached) | 200 | **~1.791 ms** | < 5.0 ms | In-Memory |
| **Session History** (200-turn window) | 200 | **~0.005 ms** | < 1.0 ms | Microsecond |
| **Package Fast-Path** (end-to-end) | 50 | **~0.795 ms** | < 25.0 ms | Instantaneous |
| **Local RAG Offline** (end-to-end) | 30 | **~23.11 ms** | < 80.0 ms | Guaranteed Local |

---

## Running Tests

Run the full 245+ test suite with `pytest`:

```bash
pytest
```
