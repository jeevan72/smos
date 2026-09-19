"""Interactive model selection and terminal sessions with injected runtime helpers."""

from __future__ import annotations

import logging
import os
from pathlib import Path
import subprocess
from typing import Any, Callable

from rich import box
from rich.panel import Panel
from rich.prompt import Prompt
from rich.table import Table
from rich.text import Text

from .shell import read_command
from .safety import confirm

logger = logging.getLogger(__name__)


def _detect_system_memory_gb() -> float | None:
    """Read total system RAM in GiB from /proc/meminfo if available."""
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    parts = line.split()
                    kb = int(parts[1])
                    return round(kb / (1024 * 1024), 1)
    except Exception:
        pass
    return None


def _detect_gpu_vram_gb() -> float | None:
    """Read total GPU VRAM in GiB using nvidia-smi if available."""
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, check=True
        )
        total_mb = sum(map(int, result.stdout.split()))
        return round(total_mb / 1024, 1) if total_mb > 0 else None
    except Exception:
        return None


def choose_model_interactive(assistant: Any, *, console: Any) -> str | None:
    """Display available models and choose by number or name."""
    from .config import set_configured_model
    from .providers import list_ollama_models

    models = list_ollama_models()
    if not models:
        console.print(Panel(
            "No local Ollama models found or Ollama daemon is unreachable.\n\n"
            "• Start Ollama: [green]systemctl start ollama[/green] or [green]ollama serve[/green]\n"
            "• Pull a model: [green]ollama pull qwen3.5:2b[/green] or [green]ollama pull llama3.2:3b[/green]",
            title="🤖 Models", border_style="yellow",
        ))
        try:
            custom = Prompt.ask("Enter model name manually (or Enter to cancel)", default="")
            if custom.strip():
                assistant.set_model(custom.strip())
                set_configured_model(custom.strip())
                console.print(Panel(
                    f"[bold green]✓ Active model set to:[/bold green] [bold cyan]{custom.strip()}[/bold cyan]\n"
                    f"[dim]Saved to ~/.config/aie/config.json[/dim]",
                    title="⚙️ Model Updated", border_style="green",
                ))
                return custom.strip()
        except (KeyboardInterrupt, EOFError):
            pass
        return None

    table = Table(title="🤖 Choose Active Model", box=box.ROUNDED, border_style="bright_blue")
    table.add_column("#", justify="right", style="bold cyan")
    table.add_column("Model Name", style="bold")
    table.add_column("Parameters", justify="center", style="magenta")
    table.add_column("Size", justify="right")
    table.add_column("Status", justify="center")
    current_idx = None
    for idx, m in enumerate(models, 1):
        name = m["name"]
        is_active = (name == assistant.model) or (name.split(":")[0] == assistant.model.split(":")[0] and ":" not in assistant.model)
        if is_active:
            current_idx = idx
            status = "[bold green]Active[/bold green]"
        else:
            status = "[dim]Available[/dim]"
        table.add_row(str(idx), name, m.get("parameter_size") or "-", m.get("size") or "-", status)
    console.print(table)
    ram_gb = _detect_system_memory_gb()
    vram_gb = _detect_gpu_vram_gb()
    if ram_gb is not None:
        if vram_gb and vram_gb > 0:
            rec = "qwen3.5:2b or llama3.2:3b" if vram_gb < 6.0 else ("llama3:8b or mistral:7b" if vram_gb < 12.0 else "mixtral:8x7b or qwen2.5:14b")
            tier = "<6GB" if vram_gb < 6.0 else ("6-12GB" if vram_gb < 12.0 else ">12GB")
            console.print(f"[dim]💡 Recommended for this GPU ({tier} VRAM): {rec} (Detected: {vram_gb} GB VRAM, {ram_gb} GB RAM)[/dim]\n")
        else:
            rec = "qwen3.5:0.8b" if ram_gb < 4.5 else ("qwen3.5:2b or llama3.2:3b" if ram_gb <= 8.5 else "llama3.2:3b, mistral:7b, or qwen3.5:2b")
            tier = "RAM < 4GB" if ram_gb < 4.5 else ("4–8GB RAM" if ram_gb <= 8.5 else "> 8GB RAM")
            console.print(f"[dim]💡 Recommended for this CPU system ({tier}): {rec} (Detected: {ram_gb} GB RAM, no GPU detected)[/dim]\n")
    try:
        choice = Prompt.ask(
            f"Select model [1-{len(models)}] (or Enter to keep current)", default=str(current_idx) if current_idx else "",
        ).strip()
    except (KeyboardInterrupt, EOFError):
        console.print("\n[yellow]Cancelled model selection.[/yellow]")
        return None
    selected_model = None
    if choice.isdigit() and 1 <= int(choice) <= len(models):
        selected_model = models[int(choice) - 1]["name"]
    else:
        for m in models:
            if choice.lower() in {m["name"].lower(), m["name"].split(":")[0].lower()}:
                selected_model = m["name"]
                break
        if not selected_model and choice:
            selected_model = choice
    if selected_model:
        try:
            assistant.set_model(selected_model)
            set_configured_model(selected_model)
            console.print(Panel(
                f"[bold green]✓ Active model set to:[/bold green] [bold cyan]{selected_model}[/bold cyan]\n"
                f"[dim]Saved to ~/.config/aie/config.json[/dim]",
                title="⚙️ Model Updated", border_style="green",
            ))
            return selected_model
        except Exception as err:
            console.print(Panel(f"Failed to switch model: {err}", border_style="red"))
    return None


def run_repl(
    assistant: Any, session: Any, *, console: Any,
    setup_history: Callable[[str], Path | None],
    format_prompt: Callable[[str], str],
    handle_shell_command: Callable[[str], int],
    handle_cd: Callable[[str], None],
    choose_model: Callable[[Any], str | None],
    interactive: bool = False,
) -> int:
    """Run either interactive entry mode through the same input/dispatch loop."""
    hist_file = setup_history("history")
    if interactive:
        console.rule("[bold bright_blue]🤖 AIE — AI Terminal Assistant[/]")
        console.print(Panel(
            f"Mode: [bold cyan]{assistant.mode}[/bold cyan] | Model: [magenta]{assistant.model}[/magenta]\n\n"
            "• [bold green]Ask anything:[/bold green] [dim]'how install chrome', 'how to record screen'[/dim]\n"
            "• [bold green]Assistant-first:[/bold green] [dim]ordinary text is never guessed to be a shell command[/dim]\n"
            "• [bold green]Run explicitly:[/bold green] [dim]'!ls -la' (asks first); use your normal terminal for shell work[/dim]\n"
            "• [bold green]Packages:[/bold green] [dim]'install cmake', 'remove htop', 'update'[/dim]\n"
            "• [bold green]Choose model:[/bold green] [dim]'/model' or '/model <name>'[/dim]\n"
            "• [bold green]Topics & help:[/bold green] [dim]'topics', ':mandb', 'help'[/dim]\n"
            "• [bold yellow]Leave AIE:[/bold yellow] [dim]type 'exit' or 'quit'[/dim]",
            title="🤖 AIE Assistant", border_style="bright_blue", box=box.ROUNDED,
        ))
        assistant.greet()
    else:
        console.print(Panel(
            "[bold cyan]AIE Interactive REPL[/bold cyan] "
            f"(Session: [bold green]{session.session_id if session is not None else 'none'}[/bold green])\n"
            "[dim]Type your question or request. Commands:\n"
            "  :help        - Show available commands\n"
            "  :clear       - Clear conversation history in this session\n"
            "  :history     - Show previous messages in this session\n"
            "  :mode <m>    - Change persona (elder, beginner, advanced, code)\n"
             "  :session     - Display active session ID and message count\n"
            "  !command     - Run a shell command after confirmation\n"
            "  :exit, :q    - Exit REPL (or press Ctrl+D / Ctrl+C)[/dim]",
            title="🤖 AIE Assistant", border_style="bright_blue", box=box.ROUNDED,
        ))
    while True:
        try:
            cwd_display = str(Path.cwd()).replace(str(Path.home()), "~")
            cleaned_input = read_command(format_prompt(cwd_display)).strip()
        except (EOFError, KeyboardInterrupt):
            console.print("\n[yellow]Session ended. Goodbye! 👋[/yellow]")
            break
        if not cleaned_input:
            continue
        if hist_file:
            try:
                import readline
                readline.write_history_file(str(hist_file))
            except Exception:
                pass
        parts = cleaned_input.split(maxsplit=1)
        force_assistant = cleaned_input.startswith("?") or (
            len(parts) > 1 and parts[0] in {"aie", "ask", "explain"}
        )
        if len(parts) > 1 and parts[0] in {"aie", "ask"}:
            cleaned_input = parts[1].strip()
        elif cleaned_input.startswith("?"):
            cleaned_input = cleaned_input[1:].strip()
        if not cleaned_input:
            continue
        cmd = cleaned_input.casefold()
        command_name = parts[0].casefold()
        if not force_assistant and cmd in {":exit", ":quit", ":q", "exit", "quit", "bye"}:
            console.print("[yellow]Goodbye![/yellow]")
            break
        try:
            if force_assistant:
                if not assistant.process(cleaned_input, session=session):
                    break
                continue
            if cmd == "clear":
                console.clear()
                continue
            if cmd in {"pwd", ":pwd", "/pwd"}:
                console.print(os.getcwd())
                continue
            if command_name in {"cd", ":cd", "/cd"}:
                handle_cd(parts[1] if len(parts) > 1 else "~")
                continue
            if cleaned_input.startswith("!"):
                command = cleaned_input[1:].strip()
                if not command:
                    console.print("[yellow]Usage: !command (for example, !ls -la).[/yellow]")
                    continue
                console.print(Panel(Text(command), title="Run in Bash", border_style="yellow"))
                console.print("[yellow]This runs with your user permissions; shell commands can change files.[/yellow]")
                if confirm("Run this shell command? [y/N]"):
                    status = handle_shell_command(cleaned_input)
                    if status:
                        console.print(Text(f"Shell command exited with status {status}."))
                else:
                    console.print("[yellow]Cancelled. Nothing ran.[/yellow]")
                continue
            if cmd in {"help", ":help", "/help"}:
                console.print(Panel(
                    ":help              - Show this help message\n"
                    ":clear             - Clear conversation history in this session\n"
                    ":history           - Show previous messages in this session\n"
                    ":model [name]      - View or dynamically switch active AI model\n"
                    ":models            - List available local Ollama models\n"
                    ":kb, :stats        - Display offline knowledge base statistics\n"
                    ":mode <m>          - Switch mode to elder, beginner, advanced, or code\n"
                    ":session           - Display active session ID and message count\n"
                    ":cd <directory>    - Change AIE's working directory\n"
                    ":pwd               - Show AIE's working directory\n"
                    "!command           - Run in Bash after confirmation\n"
                    "? question         - Explicitly ask the assistant\n"
                    "Ordinary text goes to the assistant, not Bash.\n"
                    "Package requests still show a plan and ask before changes.\n"
                    ":exit, :q          - Exit REPL",
                    title="REPL Help", border_style="cyan",
                ))
                continue
            if cmd in {":clear", ":history", ":session"}:
                if session is None:
                    console.print("[yellow]Use --repl or --chat to enable a conversation session.[/yellow]")
                elif cmd == ":clear":
                    session.clear()
                    console.print("[green]Session history cleared.[/green]")
                elif cmd == ":session":
                    console.print(f"Session ID: [bold cyan]{session.session_id}[/bold cyan] ({len(session.messages)} messages stored)")
                else:
                    history = session.get_history(max_messages=10)
                    if not history:
                        console.print("[dim]No messages in current session yet.[/dim]")
                    for msg in history:
                        role_style = "bold cyan" if msg["role"] == "user" else "bold green"
                        console.print(f"[{role_style}]{msg['role'].capitalize()}:[/{role_style}] {msg['content']}")
                continue
            if cmd in {":model", "/model", ":models", "/models", "model", "models"}:
                choose_model(assistant)
                continue
            if command_name in {":model", "/model", "model"} and len(parts) > 1:
                new_model = parts[1].strip()
                try:
                    assistant.set_model(new_model)
                    from .config import set_configured_model
                    set_configured_model(new_model)
                    console.print(Panel(
                        f"[bold green]✓ Active model set to:[/bold green] [bold cyan]{new_model}[/bold cyan]\n"
                        f"[dim]Saved to ~/.config/aie/config.json[/dim]",
                        title="⚙️ Model Updated", border_style="green",
                    ))
                except Exception as err:
                    console.print(Panel(f"Failed to switch model: {err}", border_style="red"))
                continue
            if cmd in {":kb", ":knowledge", ":stats", "/stats"}:
                from .knowledge_db import get_knowledge_db_stats
                stats = get_knowledge_db_stats(assistant.knowledge_db_path)
                if not stats.get("exists"):
                    console.print("[yellow]Knowledge database has not been initialized.[/yellow]")
                else:
                    console.print(Panel(
                        f"• Total Data Points: [bold cyan]{stats['count']:,}[/bold cyan]\n"
                        f"• Database Size: [magenta]{stats['size_mb']} MB[/magenta]\n"
                        f"• Location: [dim]{stats['path']}[/dim]",
                        title="📚 Knowledge Base Statistics", border_style="bright_blue",
                    ))
                continue
            if cmd in {":mandb", "/mandb", ":index-mandb"}:
                from .knowledge_db import index_mandb, get_knowledge_db_stats, get_knowledge_db_path
                target = assistant.knowledge_db_path or get_knowledge_db_path()
                with console.status("[bold cyan]Reading and indexing all system manual pages (mandb)...[/bold cyan]", spinner="dots"):
                    count = index_mandb(target)
                assistant.knowledge_db_path = target
                stats = get_knowledge_db_stats(assistant.knowledge_db_path)
                console.print(Panel(
                    f"[bold green]Successfully indexed {count:,} manual pages from mandb![/bold green]\n\n"
                    f"• Total Data Points: [bold cyan]{stats['count']:,}[/bold cyan]\n"
                    f"• Database Size: [magenta]{stats['size_mb']} MB[/magenta]\n"
                    f"• Location: [dim]{stats['path']}[/dim]",
                    title="📚 Manual Pages (mandb) Indexed", border_style="green",
                ))
                continue
            if command_name in {":mode", "/mode"}:
                if len(parts) == 1:
                    console.print(f"Current mode: [bold cyan]{assistant.mode}[/bold cyan]")
                else:
                    new_mode = parts[1].strip().casefold()
                    if new_mode in {"elder", "beginner", "advanced", "code"}:
                        assistant.mode = new_mode
                        console.print(f"Switched mode to: [bold cyan]{new_mode}[/bold cyan]")
                    else:
                        console.print("[red]Invalid mode. Choose from: elder, beginner, advanced, code[/red]")
                continue
            if command_name.startswith(":") or (command_name.startswith("/") and "/" not in command_name[1:]):
                console.print(Text("Unknown AIE command. Type /help, or prefix your question with ?."))
                continue
            if not assistant.process(cleaned_input, session=session):
                break
        except KeyboardInterrupt:
            console.print("\n[yellow]Operation cancelled.[/yellow]")
        except Exception as error:
            logger.exception("REPL error")
            console.print(Text(f"Error: {error}"))
    return 0
