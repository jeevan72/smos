"""Shell routing and terminal editing helpers, independent of the assistant engine."""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

from rich.panel import Panel
from rich.prompt import Prompt
from rich.text import Text

from .safety import DESTRUCTIVE_COMMANDS


def install_shell_integration(*, console: Any) -> int:
    """Install bash hotkey integration (Alt+I) into ~/.bashrc."""
    bashrc = Path.home() / ".bashrc"
    marker_start = "# >>> AIE SHELL INTEGRATION >>>"
    marker_end = "# <<< AIE SHELL INTEGRATION <<<"
    integration_code = (
        f"{marker_start}\n"
        "_aie_bash_shortcut() {\n"
        "    local query=\"$READLINE_LINE\"\n"
        "    READLINE_LINE=\"\"\n"
        "    READLINE_POINT=0\n"
        "    echo \"\"\n"
        "    if [[ -n \"$query\" ]]; then\n"
        "        aie \"$query\"\n"
        "    else\n"
        "        aie shell\n"
        "    fi\n"
        "}\n"
        "bind -x '\"\\ei\": _aie_bash_shortcut' 2>/dev/null || true # Alt+i\n"
        "bind -x '\"\\eI\": _aie_bash_shortcut' 2>/dev/null || true # Alt+Shift+i\n"
        f"{marker_end}\n"
    )
    content = bashrc.read_text("utf-8") if bashrc.exists() else ""
    if marker_start in content and marker_end in content:
        start_idx = content.find(marker_start)
        end_idx = content.find(marker_end) + len(marker_end)
        content = content[:start_idx].rstrip() + "\n\n" + integration_code + content[end_idx:].lstrip()
    else:
        content = content.rstrip() + "\n\n" + integration_code
    bashrc.write_text(content, "utf-8")
    console.print(Panel(
        f"✓ AIE shell shortcut installed to {bashrc}\n\n"
        "Shortcut registered: [bold cyan]Alt+I[/bold cyan] (launches dedicated AIE shell, or runs query)\n"
        "Reload your shell with: [dim]source ~/.bashrc[/dim]",
        title="🤖 Shell Shortcut", border_style="green",
    ))
    return 0


def uninstall_shell_integration(*, console: Any) -> int:
    """Remove bash hotkey integration and environment variables from ~/.bashrc."""
    bashrc = Path.home() / ".bashrc"
    marker_start = "# >>> AIE SHELL SHORTCUT >>>"
    marker_end = "# <<< AIE SHELL SHORTCUT <<<"
    legacy_start = "# >>> AIE SHELL INTEGRATION >>>"
    legacy_end = "# <<< AIE SHELL INTEGRATION <<<"
    if not bashrc.exists():
        console.print(Text("No ~/.bashrc found."))
        return 0
    content = bashrc.read_text("utf-8")
    modified = False
    for ms, me in ((marker_start, marker_end), (legacy_start, legacy_end)):
        if ms in content and me in content:
            start_idx = content.find(ms)
            end_idx = content.find(me) + len(me)
            content = content[:start_idx].rstrip() + "\n" + content[end_idx:].lstrip()
            modified = True
    cleaned_lines = []
    for line in content.splitlines():
        if "AIE_KEEP_ALIVE" in line or "_aie_bash_shortcut" in line:
            modified = True
            continue
        cleaned_lines.append(line)
    if modified:
        new_content = "\n".join(cleaned_lines).strip() + "\n"
        bashrc.write_text(new_content, "utf-8")
        console.print(Panel(
            f"✓ AIE shell integration removed from {bashrc}\n\n"
            "Default bash shell is now completely separate from AIE.\n"
            "Reload your shell with: [dim]source ~/.bashrc[/dim]",
            title="🤖 Shell Integration", border_style="green",
        ))
    else:
        console.print(Text("No AIE shell integration found in ~/.bashrc (bash shell is already completely separate)."))
    return 0



def setup_readline_history(history_filename: str = "history") -> Path | None:
    """Enable GNU readline editing and persistent history when available."""
    try:
        import atexit
        import readline
    except ImportError:
        return None
    try:
        for binding in (
            r'"\e[A": previous-history', r'"\e[B": next-history',
            r'"\eOA": previous-history', r'"\eOB": next-history',
            r'"\C-?": backward-delete-char', r'"\C-h": backward-delete-char',
            r'"\e[3~": delete-char', r'"\C-w": backward-kill-word',
            r'"\C-u": unix-line-discard', r'"\e[1~": beginning-of-line',
            r'"\e[4~": end-of-line', r'"\e[H": beginning-of-line',
            r'"\e[F": end-of-line', r'"\ei": "topics\n"', r'"\eI": "topics\n"',
        ):
            readline.parse_and_bind(binding)
    except Exception:
        pass
    try:
        xdg = os.getenv("XDG_STATE_HOME")
        history_dir = (Path(xdg) if xdg and Path(xdg).is_absolute() else Path.home() / ".local/state") / "aie"
        history_dir.mkdir(parents=True, exist_ok=True)
        history_file = history_dir / history_filename
        legacy = Path.home() / ".config/aie" / history_filename
        if not history_file.exists() and legacy.is_file():
            shutil.copyfile(legacy, history_file)
        if history_file.is_file():
            try:
                readline.read_history_file(str(history_file))
            except Exception:
                pass
        readline.set_history_length(1000)

        def save_history() -> None:
            try:
                readline.write_history_file(str(history_file))
            except Exception:
                pass

        atexit.register(save_history)
        return history_file
    except Exception:
        return None


def format_prompt(cwd_display: str) -> str:
    """Wrap ANSI escapes in readline's non-printing delimiters."""
    if not sys.stdout.isatty() or os.environ.get("TERM") == "dumb":
        return f"[aie] {cwd_display} > "
    return f"\001\033[1;36m\002[aie]\001\033[0m\002 \001\033[1;34m\002{cwd_display}\001\033[0m\002 > "


def format_continuation_prompt() -> str:
    if not sys.stdout.isatty() or os.environ.get("TERM") == "dumb":
        return "... "
    return "\001\033[2m\002... \001\033[0m\002"


def read_command(prompt: str) -> str:
    """Collect a full command; interrupts propagate instead of dispatching fragments."""
    cleaned = input(prompt).strip()
    while cleaned.endswith("\\"):
        cont = input(format_continuation_prompt())
        cleaned = cleaned[:-1].strip() + " " + cont.strip()
    return cleaned


SHELL_BUILTINS = frozenset({
    "alias", "bg", "bind", "break", "builtin", "caller", "cd", "command",
    "compgen", "complete", "compopt", "continue", "declare", "dirs", "disown",
    "echo", "enable", "eval", "exec", "exit", "export", "fc", "fg",
    "getopts", "hash", "help", "history", "jobs", "kill", "let", "local",
    "logout", "mapfile", "popd", "printf", "pushd", "pwd", "read", "readarray",
    "readonly", "return", "set", "shift", "shopt", "source", "suspend",
    "test", "times", "trap", "type", "typeset", "ulimit", "umask", "unalias",
    "unset", "wait",
})


def is_shell_command(text: str, *, package_plan: Callable[[str], Any]) -> bool:
    """Return True if text is a shell command rather than an AI inquiry."""
    text = text.strip()
    if not text:
        return False
    if text.startswith(("?", "aie ", "ask ", "explain ", "describe ", ":")):
        return False
    if text.endswith("?"):
        return False
    if text.startswith(("!", "$ ")):
        return True
    lower = text.lower()
    # Greetings are conversation, even if short or an executable shares the name.
    if re.match(r"^(?:hi|hello|hey|hiya|howdy|greetings|good\s+(?:morning|afternoon|evening))\b", lower):
        return False
    if lower in {
        "topics", "commands", "help", "quit", "exit", ":q", ":exit", "bye",
        "/model", "/models", ":model", ":models", "model", "models",
        "/help", ":help", "/mandb", ":mandb", ":index-mandb", "/stats", ":stats", ":kb",
    } or lower.startswith(("/model ", ":model ", "model ", "/mode ", ":mode ", "/help ", ":help ")):
        return False
    if package_plan(text) is not None:
        return False
    # Do not accidentally invoke coreutils install for unplanned package requests.
    first_word = lower.split()[0]
    if first_word in {"install", "remove", "uninstall", "purge"}:
        return False
    if lower in {"files", "permissions", "printer", "qwen", "software", "terminal", "toolbox", "updates", "wifi"}:
        return False
    question_starters = (
        "how to", "how do", "how can", "how should", "how does", "how would", "how i", "how install",
        "what is", "what are", "what does", "what was", "what can", "what's", "whats",
        "why is", "why does", "why did", "why are", "why can't", "why wont", "why won't",
        "where is", "where are", "where can", "when should", "when to", "when do",
        "who is", "which is", "which one", "can you", "could you", "would you", "will you",
        "can u", "could u", "would u", "will u", "tell me", "show me", "help me", "guide me",
        "i want to", "i need to", "i would like to",
    )
    if any(lower.startswith(q) for q in question_starters):
        return False
    instruction_starters = (
        "make a ", "make an ", "make the ", "make me ", "make some ", "make this ",
        "create a ", "create an ", "create the ", "create me ", "create some ", "create this ",
        "build a ", "build an ", "build the ", "build me ", "build some ", "build this ",
        "write a ", "write an ", "write the ", "write me ", "write some ", "write this ",
        "generate a ", "generate an ", "generate the ", "generate me ", "generate some ",
        "give me ", "show me ", "tell me ", "help me ", "find me ", "send me ", "teach me ",
        "find a ", "find an ", "find the ", "find all ", "find how ", "find out ",
        "test if ", "test whether ", "test my ", "test the ", "test a ", "test an ",
        "check if ", "check whether ", "check my ", "check the ", "check a ", "check an ",
        "explain ", "describe ", "suggest ", "recommend ", "summarize ",
        "convert a ", "convert the ", "convert this ", "convert my ",
        "i want ", "i need ", "i would like ", "id like ", "i'd like ", "please ", "pls ",
    )
    if any(lower.startswith(q) for q in instruction_starters):
        return False
    prompt_starter_patterns = (
        r"^(make|build|create|write|generate|design|draw|develop|code)\s+(a|an|the|me|us|some|my|this|that)\b",
        r"^(give|show|tell|help|find|send|teach|guide)\s+(me|us|a|an|the|some)\b",
        r"^(test|check|verify)\s+(if|whether|that|my|the|this|a|an)\b",
        r"^(convert|change|turn|transform)\s+.+\s+(to|into)\b",
        r"^(which)\s+(is|are|one|ones|should|can|would|will|do|does|tool|package|app|desktop|linux|command)\b",
        r"^(who|what|where|when|why|how)\b",
        r"^(i\s+want|i\s+need|i\s+would\s+like|i['’]?d\s+like)\b",
    )
    if any(re.search(pattern, text, re.IGNORECASE) for pattern in prompt_starter_patterns):
        return False
    try:
        tokens = shlex.split(text)
    except ValueError:
        tokens = text.split()
    if not tokens:
        return False
    first = tokens[0]
    if any(op in text for op in ("|", ">", "<", "&&", "||", ";", "&")):
        return True
    if any(re.match(r"^-[a-zA-Z0-9]|^--[a-zA-Z0-9]", t) for t in tokens[1:]):
        return True
    if first.startswith(("./", "../", "/", "~")):
        return True
    if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", first):
        return True
    ambiguous_commands = frozenset({
        "make", "find", "test", "file", "which", "write", "time", "date",
        "link", "read", "type", "id", "who", "man", "info", "groups", "users",
    })
    english_function_words = frozenset({
        "a", "an", "the", "in", "on", "using", "with", "for", "to", "from",
        "into", "about", "me", "my", "your", "our", "their", "it", "this",
        "that", "these", "those", "how", "what", "why", "is", "are", "was",
        "were", "be", "been", "being", "can", "could", "should", "would",
        "please", "pls", "help", "simple", "easy",
    })
    if first.lower() in ambiguous_commands and len(tokens) >= 3:
        if any(t.lower() in english_function_words for t in tokens[1:]):
            return False
    if first.lower() in SHELL_BUILTINS:
        return True
    if shutil.which(first):
        return True
    try:
        from .knowledge_db import get_mandb_commands
        if first.lower() in get_mandb_commands():
            return True
    except Exception:
        pass
    if len(tokens) == 1 and (len(first) <= 2 or not first.isalpha()):
        return True
    return False


def handle_shell_command(cmd_str: str, *, console: Any, change_directory: Callable[[str], None]) -> int:
    """Execute user shell input, preserving the existing shell warning policy."""
    if cmd_str.startswith("!"):
        cmd_str = cmd_str[1:].strip()
    elif cmd_str.startswith("$ "):
        cmd_str = cmd_str[2:].strip()
    try:
        tokens = shlex.split(cmd_str)
    except ValueError:
        tokens = cmd_str.split()
    if tokens:
        first = tokens[0]
        if any(t in DESTRUCTIVE_COMMANDS or t.startswith("mkfs") for t in tokens):
            console.print(Panel(
                f"[bold yellow]⚠️ Safety Warning:[/bold yellow] This command can remove data or modify filesystems.\n"
                f"Command: [bold cyan]{cmd_str}[/bold cyan]", border_style="yellow",
            ))
            ans = Prompt.ask("Do you really want to run this? [y/N]", default="n")
            if ans.casefold() not in {"y", "yes"}:
                console.print("[yellow]Cancelled.[/yellow]")
                return 130
        if first == "cd":
            change_directory(tokens[1] if len(tokens) > 1 else "~")
            return 0
    try:
        res = subprocess.run(cmd_str, shell=True, executable="/bin/bash")
        if res.returncode == 127 and tokens:
            first = tokens[0]
            cmd_not_found = shutil.which("command-not-found") or "/usr/lib/command-not-found"
            if Path(cmd_not_found).is_file():
                cnf = subprocess.run([cmd_not_found, first], capture_output=True, text=True)
                msg = (cnf.stderr or cnf.stdout).strip()
                if msg:
                    console.print(f"[dim]{msg}[/dim]")
        return res.returncode
    except Exception as err:
        console.print(f"[red]Error: {err}[/red]")
        return 1


def handle_cd(arg: str, *, console: Any) -> None:
    target = arg.strip()
    if not target or target == "~":
        dest = Path.home()
    elif target == "-":
        dest = Path(os.environ.get("OLDPWD", str(Path.home())))
    else:
        dest = Path(target).expanduser()
    try:
        old = os.getcwd()
        os.chdir(dest)
        os.environ["OLDPWD"] = old
        os.environ["PWD"] = os.getcwd()
    except Exception as err:
        console.print(f"[red]cd: {err}[/red]")
