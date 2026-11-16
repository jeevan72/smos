<div align="center">

# ⚡ AIE (AI Engine)

### *Offline-First, Deterministic, Sub-Millisecond Linux Terminal Assistant*

[![CI / Tests](https://img.shields.io/badge/tests-245%20passed-brightgreen?style=for-the-badge&logo=pytest&logoColor=white)](https://github.com/jeevan72/aie)
[![Coverage](https://img.shields.io/badge/coverage-76%25%20(100%25%20safety)-blue?style=for-the-badge&logo=codecov&logoColor=white)](https://github.com/jeevan72/aie)
[![Latency](https://img.shields.io/badge/p95%20fast--path-%3C0.8ms-purple?style=for-the-badge&logo=speedtest&logoColor=white)](scripts/benchmark_delay.py)
[![Security](https://img.shields.io/badge/security-fail--closed%20boundary-red?style=for-the-badge&logo=securityscorecards&logoColor=white)](src/aie/safety.py)
[![Python](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12%20%7C%203.14-3776AB?style=for-the-badge&logo=python&logoColor=white)](pyproject.toml)
[![License](https://img.shields.io/badge/license-MIT-green?style=for-the-badge)](LICENSE)

<p align="center">
  <b>AIE</b> bridges local Small Language Models (SLMs) and native Linux systems with a <b>hardened deterministic security boundary</b>.<br>
  Instant answers from curated local knowledge, sub-millisecond package management, multi-turn conversation sessions, and zero command hallucinations.
</p>

<p align="center">
  <a href="#-terminal-showcase">
    <img src="docs/assets/screenshot.png" alt="AIE Terminal Assistant Screenshot" width="880" style="border-radius: 8px; box-shadow: 0 8px 24px rgba(0,0,0,0.5);">
  </a>
</p>

[Quick Start](#-quick-start) • [Architecture](#-architecture) • [Benchmarks](#-performance--micro-delay-benchmarks) • [Feature Matrix](#-feature-comparison) • [Installation](#-installation) • [Security](#-security-invariants--trust-boundary)

</div>

---

## 🖥️ Terminal Showcase

<p align="center">
  <img src="docs/assets/terminal_demo.svg" alt="AIE Interactive Terminal Demo" width="880">
</p>

### 1. Instant Safe Package Management (Zero-LLM Fast Path)
Commands are intercepted deterministically in **< 1 ms**, showing the exact action with explicit confirmation before execution:

```text
$ aie install cmake
╭────────────────────────────── 📦 Package Action ─────────────────────────────╮
│ Package : cmake                                                              │
│ Action  : install                                                            │
│ Command : sudo apt install -y cmake                                          │
╰──────────────────────────────────────────────────────────────────────────────╯
Execute this command? [y/N]: y
[sudo] password for user:
Reading package lists... Done
```

### 2. Grounded Local Knowledge & Diagnostics (Offline RAG)
Answers are synthesized strictly from curated local markdown guides—zero cloud latency, zero hallucination:

```text
$ aie "How do I connect to Wi-Fi?"
╭──────────────────────────── 💡 AIE Knowledge Base ───────────────────────────╮
│                                                                              │
│  Connecting to Wi-Fi via NetworkManager CLI (nmcli)                          │
│                                                                              │
│  1. Scan for available wireless networks:                                    │
│     $ nmcli dev wifi list                                                    │
│                                                                              │
│  2. Connect to your access point:                                            │
│     $ nmcli dev wifi connect "MyNetworkSSID" password "SecretPassword"       │
│                                                                              │
│  3. Verify your link state and IP assignment:                                │
│     $ nmcli connection show --active                                         │
│                                                                              │
╰──────────────────────────────────────────────────────────────────────────────╯
Sources: /home/j/aie/src/aie/knowledge/wifi.md
```

### 3. Multi-Turn Conversational Memory & REPL
Maintains persistent dialogue state across commands with sliding-window context compression:

```text
$ aie --chat net-fix "why is eth0 down?"
╭─ Assistant ──────────────────────────────────────────────────────────────────╮
│ Interface eth0 is administratively down or disconnected. Check carrier state │
│ with 'ip link show eth0'.                                                    │
╰──────────────────────────────────────────────────────────────────────────────╯

$ aie --chat net-fix "how do I bring it back up?"
╭─ Assistant ──────────────────────────────────────────────────────────────────╮
│ To bring eth0 up, run:                                                       │
│   $ sudo ip link set eth0 up                                                 │
│ If using NetworkManager, reconnect via: 'nmcli device connect eth0'.         │
╰──────────────────────────────────────────────────────────────────────────────╯
```

---

## ⚡ The Three Pillars of AIE

```
       ┌──────────────────────────────────────────────────────────────┐
       │                        User Terminal                         │
       └──────────────────────────────┬───────────────────────────────┘
                                      │
               ┌──────────────────────┴──────────────────────┐
               ▼                                             ▼
  [Package & Shell Mutations]                   [Knowledge & Diagnostics]
  Deterministic Safety Gate                     In-Memory Cached RAG
  • Microsecond execution (<0.005ms)            • Persistent TF-IDF sparse index
  • Pre-rejection of shell metachars            • Diagnostic system state injection
  • Fail-closed interactive confirmation        • Offline extractive or local SLM
               │                                             │
               ▼                                             ▼
      Native Subprocess Execution                    Rich Formatted Output
```

1. 🛡️ **Hardened Deterministic Security Boundary**:
   Unlike assistants that send queries directly to an LLM, AIE **never** lets a model hallucinate system commands. Mutating operations are parsed by deterministic state machines, checked against strict argument rules, and gated behind interactive confirmation. **100% statement coverage** on safety logic.
2. 🚀 **Sub-Millisecond Fast-Paths**:
   Package management (`aie install <pkg>`) and session sliding windows bypass models completely, executing in **< 1 ms**.
3. 🔌 **Dual-Engine / Offline-First**:
   Works out of the box with zero internet connection via direct extractive matching, or pairs seamlessly with local [Ollama](https://ollama.com) models (`qwen3.5:0.8b`) over high-throughput HTTP streaming.

---

## 📊 Feature Comparison

| Feature | **AIE** | **ShellGPT (`sgpt`)** | **tgpt** | **Vanilla Ollama** |
| :--- | :---: | :---: | :---: | :---: |
| **Deterministic Command Gate** | **✓ (Fail-Closed, 100% test cov)** | ✗ (Raw model output) | ✗ (Raw model output) | ✗ (Chat only) |
| **Pre-Model Metacharacter Guard** | **✓ (Pre-rejects `; & \| > < $`)** | ✗ | ✗ | ✗ |
| **Local In-Memory RAG** | **✓ (Sub-millisecond TF-IDF)** | ✗ | ✗ | ✗ |
| **100% Offline / Zero-Model Mode** | **✓ (Extractive fallback)** | ✗ (Requires API/model) | ✗ (Requires Web API) | ✗ (Requires daemon) |
| **Package Fast-Path (< 1 ms)** | **✓ (~0.6 ms)** | ✗ (~1200 ms LLM roundtrip)| ✗ | ✗ |
| **Persistent Multi-Turn Sessions** | **✓ (`--chat <id>`, sliding win)** | ✓ (History files) | ✗ | ✗ (Ephemeral) |
| **Interactive Terminal REPL** | **✓ (`--repl`)** | ✓ (`--repl`) | ✓ (`--multiline`) | ✓ (`run`) |
| **System State Gathering** | **✓ (Parallel read-only facts)** | ✗ | ✗ | ✗ |
| **Python Runtime Dependencies** | **Rich + RapidFuzz** | Click, requests, etc. | None (Go binary) | C++ daemon |

---

## ⏱️ Performance & Micro-Delay Benchmarks

AIE enforces strict millisecond latency budgets verified by an automated regression test suite:

```bash
python3 scripts/benchmark_delay.py
```

```text
                 ⏱️ Component Latency Benchmarks (Delay Times)                  
╭────────────────────────────────────┬──────────┬──────────┬──────────┬──────────┬──────────┬──────────┬────────────┬────────╮
│ Pipeline Component                 │  Iter    │   Min    │   Mean   │   p50    │   p95    │   p99    │ Target SLA │ Status │
├────────────────────────────────────┼──────────┼──────────┼──────────┼──────────┼──────────┼──────────┼────────────┼────────┤
│ Safety Gate (evaluate_argv)        │   1,000  │ 0.002 ms │ 0.003 ms │ 0.003 ms │ 0.003 ms │ 0.005 ms │   < 0.5 ms │ ✓ PASS │
│ Intent Classifier (detect_intent)  │     200  │ 0.008 ms │ 0.021 ms │ 0.022 ms │ 0.038 ms │ 0.056 ms │   < 2.0 ms │ ✓ PASS │
│ Local RAG Search (sparse cached)   │     200  │ 0.870 ms │ 1.154 ms │ 1.070 ms │ 1.791 ms │ 2.054 ms │   < 5.0 ms │ ✓ PASS │
│ Session History (200-turn window)  │     200  │ 0.003 ms │ 0.003 ms │ 0.003 ms │ 0.005 ms │ 0.006 ms │   < 1.0 ms │ ✓ PASS │
│ Package Fast-Path (end-to-end)     │      50  │ 0.549 ms │ 0.632 ms │ 0.593 ms │ 0.795 ms │ 1.211 ms │  < 25.0 ms │ ✓ PASS │
│ Local RAG Offline (end-to-end)     │      30  │ 9.832 ms │ 15.85 ms │ 15.02 ms │ 23.11 ms │ 24.08 ms │  < 80.0 ms │ ✓ PASS │
╰────────────────────────────────────┴──────────┴──────────┴──────────┴──────────┴──────────┴──────────┴────────────┴────────╯
```

*Benchmarks performed on Linux x86_64, Python 3.14.*

---

## 🏗️ Architecture

AIE's request lifecycle enforces strict separation of concerns between natural language synthesis and machine control:

```mermaid
flowchart TD
    A["User Input\n'aie install cmake' / 'aie how to fix wifi'"] --> B["CLI Dispatcher & Typo Tolerance\n(Levenshtein + Keyboard Proximity)"]
    
    B --> C{"Intent Classifier\n(Centroid TF-IDF)"}
    
    %% Fast-Path Branch
    C -->|"Package Mutation"| D["Deterministic Safety Gate\n(safety.py)"]
    D -->|"Pre-reject Shell Metachars\n; & | > < $"| E{"Policy Evaluation"}
    E -->|"BLOCK"| F["Fail Closed & Abort"]
    E -->|"CONFIRM"| G["Interactive TTY Prompt\n[y/N]"]
    G -->|"User Approves"| H["Direct Subprocess Runner\n(nala / apt)"]
    G -->|"User Denies"| I["Abort Execution"]
    
    %% AI / RAG Branch
    C -->|"Knowledge / Troubleshooting"| J["RAG Router & Retrieval\n(rag.py)"]
    J --> K[("Disk-Cached TF-IDF Index\n~/.cache/aie/rag_cache.json")]
    J --> L["Read-Only System Context\n(Parallel IP, df, nmcli facts)"]
    
    K --> M["Prompt Synthesizer"]
    L --> M
    
    M --> N{"Answer Provider"}
    N -->|"AIE_PROVIDER=ollama"| O["Ollama HTTP Stream\n(qwen3.5:0.8b)"]
    N -->|"AIE_PROVIDER=offline"| P["Extractive Offline Guide"]
    
    O --> Q["Session Manager\n(Sliding Window Truncation)"]
    P --> Q
    
    Q --> R[("Atomic Session Store\n~/.cache/aie/sessions/*.json")]
    Q --> S["Rich Syntax-Highlighted Terminal Output"]
```

---

## 🚀 Quick Start

### Assistant-First Input

See [edge-case tests and measured small-model comparisons](docs/model-testing.md)
for SmolLM2/Qwen results and reproducible benchmark commands.

AIE is an assistant, not a replacement for your normal terminal. Inside AIE:

| Input | Behavior |
| --- | --- |
| `hi`, `thanks` | Instant local reply, no model required |
| `hi, how do I configure wifi?` | Answers the whole question |
| `ls -la`, `check my disk space` | Assistant request, not raw shell execution |
| `!ls -la` | Shows the exact command and asks before running Bash |
| `install cmake` | Shows a package plan and asks before making changes |
| `/cd ~/Projects`, `/pwd` | Changes or displays AIE's working directory |
| `/help`, `/model`, `/mode advanced` | AIE controls |
| `? !important question` | Forces assistant routing, even with command-like text |

Shell operators, executable names, and short words no longer trigger automatic
shell execution. Explicit `!` commands run with your user permissions, are not
sandboxed, and require a terminal confirmation. Use normal Terminal for general
shell work. Existing `cd`, `pwd`, `clear`, and colon-prefixed AIE controls remain
available; other bare shell commands now go to the assistant.

### Installation

Run the automated standalone installer:

```bash
git clone https://github.com/jeevan72/aie.git
cd aie
./install.sh
```

The installer provisions an isolated virtual environment at `~/.local/share/aie/venv` and symlinks the executable to `~/.local/bin/aie`. A valid adjacent checkout is installed locally; a standalone or piped installer instead asks PyPI for the latest stable `aie` release. Python 3.10+ with venv support is required. Python dependency installation may need network access; no model or knowledge pack is downloaded automatically.

Use `./install.sh --help` for side-effect-free usage, `--prefix "$HOME/aie-test" --no-modify-path --non-interactive` for an isolated install, and `--setup` to explicitly index local manual pages. Interactive prompts default to no; noninteractive runs never prompt. The default installation adds safely quoted, idempotent PATH entries for new Bash/POSIX and applicable Zsh shells.

Core Markdown knowledge ships in every package. Wheels, Debian packages, optional standalone binaries, offline installation, and release knowledge-pack configuration are covered in [Packaging and Distribution](docs/distribution.md).

*To uninstall:*
```bash
./install.sh --uninstall
```

Supply the same `--prefix` if customized. Uninstall removes only the owned venv and matching symlink, preserving your knowledge databases, configuration, sessions, and shell startup files.

### Setup Local Model (Optional)

For natural language synthesis, separately install and start [Ollama](https://ollama.com), then explicitly pull a model:

```bash
ollama pull qwen3.5:0.8b
```

*(If Ollama is not running, AIE automatically falls back to its offline extractive knowledge engine).*

The installer checks Ollama CLI/daemon availability with a timeout and only pulls with explicit consent (`--pull-model qwen3.5:0.8b` or an affirmative interactive answer). Use `aie --provider offline` to choose core offline knowledge directly.

---

## 📖 Command Reference & Workflows

### 1. General Queries
```bash
# Ask questions directly
aie "How do I fix a broken package configuration?"
aie "Explain file permissions in simple terms"
aie "Why is my storage full?"
```

### 2. Multi-Turn Conversation Sessions (`--chat`)
Retain context across sequential commands:
```bash
# Start or resume a session by identifier
aie --chat sys-upgrade "check my available disk space"
aie --chat sys-upgrade "is that enough for a distribution upgrade?"

# Inspect and manage active chat histories
aie --list-chats
aie --delete-chat sys-upgrade
```

### 3. Interactive REPL Mode (`--repl`)
```bash
# Start an interactive shell loop
aie --repl

# Start REPL attached to an existing session
aie --repl --chat debug-session
```

### 4. Pure Code & Shell Generation Modes
Bypass conversational chatter when scripting:
```bash
# Generate pure code (no markdown pleasantries)
aie --code "write a bash script to backup /var/log to /backup daily"

# Generate raw executable shell commands
aie --shell "find files larger than 500MB in home directory"
```

### 5. Safe Package Management
```bash
aie install htop
aie remove apache2
aie update
```

### 6. Pipeline Profiler (`--profile`)
Inspect exact microsecond execution breakdown across every pipeline stage:
```bash
$ aie --profile "chmod 755 test.sh"

   ⚡ AIE Performance Breakdown    
╭──────────────────────┬──────────╮
│ Pipeline Stage       │  Latency │
├──────────────────────┼──────────┤
│ Typo                 │  0.72 ms │
│ Intent               │  0.11 ms │
│ Route                │  0.03 ms │
│ Rag                  │  3.40 ms │
│ System Context       │  0.00 ms │
│ Answer               │ 42.10 ms │
├──────────────────────┼──────────┤
│ Total Execution Time │ 46.36 ms │
╰──────────────────────┴──────────╯
```

### 7. Dynamic Model Selection & GGUF Integration
Easily list, switch, and persist your preferred local AI models, including raw `.gguf` weight files:
```bash
# List all locally installed Ollama models and view active model
aie --list-models

# Use a specific model for a single query
aie -m llama3.2:3b "explain linux network namespaces"
aie --model mistral:7b "how do cgroups work?"

# Run directly with a local GGUF model file (auto-registered into Ollama)
aie -m /path/to/Qwen3.5-2B-Q4_K_M.gguf "what is a systemd cgroup?"

# Permanently set your default model (persisted in ~/.config/aie/config.json)
aie --set-model qwen3.5:2b

# Dynamically inspect and change models inside the interactive REPL:
$ aie --repl
AIE REPL > :models                 # View available models table
AIE REPL > :model                  # Display current active model
AIE REPL > :model deepseek-r1:1.5b # Switch model on the fly
```

### 8. Core and Expanded Offline Knowledge
AIE bundles curated Markdown guides and includes a SQLite FTS5 BM25 search engine for optional expanded knowledge. Large databases and `.db.gz` caches are not bundled in Python packages. Record counts depend on the local manuals and datasets you explicitly import; no hosted expanded pack is assumed. See [knowledge tiers and release assets](docs/distribution.md#knowledge-tiers).
```bash
# Expand from this machine's installed manuals, without downloading a corpus
aie --index-mandb

# View current knowledge base statistics
aie --knowledge-stats

# Ingest external JSONL data points (e.g. packages, wiki, docs)
aie --add-data /path/to/alltheinfo.jsonl

# Sub-millisecond lookup offline (0.3ms - 2.5ms BM25 ranking)
aie "what is 0ad?"
aie "how to configure network-manager wifi"

# Inspect knowledge base inside REPL
$ aie --repl
AIE REPL > :kb                     # View total indexed records & database size
```

---

## 🔒 Security Invariants & Trust Boundary

AIE is designed around a **Zero-Trust AI Principle**: *Large models must never have direct write access to system state.*

- **Pre-Execution Rejection**: Any command containing shell metacharacters (`;`, `&`, `|`, `<`, `>`, `$`, `` ` ``, `\n`) is rejected immediately before reaching any whitelist.
- **Fail-Closed Design**: Unrecognized flags or argument patterns fail closed with an informative error rather than executing.
- **100% Statement Coverage**: Every branch and condition in [`src/aie/safety.py`](src/aie/safety.py) is verified with automated tests.
- **Frozen Regression Suite**: [`tests/test_frozen_dangerous_commands.py`](tests/test_frozen_dangerous_commands.py) continuously asserts protection against 70+ known exploits (`:(){ :|:& };:`, `rm -rf /`, `mkfs.ext4`, `dd if=/dev/zero`, raw redirection).
- **Adversarial Property-Based Testing**: Validated with [Hypothesis](https://hypothesis.readthedocs.io/) across hundreds of randomized malicious permutations.

---

## 📁 Repository Structure

```text
aie/
├── aie                     # Portable POSIX shell launcher
├── install.sh              # Standalone installer & uninstaller
├── pyproject.toml          # Modern PEP 621 / Hatchling project configuration
├── src/aie/                # Core assistant package
│   ├── assistant.py        # CLI entry point, REPL, and query coordinator
│   ├── config.py           # Persistent configuration management (~/.config/aie/config.json)
│   ├── knowledge_db.py     # SQLite FTS5 BM25 search engine (optional expanded knowledge)
│   ├── intents.py          # Fast TF-IDF centroid intent classification (100% cov)
│   ├── safety.py           # Hardened deterministic command security gate (100% cov)
│   ├── session.py          # Multi-turn atomic session persistence & sliding window (98% cov)
│   ├── providers.py        # Zero-dep Ollama HTTP streaming, GGUF auto-import & offline backends
│   ├── rag.py              # In-memory lexical retriever with disk caching (93% cov)
│   ├── system_context.py   # Non-destructive parallel diagnostic collector (85% cov)
│   ├── interceptor.py      # Typo interceptor & command-not-found hook
│   ├── profile.py          # User personalization (beginner / elder / advanced)
│   └── knowledge/          # Curated Linux markdown knowledge base
├── scripts/
│   └── benchmark_delay.py  # Latency, delay time & throughput benchmark profiler
└── tests/                  # 256 unit, property, adversarial, and performance tests
```

---

## 🧪 Running Tests & Quality Checks

Run the complete 245-test suite:
```bash
pytest
```

Run test suite with statement coverage:
```bash
pytest --cov=src/aie
```

Run the intensive latency stress suite:
```bash
pytest -v tests/test_intensive_stress.py
```

Run style and static type analysis:
```bash
ruff check .
mypy src/aie
```

---

## 🤝 Contributing & License

Contributions are welcome! Please review [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md) before submitting pull requests.

Distributed under the **MIT License**. See [LICENSE](LICENSE) for details.
