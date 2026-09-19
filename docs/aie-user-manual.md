# AIE user manual

`aie` is SimpleMode's local AI assistant. It answers questions from local
documentation using the local Qwen model by default.

## How AIE answers a request

```text
Your question
    ↓
Request router
    ├── Package request → show exact Nala command → ask before running
    ├── Help question   → retrieve local guides → Qwen explains them
    └── No guide found  → Qwen gives a general answer
    ↓
Safe response or confirmed action
```

For troubleshooting, AIE may additionally read small current-state facts such
as network routes or disk usage. These checks are read-only. Nothing changes
unless you explicitly confirm a package command.

## Trust boundary

Package requests are classified by deterministic local rules before Qwen is
called. Only a strict, single-package request can reach the package executor,
and the executor fails closed unless it receives an explicit `y` from an
interactive terminal. AIE's Bash typo hook only prints suggestions; it never
executes a suggested command or receives privileges beyond your shell user.

## Start here

Ask one question directly:

```bash
aie hello
aie "How do I connect to Wi-Fi?"
aie "Why is my internet not working?"
aie update                 # Shows Nala update + upgrade and asks once
ocr ~/Pictures/receipt.png      # Extract text anywhere in the system
aie ocr ~/Pictures/receipt.png  # Assistant shortcut
```

Package requests such as `aie install cmake` do not wait for the model. AIE
prefers Nala when it is installed, shows the exact command first, and runs it
only after you answer `y`. Installing Nala itself uses `apt` once as the
bootstrap step.

Start a conversation:

```bash
aie
```

Show the supported commands at any time:

```bash
aie commands
```

Use `aie`, not `/aie`. A leading slash asks Bash to find a literal file at
`/aie`, which is not how installed commands are run.

## What it does

- Retrieves relevant sections from the local SimpleMode knowledge base.
- Uses extra documentation under `/etc/aie/knowledge` automatically when that
  folder exists.
- Collects small, read-only system facts only for troubleshooting questions
  such as a network failure.
- Uses the local `qwen3.5:0.8b` model by default for explanations.

It does not run repairs, install packages, delete files, or change system
settings on its own.

## Offline mode

To use reviewed local written guides without Qwen, run:

```bash
AIE_PROVIDER=offline aie "How do I connect to Wi-Fi?"
```

Qwen is used by default. To make that choice explicit, use:

```bash
AIE_PROVIDER=ollama aie "How do I connect to Wi-Fi?"
```

## Local OCR

SimpleMode includes a local Tesseract integration for reading text from image
files. It does not upload the image. The default language is English; use
installed language data and `+` to combine languages:

```bash
ocr ~/Pictures/receipt.png
ocr ~/Pictures/notes.png --ocr-lang eng+deu --ocr-psm 6
```

The OCR command requires the `tesseract-ocr` system package and the
`pytesseract` Python dependency, both included by the SimpleMode installers.

## Add your own operating-system knowledge

Create Markdown, text, or reStructuredText files below `/etc/aie/knowledge`.
For example:

```text
/etc/aie/knowledge/
  distro/
  commands/
  packages/
  networking/
  troubleshooting/
  policies/
```

The files are read only when a question needs them. There is no always-running
database service to manage.

## Useful examples

```bash
aie "How do I enable SSH?"
aie "Why is Wi-Fi not working?"
aie "How do I safely update this computer?"
aie "Explain file permissions in simple words"
```

## Package command reference

```bash
aie install <package>   # Install one package with Nala
aie remove <package>    # Remove one package with Nala
aie purge <package>     # Remove package and its settings with Nala
aie update              # Run Nala update, then Nala upgrade
```

Each changing action displays its exact command and requires an explicit `y`.
The first installation of Nala itself uses `apt` as a one-time bootstrap.

## If the model is missing

Install the configured local model once:

```bash
ollama pull qwen3.5:0.8b
```

Then try the `aie` command again. The offline mode remains available without a
model.
