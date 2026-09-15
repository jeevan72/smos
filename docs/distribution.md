# Packaging and Distribution

## Knowledge Tiers

1. **Core, always bundled:** curated Markdown guides and `index.json` under `aie/knowledge`. Wheels, source archives, Debian packages, and standalone binaries include these. No model or downloaded database is needed for `aie --provider offline "how to connect to wifi"`.
2. **Local expansion, opt-in:** `aie --index-mandb` indexes the manual pages installed on this machine. Record counts depend on the system. `aie --add-data /path/to/data.jsonl` imports your own records. Neither action implies a large database ships with AIE.
3. **Release knowledge pack, optional:** a separately built, reviewed SQLite FTS5 `.db.gz` asset. A release operator must actually build and host it before configuring downloads. Models are a separate, optional download managed by Ollama.

`*.db`, `*.db.gz`, SQLite sidecars, and Python/test caches are excluded from wheel and sdist. Core guides are not excluded. User knowledge/configuration and models do not belong inside the application venv.

## User Installation

Requires Python 3.10+ with `venv` and pip support. Debian/Ubuntu may require the `python3-venv` system package. The installer never runs sudo or installs system packages.

```bash
# From a reviewed checkout: install that checkout, including its bundled knowledge.
bash install.sh
# Isolated prefix; no shell configuration changes or interactive prompts.
bash install.sh --prefix "$HOME/aie-test" --no-modify-path --non-interactive
# Explicit local indexing, not the interactive application configuration wizard.
bash install.sh --setup --non-interactive
# Explicit consent to a model download; requires an existing, running Ollama.
bash install.sh --pull-model qwen3.5:0.8b
```

When run from a downloaded standalone script or piped into `bash -s --`, the installer uses the latest stable `aie` version available on PyPI (pip's normal non-prerelease selection). It does not assume the current working directory is a checkout, download Git HEAD, or claim a PyPI release exists. Installation fails visibly if the package cannot be resolved. Review an installer before executing it; the supported piping form is `curl <reviewed-installer-url> | bash -s -- --non-interactive`, with your actual reviewed HTTPS URL, not a promised hosting endpoint.

The default prefix is `~/.local`; the only installation payload is `PREFIX/share/aie/venv` with a matching `PREFIX/bin/aie` symlink. The venv is ownership-marked. The installer refuses to overwrite foreign launchers or unmarked venvs, including older installs: inspect and relocate those yourself before retrying. `--dev` uses local source only. For pipx users, run `pipx install .` separately; this installer manages its own venv, not pipx environments.

Unless `--no-modify-path` is used, an exactly quoted, idempotent PATH line is appended to `~/.profile`, `~/.bashrc`, and the Zsh startup file when applicable. Open a new shell or use the printed line. Paths with spaces, apostrophes, dollar signs, and backticks are quoted literally; root, colon, and newline prefixes are rejected. Fish configuration is not modified. A custom prefix does not redirect application data: use a temporary `HOME` and `AIE_KNOWLEDGE_DB` as well when testing setup in full isolation.

Interactive indexing/model prompts default to no and expire after 30 seconds. Piped/noninteractive runs never prompt. `--setup` explicitly consents only to local manual-page indexing. Ollama availability is checked with a five-second limit; AIE never installs or starts its daemon. Model pulling requires `--pull-model` or an affirmative terminal response. External operations have deadlines (venv 2 minutes, pip 15 minutes, indexing 10 minutes, pull 30 minutes); stdin is disconnected so a child cannot consume a piped installer. Long pulls can be continued explicitly using Ollama directly.

```bash
bash install.sh --prefix "$HOME/aie-test" --uninstall
```

Uninstall removes only the matching launcher and ownership-marked venv. It preserves `~/.local/share/aie/knowledge.db`, caches, sessions, configuration, custom knowledge, and startup files (including PATH entries). It does not run application cleanup hooks. Debian/pipx installations should instead be removed with the tool that installed them.

## Python Packages

Runtime Python dependencies are Rich and RapidFuzz, not the unrelated `markdown` package; Rich supplies its own Markdown renderer. Minimums match packages available in Debian 12 (Rich 13.3.1, RapidFuzz 2.13.7); newer versions are also supported. This is not a zero-dependency application.

Pre-provision `build` and `hatchling`, then build without dependency downloads:

```bash
python3 -m build --no-isolation
```

An offline installer additionally needs locally available runtime/build wheels, for example `PIP_NO_INDEX=1 PIP_FIND_LINKS=/path/to/wheelhouse bash install.sh --non-interactive`. Build isolation requires Hatchling in that wheelhouse too. The installer does not upgrade pip/setuptools or download models as an implicit installation step.

## Debian Package

```bash
bash scripts/build_deb.sh
dpkg-deb --info dist/aie_0.1.0-1_all.deb
dpkg-deb --contents dist/aie_0.1.0-1_all.deb
# On a target machine, dependency resolution may require configured apt repositories:
sudo apt install ./dist/aie_0.1.0-1_all.deb
```

The build needs only Python and `dpkg-deb`; it does not install anything or access the network. Stable project `X.Y.Z` maps to Debian `X.Y.Z-1`; prereleases deliberately require an explicit future mapping. `Architecture: all` is appropriate because the payload is Python and text; the distro supplies native RapidFuzz for the host architecture. Dependencies are `python3 (>= 3.10)`, `python3-rich (>= 13.3.1)`, and `python3-rapidfuzz (>= 2.13.7)`, targeting Debian 12+ and Ubuntu releases with those versions in enabled repositories. `man-db` is suggested, not required for core queries.

The `/usr/bin/aie` launcher uses `/usr/bin/python3 -I` and `/usr/share/aie`. It never creates a venv or invokes pip/network bootstrapping at runtime. Optional application providers/download commands can still access the network when requested; select `--provider offline` for offline queries. There are no maintainer scripts or automatic indexing/model pulls. The package includes `man aie`, Bash flag completion, and a scalable terminal icon; it does not register a desktop application.

## Standalone Binary

Pre-provision `aie[binary]` (including PyInstaller) in a build venv, then:

```bash
bash scripts/build_binary.sh
./dist/aie --version
./dist/aie --provider offline "how to connect to wifi"
```

The script downloads nothing and fails clearly if build dependencies are absent. The one-file binary bundles Python, runtime libraries, and core knowledge, not user databases or models. Build and test separately for each CPU architecture and libc family/version. PyInstaller does not cross-compile and a glibc build is not a musl/Alpine build. Use the oldest supported glibc baseline and test newer target systems; native libraries may still depend on system components. One-file extraction also requires a writable, executable temporary directory. Label release assets with version, OS, architecture, and libc baseline, rather than claiming a universal Linux binary.

## Runtime Tuning

Ollama defaults to 500 generated tokens for explanations and 128 for `-c` code/command requests.
Use `AIE_NUM_PREDICT` and `AIE_CODE_NUM_PREDICT` (positive integers) to change these caps.
Long scripts may require a higher code limit; a token cap is not a latency guarantee.
`AIE_KEEP_ALIVE` defaults to `5m` and controls Ollama's model residency between turns.
Markdown/Syntax load only for rendering, and live output construction is capped at 15 updates/second with a final flush.
History uses `$XDG_STATE_HOME/aie/history` (default `~/.local/state/aie/history`), importing an existing legacy history file on first use.

## Release Assets

```bash
# Small, real core-only SQLite pack; prints actual sizes/count/hash.
python3 scripts/build_knowledge_pack.py
# Optional expanded snapshot, only from a database approved for redistribution:
python3 scripts/build_knowledge_pack.py --database /path/to/reviewed.db --output dist/knowledge-expanded.db.gz
```

The stdlib-only builder takes a consistent SQLite backup (including committed WAL data), exports only `docs(title, content, source, url)` into the downloader's FTS5 schema with source/URL unindexed, checks integrity, compacts it, and uses gzip with a fixed timestamp. It refuses to overwrite outputs and writes a `.gz.json` manifest with actual database bytes, compressed bytes, record count, and SHA-256. The default is only the curated core guides, not a claimed 57,000-record corpus. Expanded database records may contain private data: review all contents, provenance, licensing, and redistribution rights before release. Do not publish a user's cache by default.

Release operators must upload the actual `.db.gz` and manifest/checksum to a GitHub release, verify them, then configure `AIE_KNOWLEDGE_PACK_URL` to the real HTTPS GitHub release asset URL for the optional download flow. The database downloader currently accepts `https://github.com/OWNER/REPO/releases/download/TAG/ASSET.db.gz` (or `releases/latest/download/ASSET.db.gz`), with HTTPS-only redirects. Replace every placeholder with a real uploaded asset; this is not a hosted default. Set `AIE_KNOWLEDGE_PACK_SHA256` to the manifest's compressed-byte SHA-256 to pin its content. Consult `aie --help` for the download command exposed by the installed version. Unset configuration leaves core/local knowledge usable without a download. Do not silently fetch a pack during installation, a query, or `.deb` launch. This repository's packaging scripts neither publish assets nor assert that any hosted pack is currently available.

For each release, inspect wheel/sdist contents for core guides and absence of databases, inspect Debian control/files, and smoke-test the binary on its labeled platform. Publish measured sizes and checksums from the built artifacts, not estimates. CI/release upload automation and signing are deliberately not configured by these local-only build scripts.

## Measured Limits

Development-host measurements (Linux x86_64, Python 3.14, September 2026) are not portable guarantees:

| Check | Observed result |
| --- | --- |
| Wheel with core guides, no database | About 89 KiB |
| Cold assistant import, 10-process run | 48 ms mean, 58 ms p95; higher under build load |
| Complete `python -m aie.assistant --version` invocation | 96 ms in one shell timing |
| Cached FTS5, 8,000 synthetic records | 0.125 ms p95 |
| Local indexing, 8,780 installed manual pages | 11.58 seconds, 57.78 MiB |
| Existing 65,999-record database, optimized on a backup | 207.29 to 187.96 MiB, no rows removed |

The proposed 2-second indexing, 20 MiB local index, 100 MiB full database, and
50 ms complete startup targets are not achieved by these measurements.
Compaction does not remove document content; additional size reductions would
require deliberate corpus pruning or a different storage strategy. The original
user database was not modified during measurement. The 18 KiB sample gzip asset
contains only nine bundled guides, not the extended Debian corpus. A reviewed
extended pack still needs to be built, licensed for redistribution, and published.
