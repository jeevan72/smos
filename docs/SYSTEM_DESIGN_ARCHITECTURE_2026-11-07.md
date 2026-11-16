**SimpleMode OS and AIE — system design, architecture, implementation methods**

Reviewed on 7 November 2026. This describes the files in `/home/j/Desktop/smos`, including current uncommitted and untracked implementation work. SMOS records HEAD `6bf6c44` and standalone AIE records HEAD `5274dde`, both from 19 September 2026; neither commit alone represents the reviewed working tree. Graphify supplied the initial component map, followed by direct source inspection. Performance and test numbers below come from retained reports; the suites were not rerun for this document. No application code was changed.

**1. System purpose and boundary**

SimpleMode is an Ubuntu-based desktop distribution project whose custom functionality runs mainly in user space. Ubuntu supplies the kernel, drivers, system services, GNOME, package infrastructure and hardware integration. The project adds adaptive setup, a desktop Hub, curated application installation, local assistance, documentation retrieval, accessibility preferences, branding and supporting utilities. Cubic and the chroot setup script provide the reference image customization workflow.

The architecture is a collection of modular local applications with shared files and operating-system interfaces. Most interactions happen through Python calls, subprocess argument vectors, JSON/TOML/Markdown files and desktop application actions. Optional model inference talks to Ollama. An optional MCP subprocess exposes read-only assistance to external AI clients. A separate Rust prototype uses a Unix socket. There is no central cloud control plane, distributed application database or required background vector database in the main assistant design.

Graphify's `graphify-out/` is a development knowledge graph used to navigate this repository. It is separate from the assistant's runtime document retrieval. The assistant does not use this graph as its RAG database.

Reference: [image customization](/home/j/Desktop/smos/smos/debian/cubic-config.md:1), [SMOS assistant composition](/home/j/Desktop/smos/smos/assistant/assistant.py:456).

**2. Logical component architecture**

```mermaid
flowchart TB
    User[User]
    User --> Setup[GTK4 onboarding or terminal wizard]
    User --> Hub[SimpleMode Hub]
    User --> OSCLI[SMOS assistant CLI]
    User --> AIE[Standalone AIE CLI and REPL]
    User --> Media[OCR and dictation tools]

    Setup --> Profile[Validated local profile]
    Setup --> Desktop[GNOME desktop adapter]
    Hub --> Desktop
    Hub --> Packages[Curated package transactions]
    Packages --> Auth[Polkit or sudo]
    Auth --> PM[APT or explicit Pacman backend]

    OSCLI --> Route[Deterministic request routing]
    Route --> Actions[Package plans and safety gate]
    Route --> Knowledge[PageTree and lazy LocalRag]
    Route --> Facts[Read-only diagnostic collector]
    Knowledge --> Guides[Local guides and explicit lessons]
    Knowledge -. optional .-> Hybrid[BM25 and local embeddings]
    Knowledge -. optional index build .-> RustIndex[Rust PyO3 extension]
    Route --> Answer[Extractive or Ollama answer provider]
    Knowledge --> Answer
    Facts --> Answer

    AIE --> AIERoute[AIE routing and richer local retrieval]
    AIERoute --> SQLite[Optional SQLite FTS5 knowledge]
    AIERoute --> Sessions[Conversation JSON files]
    AIERoute --> AIEProvider[HTTP streaming model providers]

    Host[External MCP host] --> MCP[Opt-in stdio MCP server]
    MCP --> Knowledge
    MCP --> Facts

    Answer --> Ollama[Local Ollama runtime]
    AIEProvider --> Ollama
    AIEProvider -. configured API .-> API[OpenAI-compatible endpoint]
    Media --> Tesseract[Local Tesseract]
    Media --> Speech[Speech Note or local speech backend]
```

The two assistant paths are deliberately drawn separately: they share ideas and some duplicated modules, but they are not one interchangeable implementation.

**3. Repository topology and entry points**

| Implementation | Responsibility | Actual entry path and status |
| --- | --- | --- |
| `smos/` | Distribution integration, Hub, onboarding, OS assistant, tools and image setup | Primary SimpleMode product tree |
| `smos/assistant/` | OS-focused deterministic actions, guides, RAG, diagnostics, OCR and MCP | Invoked by SMOS launchers |
| `aie/src/aie/` | Independently packaged terminal assistant, conversations, model switching, HTTP streaming and expanded knowledge | Standalone AIE entry point |
| `smos/vendor/aie/` | Retained copy of standalone AIE | Exists and has its own tests; SMOS's main `aie` launcher does not select it |
| `smos/crates/rag-native/` | Optional Rust index-construction extension | Called by Python LocalRag when selected |
| `smos/crates/aie-daemon/` | Unix-socket Ollama streaming prototype | Separate binary and client path |
| `smos/native/` | C++17 streaming CLI, system information tool and C ABI helpers | Separate native targets |
| `smos/tools/`, `smos/training/` | Benchmarks, readiness checks, desktop tools, dictation and experiments | Explicit utility invocations |

The similarly named commands have different defaults:

| Invocation | Engine | Provider selection |
| --- | --- | --- |
| SMOS `simplemode-assistant` | `smos/assistant/assistant.py` | Defaults to `offline` unless passed a provider |
| SMOS `aie` shell launcher | Same OS assistant | Sets `AIE_PROVIDER`, defaulting to `ollama` |
| Standalone `aie/aie` launcher | `aie.assistant` | Sets provider to `AIE_PROVIDER` or `ollama` |
| Standalone package entry point | `aie.assistant:main` | CLI/configuration logic applies |
| Native CLI / Rust streamer | Separate compiled implementations | Direct Ollama path with its own fixed model settings |

The SMOS Ollama model constant is `qwen3.5:0.8b`. The native streaming implementations use `qwen2.5-coder:3b`. An older README's statements about one universal provider, model or context window do not describe all these entry points.

Sources: [SMOS launcher](/home/j/Desktop/smos/smos/aie:19), [generated launchers](/home/j/Desktop/smos/smos/install.sh:436), [OS provider defaults](/home/j/Desktop/smos/smos/assistant/providers.py:10), [standalone packaging](/home/j/Desktop/smos/aie/pyproject.toml:1), [standalone wrapper](/home/j/Desktop/smos/aie/aie:17).

**4. Design patterns and why they are used**

The system uses layers: presentation, request orchestration, domain decisions, adapters and persistence. GTK widgets and Rich terminal rendering sit above decision functions; package, desktop, model and diagnostic adapters perform external work. Immutable dataclasses describe profiles, transactions, retrieval chunks and safety decisions. This keeps many decisions testable without a real GUI, package manager or model.

Provider interfaces allow reviewed document output and optional generation to share the same orchestration. Injected runners and confirmation functions make tests independent of host mutations. Expensive retrieval/model components initialize lazily. Persistent caches avoid rebuilding unchanged work. Native acceleration crosses the Python/Rust boundary once per index build, reducing boundary overhead. Optional dependencies fall back to the lightweight lexical path with an observable backend/reason.

Privilege is kept at specific action boundaries: the desktop application remains an ordinary user process, while a reviewed package transaction requests elevation. Generated model text has no automatic execution path into that transaction executor. This is deterministic orchestration with optional generation; the main implementation is not an unrestricted autonomous repair agent.

**5. Adaptive onboarding and desktop Hub**

GTK4 onboarding captures experience mode (`elder`, `beginner`, `advanced`), desktop style (`windows`, `macos`, `linux`), selected software and high contrast. The terminal wizard supports recovery or environments without usable GTK. These options configure presentation and assistance; they are not separate kernels or independent operating systems.

The `Profile` dataclass validates values, schema version, software identifiers and boolean fields. It stores JSON in `~/.config/simplemode/profile.json` and writes a limited compatibility profile to `~/.simplemode-profile`. Writes use a private temporary file, flush, `fsync`, mode `0600` and atomic replacement. Legacy values are parsed as data rather than sourced as executable shell.

The `DesktopAdapter` translates preferences into GNOME settings and extension operations. It detects the actual desktop, records a snapshot, applies changes and supports restoration. Its snapshot lives in `~/.local/state/simplemode/desktop-snapshot.json`. GNOME preset application rejects unsupported desktops such as Hyprland and Sway. Separate Hyprland utilities/configuration support the development desktop; they do not make the GNOME adapter universal.

The Hub supplies Home, Apps, Install software, Settings and Help views. It is a resident, single-instance `Gtk.Application`: windows are built lazily, close hides them, and application actions support background startup, toggle, shortcuts and quit. This keeps desktop actions warm; it is distinct from the assistant's on-demand retrieval behavior. Slow package/settings work is moved off the GTK event thread and completion is marshalled back through `GLib.idle_add`. Busy state and transaction guards prevent repeated confirmation from starting duplicate installations. Responsive layout helpers and scrolling address narrow windows, while high contrast is stored as a real preference.

Onboarding uses a four-step stack: Mode → Layout → Software → Review. Elder mode applies text scaling `1.25` and a 48-pixel cursor; other modes use `1.0` and 24 pixels. Shared GNOME defaults include disabled animations, keyboard repeat delay/interval of 250/20 ms, edge tiling and Super+S/Super+D help/Hub shortcuts. Unrelated custom bindings are preserved. Settings buttons can launch native desktop panels or focused external tools asynchronously even when GNOME preset application is unsupported.

The settings transaction is validate → detect prerequisites → persist snapshot → apply settings → install selected software → save profile → commit snapshot deletion. Existing pending snapshots prevent overlapping transactions. Failure attempts desktop restoration and retains a snapshot when restoration fails. This does not uninstall packages already installed, and the two profile files are individually atomic rather than one multi-file atomic transaction.

Sources: [profile contract and persistence](/home/j/Desktop/smos/smos/onboarding/profile.py:19), [desktop adapter](/home/j/Desktop/smos/smos/onboarding/desktop.py:29), [Hub](/home/j/Desktop/smos/smos/onboarding/hub.py:1), [layout helpers](/home/j/Desktop/smos/smos/onboarding/layout.py:1).

**6. Curated application installation**

Applications come from reviewed TOML catalogues rather than model-generated package-manager arguments. Each record includes an ID, display information, backend, package, installation probe and selection behavior. The planner excludes installed/built-in items and emits a typed transaction.

Package names must match `[A-Za-z0-9][A-Za-z0-9.+_-]*`, preventing option strings from being mistaken for packages. The backend constructs fixed argument vectors: APT uses `apt-get install -y`, and explicit Pacman support uses `pacman -S --needed --noconfirm`. The GUI requests authorization through `pkexec`, with defined sudo/root fallbacks. The child's output is streamed and its exit status determines success.

GNOME Software is the broader application-store integration for APT/Snap/Flatpak and downloaded package review. The curated Hub transaction layer itself implements APT/Pacman; it is not a custom universal solver for all formats. Pacman and a separate Arch catalogue exist, but a complete Arch image profile is absent from this checkout.

Sources: [catalogue and transaction implementation](/home/j/Desktop/smos/smos/onboarding/software.py:20), [Ubuntu catalogue](/home/j/Desktop/smos/smos/onboarding/catalog.toml:1), [Arch catalogue](/home/j/Desktop/smos/smos/onboarding/catalog-arch.toml:1).

**7. OS assistant request lifecycle**

`SimpleModeAssistant.process()` follows a fixed sequence:

1. Parse exact control commands such as quit/topics/commands.
2. Handle explicit `learn` or `teach` document updates.
3. Propose conservative spelling corrections and obtain acceptance.
4. Classify intent; answer greetings, thanks and reviewed quick definitions locally.
5. Parse strict package plans. Broad package language that fails strict parsing receives clarification.
6. Select a `simple`, `rag` or `system` route.
7. Retrieve relevant local passages; collect current diagnostic facts only for system routes.
8. If evidence is absent, try PageTree topic lookup.
9. Render an extractive or selected model answer, ambiguity message or no-match result.
10. Record per-turn route, sources, confidence/status and corrections in in-process history.

The rule-based package detector and TF-IDF classifier are different mechanisms. The former detects action-related language; the latter selects broad help categories using small, reviewable example sets. A stricter package parser alone may produce executable argument vectors.

`RagRouter` is also distinct from the classifier: troubleshooting words select `system`, knowledge question words or more than three distinct words select `rag`, otherwise `simple`. Explicit learned documents may still be consulted for simple turns. General RAG loads only when needed, avoiding its cost for greetings and deterministic actions.

Sources: [request pipeline](/home/j/Desktop/smos/smos/assistant/assistant.py:551), [package classification and TF-IDF](/home/j/Desktop/smos/smos/assistant/intents.py:21), [RAG routing](/home/j/Desktop/smos/smos/assistant/rag.py:335).

**8. Intent classification and PageTree methods**

The TF-IDF intent classifier tokenizes text, normalizes Wi-Fi spelling, removes stopwords, computes smoothed inverse document frequency and constructs normalized vectors for each category. A query is compared to category centroids using cosine similarity. A score below `0.18` becomes `unknown`. This is a small local statistical classifier, not an LLM or a pretrained transformer.

Its inverse document frequency is:

`idf(t) = ln((N + 1) / (df(t) + 1)) + 1`

PageTree is a weighted topic/document lookup despite its name. The OS version scores topic matches (+6), exact keyword matches (+4), partial keyword matches (+1), body matches (+0.5) and matching intent (+3), normalized by query size. Confidence depends on score and separation from the runner-up: high requires score at least 3 and margin at least 0.75; medium requires at least 1.5 and 0.35. Ambiguous results are exposed to the user.

Source: [classifier](/home/j/Desktop/smos/smos/assistant/intents.py:56), [PageTree implementation](/home/j/Desktop/smos/smos/assistant/assistant.py:356).

**9. Default SMOS lexical retrieval**

The default retrieval engine is `lexical`. `LocalRag` discovers local Markdown, text and reStructuredText files, rejects duplicate/escaped resolved sources, and forms paragraph-aware chunks of up to 220 words. It stores sparse normalized TF-IDF vectors, filename tokens, learned-document flags and inverted postings. Query terms select the candidate set through postings, so every search need not score every chunk.

For eligible candidates the OS scorer is:

`score = cosine(query, chunk) + 0.2 × filename_matches + 0.35 × matching_learned_chunk`

The learned bonus applies to an already matching passage. Results below `max(0.08, 0.35 × best_score)` are removed, stable ordering is retained, and the default output contains three chunks. Scores are relevance heuristics rather than calibrated probabilities.

The version-2 disk cache stores chunks, IDF, features and postings. Its signature includes roots, chunk settings, Unicode version and file identity/timestamps/sizes. It validates structure and numeric values, caps input at 64 MiB and uses atomic replacement. A corrupt/unwritable cache does not prevent retrieval. A source change during construction prevents caching a misleading snapshot.

Source: [LocalRag construction](/home/j/Desktop/smos/smos/assistant/rag.py:49), [search formula](/home/j/Desktop/smos/smos/assistant/rag.py:290), [cache signature](/home/j/Desktop/smos/smos/assistant/rag.py:160).

**10. Newer standalone AIE retrieval and expanded knowledge**

Standalone AIE contains a more advanced retriever than SMOS's OS assistant and the vendored AIE copy. It adds conservative vocabulary variants, heading ancestry, code/table-preserving chunks, prose overlap of up to 24 words, precomputed BM25 weights, filename/heading labels, adjacent-word features and stronger evidence coverage.

Its current ranking formula is:

`0.5 × BM25/(BM25+2) + 0.3 × cosine + 0.2 × coverage + 0.15 × label_coverage + 0.05 × phrase_overlap`

IDF-weighted coverage normally must reach `0.65`, relaxed to `0.35` for filename matches. The final relevance cutoff is `max(0.20, 0.55 × best_score)`. It deduplicates normalized content and handles explicit alternatives conservatively. A version-5 disk cache invalidates changed source snapshots, and an index-local LRU holds 128 queries; oversized queries bypass that query cache. Fenced code and tables can exceed the nominal prose chunk budget to preserve meaning.

AIE also supports SQLite FTS5 knowledge. Its `docs` table contains `title`, `content`, unindexed `source` and unindexed `url`. Explicit manual indexing/JSONL imports write transactionally with WAL; ordinary retrieval is read-only. Search tries AND before OR and prioritizes exact/manual titles and manual sources before FTS rank. A bounded eight-reader LRU, lock and database/WAL identity checks invalidate changed files. Read connections use `mode=ro`, `query_only=ON` and `trusted_schema=OFF`.

Standalone orchestration first handles controls, corrections, deterministic answers and package requests. Code/creation requests can bypass local knowledge when a model is selected. Otherwise its fallback sequence is Markdown RAG → PageTree → host SQLite → optional expanded SQLite → ambiguity/no-match offline or model response. Separate databases retain priority instead of comparing incompatible FTS scores. New relevance guards reject loose manual matches and keep system-call manuals out of ordinary terminal-file questions. One-shot, piped-input and interactive modes share the assistant; piped input is capped at 32,768 characters.

Host manual knowledge and an optional expanded pack remain separate. The pack is explicitly downloaded from a configured HTTPS release asset with size/schema checks, optional checksum pinning and atomic installation. Normal questions do not create databases or download knowledge. There is no basis for asserting that every installation ships 57,000 records.

Sources: [standalone index](/home/j/Desktop/smos/aie/src/aie/rag.py:118), [chunking](/home/j/Desktop/smos/aie/src/aie/rag.py:264), [ranking](/home/j/Desktop/smos/aie/src/aie/rag.py:346), [SQLite schema](/home/j/Desktop/smos/aie/src/aie/knowledge_db.py:158), [database search](/home/j/Desktop/smos/aie/src/aie/knowledge_db.py:494), [pack installation](/home/j/Desktop/smos/aie/src/aie/knowledge_db.py:605).

**11. Optional hybrid retrieval**

Selecting the hybrid engine creates Haystack in-memory BM25 and embedding retrievers. FastEmbed uses `BAAI/bge-small-en-v1.5` on CPU with two threads and batches of 16. Normal requests require local model files; downloading is a separate provisioning operation. This is an in-process index, not a network vector service.

Results merge through equal-weight reciprocal rank fusion:

`RRF(document) = Σ 1 / (60 + rank_in_retriever)`

Fusion deduplicates IDs, validates finite scores, applies keyword/dense eligibility checks, and reconstructs returned source metadata from trusted local chunks. Dense candidates require cosine at least `0.45`. The implementation caps the corpus at 2,000 chunks, vector cache at 32 MiB, vector dimension at 8,192 and candidate count at 6–20. An `RLock` protects initialization and embedding calls.

Missing packages/model files, malformed vectors or query errors produce an explicit `lexical-fallback` backend and reason. Repeated expensive failed initialization waits for reload/restart. The trained lexical policy does not rerank successfully fused hybrid results. Retained October/November runs lacked Haystack and fell back; genuine semantic quality improvement has not been demonstrated by those runs.

Sources: [retriever selection](/home/j/Desktop/smos/smos/assistant/retrieval.py:12), [hybrid methods](/home/j/Desktop/smos/smos/assistant/hybrid_rag.py:24), [retained comparison evidence](/home/j/Desktop/smos/smos/docs/benchmarks/audit-2026-11-07/quality.json:1).

**12. Answer providers, conversation state and terminal rendering**

The OS assistant's `AnswerProvider` interface accepts question, context and mode. `ExtractiveProvider` returns supplied context. Its optional Ollama implementation runs the Ollama CLI with `--think=false`, a 90-second timeout and a prompt separating context as data. Provider failures can return available local evidence with an error indication. Prompt instructions constrain behavior, but do not mathematically guarantee generated factuality.

Standalone AIE's provider interface also supports streaming and conversation history. Its Ollama implementation uses standard-library HTTP `/api/generate` and NDJSON streaming, temperature `0.2`, disabled thinking, configurable budgets and a default 2,048-token context setting. An optional OpenAI-compatible `/chat/completions` backend supports SSE, a configurable URL and credentials. Thus configured standalone AIE may contact a remote service; offline operation depends on provider selection. Local GGUF registration uses a temporary Modelfile and `ollama create`.

AIE model precedence is CLI, `AIE_MODEL`, config JSON, `OLLAMA_MODEL`, then compiled default. Configuration lives under XDG config or `~/.config/aie/config.json`. Interactive recommendations read RAM and NVIDIA VRAM using simple heuristics; they are not benchmark results or automatic model downloads.

Standalone conversations are JSON files under XDG cache or `~/.cache/aie/sessions/`. IDs are validated and writes are atomic. A six-message default history window limits prompt context, while full transcripts remain stored. This differs from SMOS's in-process turn history and explicit lesson documents.

Newer terminal rendering uses compact panels, literal dynamic labels, constrained widths, single-code-fence syntax highlighting, preservation of mixed Markdown, ASCII fallback prompts and an amber shell preview. Streaming redraws are throttled to 15 Hz with a final refresh; noninteractive output avoids expensive live terminal layout. Both active AIE REPL copies are assistant-first: explicit `!command` requires confirmation before Bash execution. That explicit user shell remains a normal user shell, not a sandbox.

Sources: [OS providers](/home/j/Desktop/smos/smos/assistant/providers.py:13), [AIE HTTP provider](/home/j/Desktop/smos/aie/src/aie/providers.py:102), [optional API provider](/home/j/Desktop/smos/aie/src/aie/providers.py:259), [sessions](/home/j/Desktop/smos/aie/src/aie/session.py:18), [rendering](/home/j/Desktop/smos/aie/src/aie/rendering.py:122), [explicit shell entry](/home/j/Desktop/smos/aie/src/aie/repl.py:201).

**13. Safety and execution boundaries**

Reviewed package plans are separate from generated prose. The action executor previews each fixed argument vector, calls a deterministic `SAFE` / `CONFIRM` / `BLOCK` evaluator, requests affirmative consent and runs subprocesses without a shell. It stops on a failed command. Invalid package shapes, shell composition and unrecognized privileged commands are rejected. Non-TTY or malformed confirmation defaults to refusal.

Read-only diagnostic commands come from an allow-list. MCP cannot invoke arbitrary commands or apply repairs. Model output is rendered as an answer rather than interpreted as a transaction. Shell typo corrections are proposals requiring acceptance. The explicit standalone `!` path is a separate user-requested execution surface with confirmation and normal user privileges.

These are practical boundaries, not proof that every generated answer is safe. In particular, context prompts and the AIE provider's use of general knowledge are different guarantees from deterministic execution filtering. User-authored learned documents retain their provenance as lessons and are not independently verified merely because they were saved.

Sources: [OS safety evaluator](/home/j/Desktop/smos/smos/assistant/safety.py:23), [OS package executor](/home/j/Desktop/smos/smos/assistant/assistant.py:669), [AIE safety](/home/j/Desktop/smos/aie/src/aie/safety.py:71).

**14. Diagnostic collection and MCP integration**

`SystemContextCollector` gathers a small current snapshot. Base facts are kernel, root-disk usage and OS release; network questions add addresses, routes and DNS; service questions add failed services; performance questions add memory, load and CPU process information. Commands use fixed argv, four-second subprocess deadlines and returned text capped at 4,000 characters. OS-release text is capped at 2,000. Up to six worker threads run independent commands while output order stays deterministic. Errors become `unavailable`. Returned text is truncated after capture; this is not a streaming hard cap on subprocess memory.

The optional MCP server runs over stdio and requires SDK major version 2. It exposes `search_help`, `get_system_diagnostics` and `investigate_issue`; resources expose the knowledge index and path-validated named guides, and a prompt describes troubleshooting. Searches accept at most 500 characters and 1–5 results. Large resource/workflow replies cap at 20,000 characters. MCP does not select a model provider; the host decides how to use or transmit returned evidence.

The issue workflow is retrieve → inspect → explain → propose verification. It supplies evidence, not a repair execution loop. Stdout is reserved for SDK protocol framing; diagnostic messages use stderr. When a sandbox blocks socketpair wakeups, a narrowly activated selector with at most 50 ms sleep prevents event-loop stalls while the SDK retains protocol ownership.

Sources: [collector](/home/j/Desktop/smos/smos/assistant/system_context.py:26), [MCP SDK guard](/home/j/Desktop/smos/smos/assistant/mcp_server.py:12), [tool definitions](/home/j/Desktop/smos/smos/assistant/mcp_server.py:56), [stdio compatibility](/home/j/Desktop/smos/smos/assistant/mcp_server.py:157).

**15. Native implementations and performance roles**

The optional Rust PyO3 extension builds term counts, IDF, normalized features and postings in one call, releasing the interpreter lock during native work. Python keeps source discovery, chunking, Unicode casefold and all query scoring. Automatic selection tries Rust only on an uncached corpus of at least 256 KiB. Cache hits avoid rebuilding/import cost. Explicit Rust selection fails clearly when unavailable; automatic mode preserves Python operation. The build tool stages and validates the extension, records source/binary hashes and atomically replaces a verified binary. Installer building is opt-in through `SMOS_BUILD_RAG_NATIVE=1`.

The separate Rust daemon is a thread-per-client Unix-socket proxy to Ollama: four concurrent clients, 64 KiB query bound, 1 MiB response-line bound and 90-second idle timeout. Socket selection is `$XDG_RUNTIME_DIR/aie.sock` or `/tmp/aie_<uid>.sock`; stale sockets are handled and clients can fall back to direct TCP. It uses fixed model settings and manual HTTP/JSON parsing. It does not implement the full Python assistant's retrieval/actions/safety pipeline.

The native Makefile builds C++17 `smos-fetch-bin`, `aie-native` and `libaie_core.so`. The core exports C ABI classification helpers, but no Python call sites were found. The native CLI forwards prompts to Ollama, including detected package language; it is not the approved deterministic executor. Both streaming prototypes count response chunks for their displayed token statistics, so those counters are not verified model-token throughput.

Sources: [Rust extension](/home/j/Desktop/smos/smos/crates/rag-native/src/lib.rs:103), [native build tool](/home/j/Desktop/smos/smos/tools/build_rag_native.py:16), [Rust daemon](/home/j/Desktop/smos/smos/crates/aie-daemon/src/main.rs:13), [C++ build targets](/home/j/Desktop/smos/smos/native/Makefile:1).

**16. OCR and speech tools**

OCR is entirely local Tesseract image-to-text. It validates the file, language-code syntax, segmentation mode 0–13 and a positive finite timeout. It uses `pytesseract` when present, otherwise calls the installed Tesseract executable with argv. This fallback keeps OCR available without the optional wrapper. Extracted text is output data; OCR does not require an LLM.

Speech has two related surfaces. The general dictation adapter prefers existing native Speech Note (`dsnote`), then its installed Flatpak. Explicit file transcription uses whisper.cpp and a local model with validated mono, 16-bit, 16 kHz PCM WAV input, temporary output and a timeout. The nerd-dictation typing adapter is restricted to X11 and rejects its default typing flow on Wayland.

SimpleMode Voice is a GTK3 indicator/overlay with tray and supported GtkLayerShell integration. Its state machine is idle/error → recording → processing → idle/error. `pw-record` captures local 16 kHz mono s16 PCM; a preview worker runs every four seconds over a bounded recent 12-second snapshot. Stop runs full transcription, copies through `wl-copy`, and can paste through `wtype` on supported layer-shell compositors; GNOME uses manual paste. UI updates return through GLib and temporary audio is deleted. Data/model files live under `~/.local/share/simplemode-voice` and a runtime Unix socket carries toggle/status commands. Separate explicit setup builds a pinned whisper.cpp version and verifies the downloaded English model's checksum.

These tools are separate from the assistant request planner. They do not establish a completed speech → arbitrary action → text-to-speech assistant. Runtime transcription does not install packages or fetch models; local dependencies and desktop permissions still need provisioning and testing.

The readiness tool can calculate word error rate using minimum-edit alignment with separate substitutions/deletions/insertions, plus real-time factor from explicit audio. It does not silently record a microphone or claim speech accuracy from an import check. The November audit did not measure real microphone transcription or WER.

Sources: [OCR](/home/j/Desktop/smos/smos/assistant/ocr.py:22), [dictation adapter](/home/j/Desktop/smos/smos/tools/dictation.py:1), [voice overlay](/home/j/Desktop/smos/smos/tools/simplemode_voice.py:35), [WER calculation](/home/j/Desktop/smos/smos/tools/validate_target.py:107).

**17. Persistent learning and two reinforcement-learning paths**

Three different concepts must be distinguished. First, explicit `learn`/`teach` writes a Markdown lesson under `~/.local/share/smos/learned/`, then refreshes the existing index. This changes retrieved knowledge, not neural weights. Second, an implemented contextual-bandit experiment learns passage-ranking weights. Third, a separate experimental script can train a LoRA adapter for a causal model; retained evidence does not establish that a useful deployed adapter was trained.

The passage reranker uses lexical score, query coverage, heading/filename overlap, learned flag, topic identity and query-term/topic associations. Training samples candidates from softmax scores and rewards a passage whose document matches the label. REINFORCE uses a per-query moving reward baseline, advantage-weighted updates, weak regularization and clipped weights. Validation selects checkpoints before test reporting. Runtime uses deterministic weighted ranking; it can nominate up to three extra topics and two chunks per topic beyond the lexical shortlist. Loading is explicit, versioned and bounded at 512 KB/10,000 finite weights. It neither changes the safety gate nor updates the LLM.

The retained third experiment used 48 synthetic training questions, 24 positive plus three unrelated validation questions, and the same-sized test split. With seed 42, 200 epochs and 9,600 sampled updates, test top-1 changed from 22/24 to 23/24, recall at three stayed 23/24 and MRR changed 0.931 → 0.958. Two earlier unsuccessful experiments remain archived. Test reuse across engineering iterations and synthetic labels mean this is a small development result, not independent evidence of general improvement. The policy is opt-in and not automatically promoted.

The LoRA script requires local Hugging Face trainable weights, CUDA, PyTorch, Transformers and PEFT; an Ollama/GGUF file is not sufficient. It uses rank-8 LoRA, group-baseline REINFORCE, exact-string reward, sampled KL anchoring to the frozen base, gradient clipping and bounded generation. Identical-reward groups provide no policy gradient; a run with zero updates cannot save a purportedly trained adapter. It uses local files only, disables remote model code and never executes generated commands. The bundled 12/6 synthetic tasks are pipeline smoke cases. GPU training and meaningful model-quality gains remain unverified.

Sources: [lesson persistence](/home/j/Desktop/smos/smos/assistant/assistant.py:480), [ranking-policy runtime](/home/j/Desktop/smos/smos/assistant/rag_policy.py:24), [REINFORCE training](/home/j/Desktop/smos/smos/tools/train_rag_policy.py:74), [experiment results](/home/j/Desktop/smos/smos/training/RAG_POLICY_RESULTS.md:1), [LoRA workflow](/home/j/Desktop/smos/smos/tools/train_local_rl.py:100), [training limitations](/home/j/Desktop/smos/smos/training/README.md:1).

**18. Installation, provisioning and recovery design**

The user installer performs environment preflight, prepares transactional state, backs up affected user files, downloads/validates source, prepares a virtual environment, installs the Linutil utility with checksum verification, swaps the staged installation, creates launchers/desktop entries, runs smoke checks and finalizes. Cleanup paths restore installation/user state where designed; system package changes remain outside that rollback scope. System package installation is elevated separately from the per-user payload. The developer setup script and root chroot script are separate deployment surfaces, not substitutes for one another.

Optional source pinning requires both a revision and SHA-256; the normal main-branch download is unpinned, and its archive checksum does not authenticate the bootstrap script itself. Archive validation rejects absolute/traversal paths, `.git`, link entries and multiple top-level roots. The virtual environment uses system site packages for distribution GTK bindings. Interactive installer input comes from `/dev/tty`, keeping piped bootstrap content separate from responses.

Image customization places the payload under `/opt/simplemode` and commands under `/usr/local/bin`, installs packages, applies OS/desktop branding and Plymouth assets, and arranges welcome/onboarding launchers. The per-user installer uses `~/.local/share/simplemode`, `~/.local/bin` and `~/.local/share/applications`. Welcome checks profile/completion state to avoid repeating first-run setup. GNOME preference snapshots concern desktop settings, not complete OS rollback. The generic snapshot utility restores selected dotfiles and dconf; it is not a bootable disaster-recovery image or complete package rollback.

Separate installed-host performance work includes Alacritty configuration, Hyprland/Quickshell patches and a Fuzzel menu toggler that preserves separate dmenu dialogs. Retained host measurements report terminal mapping 3,404 → 434 ms and launcher settlement 828 → 436 ms median after combined terminal/theme/config changes. These are host-specific observations, not language-only speedups, boot measurements or proof of inclusion in an ISO. A dedicated restore tool checks a SHA-256 manifest and refuses to overwrite files edited since the backup.

Optional provisioning is separated into `finish_setup.py`: plan by default; explicit apply creates/logs an environment, installs dependencies, provisions embedding weights, builds the extension and installs speech support; optional LLM pulling is separate. It uses fresh output directories and process deadlines. `validate_target.py` performs read-only readiness probes without installing dependencies or treating import success as integration certification.

Sources: [installer stages](/home/j/Desktop/smos/smos/install.sh:241), [launcher generation](/home/j/Desktop/smos/smos/install.sh:436), [image setup](/home/j/Desktop/smos/smos/chroot-setup.sh:1), [optional setup planner](/home/j/Desktop/smos/smos/tools/finish_setup.py:24), [readiness probe](/home/j/Desktop/smos/smos/tools/validate_target.py:33), [installed desktop measurements](/home/j/Desktop/smos/smos/docs/desktop-startup-2026-10-09.md:15), [manifest-based restore](/home/j/Desktop/smos/smos/tools/restore_desktop_performance.py:16).

**19. State and data ownership**

| Data | Location or owner | Lifecycle |
| --- | --- | --- |
| SimpleMode profile | `~/.config/simplemode/profile.json` | Validated, persistent preference |
| Legacy profile | `~/.simplemode-profile` | Limited compatibility data |
| Desktop snapshot | `~/.local/state/simplemode/desktop-snapshot.json` | Restore/commit settings workflow |
| Curated guides | Installed `knowledge/` | Reviewed distribution content |
| Explicit lessons | `~/.local/share/smos/learned/` | User-authored Markdown memory |
| SMOS RAG cache | `$XDG_CACHE_HOME/simplemode/rag/` | Rebuildable derived index |
| Hybrid vector cache | Model/chunk-specific local cache | Rebuildable derived vectors |
| AIE model configuration | XDG config / `~/.config/aie/config.json` | Persistent user selection |
| AIE sessions | XDG cache / `~/.cache/aie/sessions/` | Full local transcript with bounded prompt window |
| AIE SQLite knowledge | XDG data / `~/.local/share/aie/` | Explicit host index and optional pack |
| Model weights | Ollama/model-runtime storage | Provisioned separately |
| Reranking artifacts | `training/rag-policy-run-*/` or explicit path | Versioned experimental policy/report |
| Diagnostics | Request-local `SystemFact` objects | Ephemeral unless an audit explicitly stores evidence |
| Audit outputs | New result directory | Logs, JUnit XML, source hashes and measurement JSON |

The main system does not need a shared SQL server. JSON carries profiles/sessions/policies, TOML carries catalogues/styles, Markdown carries guides/lessons, and SQLite FTS5 serves optional expanded AIE knowledge. Each storage choice follows its access pattern rather than forcing all state into one database.

**20. Significant newer implementations in this checkout**

| Area | Added or strengthened method | Current status |
| --- | --- | --- |
| Onboarding/Hub | GTK4 UI, responsive layouts, worker-thread operations, duplicate-action guards, high contrast | Implemented; target desktop validation remains necessary |
| Desktop integration | Snapshot/restore adapter, shortcut/help actions, separate Hyprland tools | Implemented for specific desktop boundaries |
| Retrieval performance | Compact term counts, inverted postings, validated persistent feature cache | Main SMOS lexical implementation |
| Native indexing | Coarse PyO3 call, optional automatic selection and provenance-checked build | Optional acceleration |
| Standalone retrieval quality | Heading/code-aware chunks, BM25/cosine/coverage/labels/phrases, stronger relevance gates | Present in standalone, not fully synchronized into vendor/OS engine |
| Rendering | Throttled streaming redraws, literal labels, compact panels and batch fast path | Newer standalone implementation |
| Diagnostics | Parallel fixed commands, deadlines and deterministic evidence output | Implemented |
| MCP | Read-only tools/resources/prompt, SDK version guard, stdio wakeup workaround | Optional; runtime dependencies were missing in November system Python |
| Hybrid search | BM25 + FastEmbed + reciprocal rank fusion and vector cache | Implemented optional path; real comparison fell back |
| Learning | Explicit Markdown lessons and optional trained passage policy | Implemented with small retained ranking experiment |
| Model training | Local LoRA REINFORCE workflow and exact reward validation | Experimental pipeline; no demonstrated deployed trained model |
| OCR | Direct Tesseract fallback when Python wrapper is unavailable | Implemented and clean-image smoke tested in retained audit |
| Speech | Dictation adapters, local overlay, readiness and WER tooling | Implementation exists; microphone quality unmeasured |
| Native streaming | C++ CLI and bounded Rust socket proxy | Separate prototype paths |
| Deployment assurance | Fresh-directory audit runner, target probes, bounded process groups, source hashes | Implemented tooling |

"New" here means present in the current development files and retained follow-up work, not necessarily published, committed or included in a released ISO.

**21. Measured evidence and what it establishes**

The 9 October Rust index comparison retained seven-repeat measurements and result-parity checks. For 1,000 synthetic documents, median build/reload time was original Python 930.58 ms, optimized Python 655.38 ms, Rust 362.57 ms and cache reload 251.72 ms. At 10,000 documents it was 7,037.33 / 5,284.42 / 3,124.56 / 1,884.76 ms. Query scoring remained Python and result hashes matched. Rust/cache increased peak memory at scale, so these numbers establish neither memory savings nor full OS boot improvements.

The 7 November audit reports assistant 130 passed/one skipped, tooling 51 passed, launcher tests six passed/three skipped, and vendored AIE 761 passed/two skipped. An initial onboarding run had failures; a subsequent separate run reported 137 passed. Rust checks, C++ syntax, shell syntax and installer/generated-launcher checks passed in their retained scopes. The original audit exited nonzero, optional MCP/hybrid dependencies were unavailable in system Python, and eight source files changed during collection. Passing fixture tests are not a completed real installation.

A separate synthetic 1,000-document observation measured 640.869 ms build and warmed retrieval at 0.072 ms median / 0.129 ms p95. Five injected 40 ms diagnostic tasks completed in 43.523 ms median, illustrating parallel scheduling. These exclude model generation and do not represent concurrent production capacity.

The standalone October retrieval report records development-query first-result correctness 20/28 → 28/28, plus a separate 12-question wording set 8/12 → 12/12. The RAG-policy experiment adds one correct test ranking on another small synthetic set. Neither proves general troubleshooting or generated-answer accuracy. Full ISO boot/install, real microphone transcription, accessibility/user studies and model answer-quality benchmarking were not established by these checks.

Sources: [Rust measurements](/home/j/Desktop/smos/smos/docs/rust-index-performance-2026-10-09.md:57), [November audit](/home/j/Desktop/smos/smos/docs/AUDIT_2026-11-07.md:1), [standalone retrieval evaluation](/home/j/Desktop/smos/aie/docs/retrieval-quality-2026-10-09.md:1).

**22. Current integration gaps and architectural limits**

The installer and chroot hooks reference `smos/assistant/interceptor.py`, but that file is absent. The standalone AIE interceptor exists under a different tree and is not selected by those hooks. `install.sh` explicitly requires the missing OS payload during smoke checks. Therefore source-level typo proposals are implemented, but the claimed global SMOS Bash interceptor is incompletely connected in this checkout. The full installer should not be described as verified against this exact payload merely because its fixture tests passed.

The documentation and CI mention an `archiso/` build/profile directory which is absent. Actual Arch-specific implementation here is the package backend and catalogue. A complete Arch image scaffold/release cannot be inferred from older deployment checklists. The CI shell command also passes multiple files to `bash -n`; that invocation checks its first script rather than independently validating every named script. The audit runner's per-script checks provide better coverage of the files it actually runs.

The standalone, vendored and OS assistant implementations have diverged. Six standalone/vendor modules differ materially: assistant, providers, RAG, rendering, REPL and shell. Provider defaults and native model settings also differ. A shared tested core or explicit synchronization/release boundary would reduce maintenance drift; that is a proposed next design step, not something already implemented.

Optional-feature imports, clean-image OCR and GUI connection probes do not certify complete integration. Current readiness evidence explicitly reports missing MCP/hybrid dependencies in the probed interpreter. Older architecture/roadmap prose is partially stale, including claims about Ollama transport, retrieval algorithms, image scaffolds and defaults. The source-backed distinctions above should guide technical explanations and demonstrations until the documents and deployment payloads are reconciled.

Sources: [missing interceptor requirement](/home/j/Desktop/smos/smos/install.sh:689), [generated Bash hook](/home/j/Desktop/smos/smos/install.sh:563), [CI references](/home/j/Desktop/smos/smos/.github/workflows/checks.yml:23), [readiness evidence](/home/j/Desktop/smos/smos/docs/benchmarks/audit-2026-11-07/target.json:1).
