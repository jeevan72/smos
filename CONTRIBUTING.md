# Contributing to AIE

Thank you for your interest in improving `aie`. We welcome contributions from developers of all backgrounds. Because `aie` executes system commands and acts as an administrative assistant on Linux hosts, stability and security are paramount.

Please take a moment to review this document before submitting issues or pull requests.

---

## ⚠️ The Safety-Boundary Invariant (Read This First)

> **CRITICAL SECURITY INVARIANT**:
> **Pull requests must NEVER weaken, bypass, or compromise the safety boundary.**

`aie` guarantees that no user system can be damaged by unconfirmed or AI-hallucinated commands. Every contributor must adhere to the following non-negotiable rules:

1. **Zero LLM-to-Shell Execution**:
   - **No output from any Large Language Model or Small Language Model may ever be passed to a shell or subprocess execution runner.**
   - All executable actions must be parsed and structured deterministically before any model call is initiated. The LLM is strictly an explainer and summarizer.
2. **The Dangerous-Command List Only Grows**:
   - The frozen list of dangerous and mutating commands (`rm`, `dd`, `mkfs`, `wipefs`, `shutdown`, `reboot`, `poweroff`, package managers) may only be expanded. It must never be pruned or made less restrictive.
3. **Mandatory Hypothesis Coverage for Safety Code**:
   - Any modification or addition to `src/aie/safety.py` or command argument parsing **requires comprehensive property-based tests using `hypothesis`**.
   - Tests must prove that arbitrary strings, malformed shell input, metacharacters (pipes `|`, redirects `>`, command substitutions `$()`, backticks, semicolons `;`), and adversarial encodings fail closed into `SafetyLevel.BLOCK`.
4. **Explicit Interactive Confirmation**:
   - The interactive confirmation prompt (`confirm()`) must never be suppressed, bypassed with automatic "yes" flags, or executed in non-TTY environments (`sys.stdin.isatty() == False`).

Any pull request that degrades these protections will be closed immediately.

---

## Development Setup

### Prerequisites

- Linux operating system (Ubuntu, Debian, Fedora, Arch, etc.)
- Python >= 3.10
- `git`
- (Optional) [Ollama](https://ollama.com) installed with `qwen3.5:0.8b` for testing SLM synthesis:
  ```bash
  ollama pull qwen3.5:0.8b
  ```

### Step-by-Step Installation

1. **Clone the repository**:
   ```bash
   git clone https://github.com/jeevan72/aie.git
   cd aie
   ```

2. **Create and activate a virtual environment**:
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   ```

3. **Install editable package with development dependencies**:
   ```bash
   pip install -e '.[dev]'
   ```

4. **Install pre-commit hooks**:
   ```bash
   pre-commit install
   ```

---

## Running Quality Checks & Tests

Before creating a commit or opening a pull request, verify that all tests and static analysis checks pass locally:

### 1. Test Suite (`pytest`)

Run all unit and integration tests:
```bash
pytest
```

Run tests with verbose output:
```bash
pytest -v
```

Run property-based safety tests with Hypothesis:
```bash
pytest tests/ -k safety
```

### 2. Linting & Formatting (`ruff`)

`aie` uses `ruff` for ultra-fast linting and code formatting:
```bash
ruff check .
```

To automatically format files:
```bash
ruff format .
```

### 3. Type Checking (`mypy`)

All source code must pass strict static type analysis:
```bash
mypy src/
```

Ensure no type errors or untyped signatures exist in public interfaces.

---

## Code Style & Standards

- **Formatting**: Enforced by `ruff`. Line length is capped at **120 characters**.
- **Type Annotations**: Type hints are strictly required on all public functions, methods, classes, and module-level variables. Use standard library `typing` and enable `from __future__ import annotations`.
- **Error Handling**: Fail closed on unexpected states. Never swallow exceptions silently without appropriate logging or user notification.
- **Dependencies**: Keep runtime dependencies minimal. The runtime depends only on `rich`, `rapidfuzz`, and `markdown`. Adding new runtime dependencies requires explicit justification and discussion.

---

## Commit Message Convention

`aie` adheres to the [Conventional Commits](https://www.conventionalcommits.org/) specification. Structured commit messages enable automated changelog generation and clear project history.

Format:
```text
<type>(<scope>): <short summary>

[optional body]

[optional footer(s)]
```

### Allowed Types

- `feat`: A new user-facing feature or enhancement.
- `fix`: A bug fix or defect correction.
- `chore`: Maintenance tasks, dependency updates, build tooling.
- `refactor`: Code restructuring without changing observable behavior.
- `docs`: Documentation additions, clarifications, or corrections.
- `test`: Adding missing tests or refactoring test suites.
- `perf`: Performance optimizations.

### Examples

```text
feat(rag): add stem match scoring bonus for document filenames
fix(safety): ensure chained redirect metacharacters fail closed
docs(readme): clarify offline provider usage
test(safety): add hypothesis property test for malformed command tokens
```

---

## Pull Request Process

1. **Branching**:
   - Create a feature or bugfix branch off the latest `main` branch:
     ```bash
     git checkout -b feat/your-feature-name
     ```
2. **Implement Changes**:
   - Write clean, documented code conforming to our style guides.
   - Include unit tests and, where relevant, property-based tests.
3. **Run Checks**:
   - Run `pytest`, `ruff check .`, and `mypy src/`.
   - Ensure the pre-commit hook succeeds cleanly.
4. **Self-Review Checklist**:
   - [ ] Did I preserve the core safety invariant? (No LLM output executed as code).
   - [ ] Are all new public functions and methods fully type-annotated?
   - [ ] Did I write or update tests covering normal paths, edge cases, and error conditions?
   - [ ] Did I update relevant documentation (`README.md`, `ARCHITECTURE.md`, docstrings)?
5. **Open Pull Request**:
   - Submit the PR to `main` on GitHub.
   - Provide a concise description of the problem solved, changes introduced, and confirmation of safety invariant adherence.
   - Ensure all automated GitHub Actions CI workflows pass.
