# Local model reinforcement learning

This is an opt-in experimental pipeline, not a trained model. It trains a separate
LoRA adapter with group-baseline REINFORCE, exact-answer rewards and a sampled KL
penalty against the frozen base model. It never executes model output or changes
Ollama defaults. It requires a CUDA GPU, PyTorch, Transformers and PEFT, plus a
local Hugging Face causal model and tokenizer. Ollama/GGUF inference files cannot
be used directly as trainable weights. No packages or models are downloaded by
this script, and remote model code is disabled.

The bundled 12 training and 6 held-out records are manually authored synthetic
smoke tasks. They test extraction of exact Linux commands from reference text.
They do not establish troubleshooting skill, safety, or superiority to the base
model. Accepted strings are reviewed labels; there is no substring reward that
can be earned by appending commands. IDs, questions and accepted strings must be
disjoint across the two files. Broader semantic overlap still needs human review.
Do not incorporate evaluation examples into training. No chat history or system
logs are collected automatically.

From the repository root, validate without GPU packages:

```bash
python3 smos/tools/train_local_rl.py validate \
  --data smos/training/seed_train.jsonl \
  --heldout smos/training/seed_heldout.jsonl
```

In a separate training environment with compatible GPU packages installed, run:

```bash
python3 smos/tools/train_local_rl.py train \
  --model /absolute/path/to/local-hf-model \
  --data smos/training/seed_train.jsonl \
  --heldout smos/training/seed_heldout.jsonl \
  --steps 20 --group-size 4 \
  --output /absolute/path/to/new-adapter
```

The default is a bounded 20-step smoke run. Float32 weights and a small LoRA
adapter are used; choose a model that fits available GPU memory. No CPU fallback
starts a heavy training job on the desktop. A group with identical rewards has no
policy-gradient signal and is skipped. If every group is skipped, the script
reports no policy updates and does not save a purportedly trained adapter. Sparse
exact rewards may require a stronger initial model or better task design.
The update uses the sampling temperature in both policy and reference log
probabilities. Gradients are accumulated over generated samples, then clipped.

Evaluate the frozen base and adapter deterministically on the same held-out file:

```bash
python3 smos/tools/train_local_rl.py evaluate \
  --model /absolute/path/to/local-hf-model \
  --adapter /absolute/path/to/new-adapter \
  --data smos/training/seed_train.jsonl \
  --heldout smos/training/seed_heldout.jsonl \
  --output /absolute/path/to/new-evaluation.json
```

Use the same base weights and tokenizer as training. The report retains generated
answers and exact-match rates for manual review. It never promotes an adapter.
Before deployment, expand reviewed training cases, use a larger unseen evaluation
set with paraphrases and prompt-injection attempts, and measure latency, memory,
unsupported claims and troubleshooting accuracy. Keep a known-good model for
rollback. Training dependencies and GPU execution were unavailable in the editing
session; only data validation, reward logic and failure handling were tested.
