# Local agents on SimpleMode OS

SimpleMode provides `simplemode-agents`, a dependency-free readiness checker and
configuration generator for Ollama, OpenClaw, Hermes Agent, Paperclip, and other
OpenAI-compatible clients. It uses a loopback endpoint only, bypasses HTTP
proxies, and rejects cloud model names. It does not install third-party agents,
download models, change their settings, or start persistent services.

## Prepare local inference

Install Ollama using its [official Linux instructions](https://docs.ollama.com/linux).
Start its service, or run `ollama serve` if no Ollama service is running.
Install your chosen model explicitly using `ollama pull MODEL`, then use the exact
name from `ollama list`. Choose a model that supports tool calling and fits your
RAM/VRAM. The OS helper's compact 0.8B default is not a guarantee of reliable
multi-step agent behavior.

```bash
simplemode-agents --model MODEL doctor
simplemode-agents --model MODEL config openclaw
simplemode-agents --model MODEL config hermes
simplemode-agents --model MODEL config paperclip
simplemode-agents --model MODEL config mcp
simplemode-agents --model MODEL config openai
```

In a checkout use `./simplemode-agents`, or `python3 tools/agent_ready.py`.
For a different loopback port, put `--endpoint http://127.0.0.1:PORT` before the
subcommand. Doctor emits JSON and returns nonzero when Ollama/model/tool support
is unavailable. Missing agent executables are reported separately; a successful
model check does not certify that any third-party agent is installed or usable.
Doctor sends metadata requests only, not prompts or user documents.

## Connect agents

Install each agent separately using its official instructions. Merge the printed
fragment into existing configuration; do not replace a whole config containing
other settings or secrets. Generator output goes only to stdout.

- **OpenClaw:** merge the `openclaw` fragment into `~/.openclaw/openclaw.json`.
  It selects `ollama/MODEL` using the native Ollama API without `/v1`, as required
  by [OpenClaw's Ollama provider](https://docs.openclaw.ai/providers/ollama).
- **Hermes Agent (Nous Research):** merge the `hermes` fragment into
  `~/.hermes/config.yaml`. JSON is valid YAML, or translate the printed keys to
  YAML. The custom provider uses `/v1`, following the
  [Hermes provider guide](https://hermes-agent.nousresearch.com/docs/integrations/providers).
  Use `hermes model` to review the selection and run an interactive tool task.
- **Paperclip:** this is an orchestrator, not an Ollama model client. Configure
  Hermes first, then select its **Hermes local** adapter and validate the runtime
  environment in Paperclip. The `paperclip` output is guidance, not an importable
  adapter schema. The **OpenClaw Gateway** adapter is another option for an
  existing authenticated gateway. See the
  [adapter reference](https://docs.paperclip.ing/reference/adapters/overview/).
  A container needs inference on its own loopback or a separately configured
  secure host connection; its localhost is not the desktop host.
- **Other clients:** the `openai` output lists endpoint/model parameters for
  clients supporting local OpenAI-compatible chat completions. It does not
  promise support for every API feature.

For OS help, add the `mcp` entry only to clients supporting local stdio MCP.
The command is an absolute path and can be overridden with
`config mcp --mcp-command /absolute/path/simplemode-mcp`.
See [AI integration](ai-integration.md) for tools and dependency setup. The OS MCP
server exposes reviewed help and allow-listed read-only diagnostics. Agent
runtimes may have their own shell and file permissions; these are independent
of the MCP server. Review those permissions in each runtime.

Validate each agent with a small real tool-call task. Advertised tool support
alone does not verify task quality, runtime compatibility, or sufficient memory.
