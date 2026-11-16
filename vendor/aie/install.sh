#!/usr/bin/env bash
# A dedicated venv keeps AIE out of the distribution's managed Python environment.
set -euo pipefail

show_help() {
    cat <<'EOF'
Usage: bash install.sh [OPTIONS]
       curl <reviewed-installer-url> | bash -s -- [OPTIONS]

Install a valid adjacent local checkout, otherwise the latest stable aie on PyPI.
  --prefix DIR         Install to DIR/bin and DIR/share/aie/venv (default ~/.local)
  --venv               Use the dedicated venv (the default)
  --dev                Include development dependencies (local checkout only)
  --setup              Opt in to indexing local manual pages; never runs a wizard
  --pull-model MODEL   Explicitly consent to downloading this Ollama model
  --non-interactive    Disable all prompts (also automatic without a terminal)
  --no-modify-path     Do not append PATH entries to shell startup files
  --uninstall          Remove only this installer's owned venv and matching link
  -h, --help           Show help without modifying anything

No models, knowledge packs, shell hotkeys, or system packages are installed
automatically. pip may need network access; use PIP_NO_INDEX/PIP_FIND_LINKS
with pre-provisioned dependencies for an offline installation.
EOF
}

die() { printf 'Error: %s\n' "$*" >&2; exit 1; }
confirm() {
    local answer
    [[ "$interactive" == 1 ]] || return 1
    printf '%s [y/N] ' "$1"
    IFS= read -r -t 30 answer || return 1
    [[ "$answer" == y || "$answer" == Y || "$answer" == yes || "$answer" == YES ]]
}

# All external setup operations have a deadline and cannot consume a piped script.
bounded() {
    local seconds="$1"
    shift
    python3 -c 'import os, signal, subprocess, sys
process = subprocess.Popen(sys.argv[2:], stdin=subprocess.DEVNULL, start_new_session=True)
try:
    sys.exit(process.wait(timeout=int(sys.argv[1])))
except subprocess.TimeoutExpired:
    os.killpg(process.pid, signal.SIGKILL)
    process.wait()
    print("Operation timed out", file=sys.stderr)
    sys.exit(124)
' "$seconds" "$@" </dev/null
}

main() {
    # Parse help before inspecting HOME, the source path, or creating directories.
    for arg in "$@"; do
        if [[ "$arg" == --help || "$arg" == -h ]]; then show_help; return; fi
    done
    local prefix="${HOME:-}/.local" setup=0 dev=0 uninstall=0 modify_path=1
    local interactive=0 model="" source="" spec="aie" script_path="${BASH_SOURCE[0]:-}"
    [[ -t 0 && -t 1 ]] && interactive=1
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --prefix|--pull-model)
                [[ $# -ge 2 && -n "$2" && "$2" != --* ]] || die "$1 requires a value"
                if [[ "$1" == --prefix ]]; then prefix="$2"; else model="$2"; fi
                shift 2 ;;
            --setup) setup=1; shift ;;
            --dev) dev=1; shift ;;
            --venv) shift ;;
            --non-interactive) interactive=0; shift ;;
            --no-modify-path) modify_path=0; shift ;;
            --uninstall) uninstall=1; shift ;;
            *) die "Unknown option: $1 (see --help)" ;;
        esac
    done
    [[ -n "${HOME:-}" && "$HOME" == /* ]] || die 'HOME must be an absolute directory'
    command -v python3 >/dev/null || die 'Python 3.10+ and its venv module are required'
    python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' </dev/null || die 'Python 3.10+ is required'
    prefix="$(python3 -c 'import os, sys; print(os.path.realpath(os.path.expanduser(sys.argv[1])))' "$prefix")"
    [[ "$prefix" != / && "$prefix" != *:* && "$prefix" != *$'\n'* && "$prefix" != *$'\r'* ]] || die 'Unsafe prefix (root, colon, or newline)'
    [[ -z "$model" || "$model" =~ ^[a-zA-Z0-9][a-zA-Z0-9._:/-]*$ ]] || die 'Invalid Ollama model name'
    local bin="$prefix/bin" share="$prefix/share/aie" venv="$prefix/share/aie/venv"
    local marker="$venv/.aie-installer-owned" link="$bin/aie"
    [[ ! -L "$prefix/share" && ! -L "$share" && ! -L "$venv" && ! -L "$bin" ]] || die 'Refusing symlinked installation directories'

    if [[ "$uninstall" == 1 ]]; then
        if [[ -L "$link" && "$(readlink "$link")" == "$venv/bin/aie" ]]; then rm -- "$link"; fi
        if [[ -f "$marker" && ! -L "$marker" ]] && grep -Fxq 'aie-installer-v1' "$marker"; then
            rm -rf -- "$venv"
        elif [[ -e "$venv" ]]; then
            printf 'Kept unmarked venv: %s\n' "$venv"
        fi
        printf 'Uninstalled owned files only. Knowledge, configuration, and shell startup files were preserved.\n'
        return
    fi

    if [[ -e "$link" || -L "$link" ]]; then
        [[ -L "$link" && "$(readlink "$link")" == "$venv/bin/aie" ]] || die "Refusing to replace $link"
    fi
    if [[ -e "$venv" ]]; then
        [[ -f "$marker" && ! -L "$marker" ]] && grep -Fxq 'aie-installer-v1' "$marker" || die "Refusing unowned venv: $venv"
    fi
    if [[ -n "$script_path" && -f "$script_path" ]]; then
        source="$(cd -- "$(dirname -- "$script_path")" && pwd -P)"
        if [[ -f "$source/pyproject.toml" && -f "$source/src/aie/__init__.py" && -f "$source/src/aie/assistant.py" && -f "$source/src/aie/knowledge/index.json" ]] &&
            grep -Eq '^name = "aie"$' "$source/pyproject.toml"; then
            spec="$source"
        fi
    fi
    if [[ "$dev" == 1 ]]; then
        [[ "$spec" != aie ]] || die '--dev requires a valid local checkout'
        spec+='[dev]'
    fi
    printf 'Installing %s into %s\n' "$spec" "$venv"
    mkdir -p -- "$bin" "$share"
    if [[ ! -d "$venv" ]]; then
        mkdir -- "$venv"
        printf 'aie-installer-v1\n' > "$marker"
    fi
    bounded 120 python3 -m venv "$venv" || die 'Cannot create venv; install your distribution python3-venv package'
    bounded 900 "$venv/bin/python" -m pip --disable-pip-version-check --no-input install \
        --timeout 30 --retries 1 --upgrade "$spec"
    [[ -x "$venv/bin/aie" ]] || die 'Installed package did not provide an aie entry point'
    ln -sfn -- "$venv/bin/aie" "$link"

    if [[ "$modify_path" == 1 ]]; then
        # POSIX single quoting works in .profile as well as Bash/Zsh, even for '$' and quotes.
        local quoted="'${bin//\'/\'\\\'\'}'" path_line rc
        printf -v path_line 'case ":${PATH-}:" in *:%s:*) ;; *) PATH=%s"${PATH:+:$PATH}"; export PATH ;; esac # AIE PATH' "$quoted" "$quoted"
        local rc_files=("$HOME/.profile" "$HOME/.bashrc")
        if [[ "${SHELL:-}" == */zsh || -f "${ZDOTDIR:-$HOME}/.zshrc" ]]; then
            rc_files+=("${ZDOTDIR:-$HOME}/.zshrc")
        fi
        for rc in "${rc_files[@]}"; do
            if ! grep -Fxq -- "$path_line" "$rc" 2>/dev/null; then
                printf '\n%s\n' "$path_line" >> "$rc"
            fi
        done
        printf 'PATH configured for new shells. For this shell: %s\n' "$path_line"
    fi
    printf 'Installed: %s\n' "$link"
    if [[ "$setup" == 1 ]] || confirm 'Index locally installed manual pages (no download)?'; then
        bounded 600 "$link" --index-mandb || printf 'Manual-page indexing failed; retry with aie --index-mandb.\n' >&2
    fi
    if command -v ollama >/dev/null && bounded 5 ollama list >/dev/null 2>&1; then
        printf 'Ollama CLI and daemon are available.\n'
        if [[ -z "$model" ]] && confirm 'Download the optional Ollama model qwen3.5:0.8b?'; then model='qwen3.5:0.8b'; fi
        if [[ -n "$model" ]]; then bounded 1800 ollama pull "$model"; fi
    else
        printf 'Ollama CLI or daemon unavailable; core offline knowledge remains usable (--provider offline).\n'
        [[ -z "$model" ]] || die 'Model not pulled. Install/start Ollama and explicitly retry --pull-model'
    fi
}

main "$@"
