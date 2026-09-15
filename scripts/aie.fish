# Fish shell completion for AIE (aie)
# Never invokes language model during completion.

# Disable file completions by default for subcommands
complete -c aie -f

# General options
complete -c aie -s h -l help -d "Show help message and exit"
complete -c aie -s v -l version -d "Show AIE version and exit"
complete -c aie -l setup -d "Run interactive post-install setup"
complete -c aie -l install-integration -d "Install Alt+I hotkey in Bash"
complete -c aie -l uninstall-integration -d "Remove Alt+I hotkey from Bash"

# Execution modes
complete -c aie -l code -d "Run in direct code/command generation mode"
complete -c aie -l chat -d "Open persistent conversation session"
complete -c aie -l repl -d "Start interactive terminal REPL"
complete -c aie -l list-chats -d "List saved conversation sessions"
complete -c aie -l delete-chat -r -d "Delete specified chat session by ID"

# Persona and provider configuration
complete -c aie -l mode -x -a "elder beginner advanced code" -d "Select persona mode"
complete -c aie -l provider -x -a "offline ollama openai openai_compatible groq deepseek" -d "Select inference provider"
complete -c aie -l model -r -d "Select specific language model name"
complete -c aie -l list-models -d "List locally installed Ollama models"
complete -c aie -l set-model -r -d "Save default model to persistent config"
complete -c aie -l api-key -r -d "API key for cloud inference providers"
complete -c aie -l api-base-url -r -d "Base URL for custom API provider"

# Knowledge database
complete -c aie -l knowledge -r -a "(__fish_complete_directories)" -d "Directory containing markdown knowledge documents"
complete -c aie -l rag-knowledge -r -a "(__fish_complete_directories)" -d "Additional knowledge directories for retrieval"
complete -c aie -l add-data -r -F -d "Import single JSON data file into knowledge DB"
complete -c aie -l import-data -r -F -d "Import bulk JSONL dataset into knowledge DB"
complete -c aie -l index-mandb -d "Index locally installed system manual pages"
complete -c aie -l knowledge-stats -d "Display offline knowledge base statistics"
complete -c aie -l optimize-db -d "Compact and optimize SQLite FTS5 database"
complete -c aie -l download-knowledge -d "Download extended offline knowledge pack"
complete -c aie -l knowledge-db -r -F -d "Path to SQLite knowledge database"
complete -c aie -l no-knowledge-db -d "Disable SQLite knowledge base during queries"

# Diagnostics & output
complete -c aie -l ask -r -d "Run one-shot natural language query"
complete -c aie -l no-stream -d "Disable streaming responses"
complete -c aie -l profile -d "Show execution latency breakdown"
complete -c aie -l debug -d "Enable verbose debug logging"
