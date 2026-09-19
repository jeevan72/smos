# Qwen in AIE

Qwen is the local language model that AIE uses to turn retrieved Linux guides
into a clear answer. AIE is configured to use `qwen3.5:0.8b`, a compact model
served locally by Ollama.

## What Qwen does here

1. AIE first finds relevant local documentation.
2. It sends that documentation and your question to Qwen.
3. Qwen explains the information in plain language.

Qwen does not run shell commands by itself. Package changes and other system
actions must use AIE's separate safety checks and explicit confirmation.

## Local and private by default

The configured Qwen model runs through Ollama on this computer. AIE's local
knowledge base and diagnostic context are sent to that local model, not to an
online AI service.

## Model details

The configured model name is `qwen3.5:0.8b`. It is a compact model selected to
keep local responses practical on modest hardware. You can verify it is
available with:

```bash
ollama list
```

Use reviewed local documents without the model when needed:

```bash
AIE_PROVIDER=offline aie "your question"
```
