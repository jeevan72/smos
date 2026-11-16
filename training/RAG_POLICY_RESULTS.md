# Local RAG reinforcement-learning experiment

A lightweight contextual-bandit ranking policy was trained locally with
REINFORCE. This changes passage selection, not Qwen/Ollama language-model weights.
No GPU, network access, downloaded dependencies or user chat logs were used.

## Data and method

The dataset has 48 training questions, 24 positive validation questions plus
3 unrelated questions, and 24 positive test questions plus 3 unrelated questions.
All questions and relevance labels were manually authored synthetic examples
against the 12 local Linux guide topics. Splits have no identical questions.
Labels need independent expert review before research or production claims.

For each training question, the policy samples a passage, receives reward 1 if
its source matches the labelled relevant document and 0 otherwise, and updates
weights using a REINFORCE gradient with a moving reward baseline. Training adds
negative passages from the local corpus. The policy learns lexical-score,
coverage, heading and filename features, plus query-term/topic associations.
Positive learned associations may nominate up to three document topics outside
the lexical shortlist, with at most two added chunks per topic. Candidate text is
never executed. The inference path never reads expected relevance labels.

The retained third experiment used seed 42, 200 epochs and 9,600 sampled policy
updates. Checkpoint selection used validation top-1 accuracy only. Two earlier
experiments failed to beat the lexical baseline and remain archived. The small
test set was reused across these engineering iterations, so it is a development
evaluation, not an independent confirmatory benchmark.

## Measured results

| Measure | Lexical baseline | Trained retrieval policy |
| --- | ---: | ---: |
| Test first-result correctness | 22/24 (91.7%) | 23/24 (95.8%) |
| Test recall within first three | 23/24 (95.8%) | 23/24 (95.8%) |
| Mean reciprocal rank | 0.931 | 0.958 |
| Unrelated test questions rejected | 3/3 | 3/3 |
| Validation first-result correctness | 18/24 (75.0%) | 19/24 (79.2%) |

Post-training integration verification reproduced every test ranking through
LocalRag.search. Mean reranking time in one local pass was about 0.72 ms; this is
not end-to-end retrieval or model generation latency. The measured gain is one
additional correctly ranked test question. It does not establish broad
troubleshooting, generation quality, prompt-injection resistance, or statistical
significance. Base-model weights were not changed.

## Use the trained policy

The trained file is `smos/training/rag-policy-run-003/policy.json`. The default
lexical policy is retained. To use the trained policy for a single local request,
run from the repository root:

```bash
python3 smos/assistant/assistant.py \
  --knowledge /home/j/Desktop/smos/smos/knowledge \
  --provider offline \
  --rag-policy /home/j/Desktop/smos/smos/training/rag-policy-run-003/policy.json \
  --ask "Apps and the desktop lag while using local AI"
```

Use `--provider ollama` for local model explanations when Ollama is available.
MCP and other callers can set `SIMPLEMODE_RAG_POLICY` to the same absolute JSON
path. Omit the option/unset the environment variable to revert. Invalid or
oversized model files fall back to lexical retrieval. Loading a policy is bounded
and optional; the knowledge index cache remains independent of policy weights.
The running installed assistant was not changed or restarted.

## Reproduce training

```bash
python3 smos/tools/train_rag_policy.py \
  --knowledge smos/knowledge \
  --data smos/training/rag_relevance.json \
  --output smos/training/new-experiment
```

Output directories must be new. Per-question results, evaluation limits and
training metrics are retained in `report.json`; model weights and dataset SHA-256
are retained in `policy.json`. The experiment does not silently enable a model.
A substantially larger unseen, independently labelled set and measured real-user
feedback are needed before promotion or paper-level performance claims.
