# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- `ModelProvider` protocol supporting complete answers and token streaming (`stream_answer`).
- `OllamaHTTPProvider` communicating directly with Ollama's local HTTP API (`/api/generate`) with zero third-party dependencies.
- Streaming support in `OllamaHTTPProvider` and `ExtractiveProvider`.
- Hardened `safety.py` boundary: immediate pre-rejection of shell metacharacters (`;`, `&`, `|`, `<`, `>`, `$`, `` ` ``, `\n`, etc.) across all tokens before checking any whitelist.
- Package argument validation: strict sanitization of package names rejecting option injection or embedded delimiters.
- Append-only frozen regression suite (`tests/test_frozen_dangerous_commands.py`) testing 70+ real-world dangerous commands, exploits, and bypass attempts.
- Adversarial property-based testing suite (`tests/test_safety_adversarial.py`) with Hypothesis proving core security invariants across hundreds of randomized permutations.
- 100% statement test coverage achieved on `src/aie/safety.py`.
- Persistent TF-IDF index disk caching (`~/.cache/aie/rag_cache.json`) with mtime invalidation in `rag.py`, delivering sub-millisecond warm loads.
- Parallelized diagnostic checks in `system_context.py` using `ThreadPoolExecutor`.
- `--profile` CLI latency profiling flag for inspecting pipeline stage timings.
- Performance test suite (`tests/test_performance.py`) enforcing <150ms non-LLM and <35ms package fast-path latency budgets.

### Changed
- Refactored `SimpleModeAssistant` to lazily load `rag`, `pagetree`, `system_context`, and `provider` on first access.
- Optimized CLI fast-path: package commands (`aie install <pkg>`, `aie update`) execute immediately without touching knowledge files or AI models.
- Enhanced `aie` shell launcher to forward all command-line arguments and options directly to the Python entry point.
- Replaced subprocess-based `ollama run` with direct HTTP API interaction.

## [0.1.0] - 2026-09-04

### Added
- Initial package skeleton and `src/` layout (`src/aie/`).
- Offline-first terminal assistant CLI launcher (`aie`).
- Deterministic command safety gate (`safety.py`) enforcing `SAFE`, `CONFIRM`, and `BLOCK` policies.
- Fail-closed security design preventing unconfirmed command execution and shell injection.
- TF-IDF intent classification engine (`intents.py`) for package management and troubleshooting routing.
- In-memory lexical RAG retrieval system (`rag.py`) with paragraph-level chunking and stop-word filtering.
- Dual answer providers (`providers.py`): local Ollama model (`qwen3.5:0.8b`) and extractive offline pass-through.
- Read-only system context collector (`system_context.py`) for non-destructive diagnostic fact gathering.
- Command-line typo tolerance and shell interceptor hook (`interceptor.py`).
- User profile detection and persistence (`profile.py`) supporting beginner, elder, and advanced modes.
- Curated Linux markdown knowledge base in `knowledge/` with index routing.
- Continuous Integration (CI) pipeline with automated testing and linting.
- Pre-commit hooks for code formatting, linting, and type verification (`ruff`, `mypy`).
- Documentation scaffolding including `README.md`, `ARCHITECTURE.md`, `CONTRIBUTING.md`, and `SECURITY.md`.
