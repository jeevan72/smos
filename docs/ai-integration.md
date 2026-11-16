# AI integration with MCP

SimpleMode includes an optional local Model Context Protocol (MCP) server. An
MCP host launches it as a subprocess over standard input and output (stdio).
It does not run in the background, open a network port, or contact a model
provider. The AI host controls whether guide content or diagnostics are sent to
its model; check that host's privacy settings before connecting it.

## What the server exposes

- `search_help`: searches the installed SimpleMode guides with the same local
  retrieval engine used by the assistant.
- `get_system_diagnostics`: reads only the selected general, network, services,
  or performance facts. Commands are fixed and allow-listed in
  `assistant/system_context.py`; the server cannot run arbitrary shell input.
- `simplemode://knowledge/index` and
  `simplemode://knowledge/{document}`: read the knowledge index and named
  Markdown, text, or reStructuredText guides.
- `troubleshoot_simplemode`: a user-invoked prompt for a guide-first,
  read-only troubleshooting flow.

The MCP interface cannot install or remove software, change settings, execute
repairs, or run commands supplied by a model. It is installed with SimpleMode,
but remains inactive unless an MCP host is configured to launch it.

## Connect an MCP host

After installing SimpleMode, find the current user's home directory and add a
server entry to the MCP host's configuration. Use the absolute path to the
launcher; replace `/home/USER` with that user's actual home directory.

```json
{
  "mcpServers": {
    "simplemode-os": {
      "command": "/home/USER/.local/bin/simplemode-mcp",
      "args": []
    }
  }
}
```

Host configuration locations and restart steps differ. The host must support
local stdio MCP servers and have permission to launch the command. For a source
checkout, install the dependencies from `requirements.txt` in its virtual
environment and run `./simplemode-mcp` with `SIMPLEMODE_INSTALL_ROOT` set to the
checkout directory.

To disconnect, remove the `simplemode-os` entry from the host configuration.
No persistent server process or user data store is created by MCP.

## Development

The server implementation is `assistant/mcp_server.py`. It uses the official
Python MCP SDK and SimpleMode's existing retrieval and diagnostic modules. Keep
new tools read-only by default. If a future feature needs to change system
state, expose a narrow operation with a clear confirmation boundary instead
of giving the model shell or root access.

For local model providers and agent runtimes, see [local agent setup](agent-ready.md).
