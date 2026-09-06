#!/usr/bin/env bash
# ==============================================================================
# AIE (AI Engine) - Offline-First Local AI Terminal Assistant Installer
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_PREFIX="${HOME}/.local"
BIN_DIR="${INSTALL_PREFIX}/bin"
SHARE_DIR="${INSTALL_PREFIX}/share/aie"
VENV_DIR="${SHARE_DIR}/venv"

COLOR_GREEN="\033[1;32m"
COLOR_CYAN="\033[1;36m"
COLOR_YELLOW="\033[1;33m"
COLOR_RED="\033[1;31m"
COLOR_RESET="\033[0m"

log_info() {
    printf "${COLOR_CYAN}[INFO]${COLOR_RESET} %s\n" "$1"
}

log_success() {
    printf "${COLOR_GREEN}[SUCCESS]${COLOR_RESET} %s\n" "$1"
}

log_warn() {
    printf "${COLOR_YELLOW}[WARN]${COLOR_RESET} %s\n" "$1"
}

log_error() {
    printf "${COLOR_RED}[ERROR]${COLOR_RESET} %s\n" "$1" >&2
}

show_help() {
    cat <<EOF
AIE Installer

Usage:
    ./install.sh [OPTIONS]

Options:
    -h, --help       Show this help message
    --pipx           Force installation using pipx
    --venv           Force installation using standalone ~/.local/share/aie/venv
    --dev            Install with development dependencies
    --uninstall      Uninstall AIE and remove symlinks and venv
EOF
}

uninstall_aie() {
    log_info "Uninstalling AIE..."
    if command -v pipx >/dev/null 2>&1 && pipx list 2>/dev/null | grep -q "package aie"; then
        pipx uninstall aie || true
    fi

    if [[ -L "${BIN_DIR}/aie" || -f "${BIN_DIR}/aie" ]]; then
        rm -f "${BIN_DIR}/aie"
        log_info "Removed ${BIN_DIR}/aie"
    fi

    if [[ -d "${SHARE_DIR}" ]]; then
        rm -rf "${SHARE_DIR}"
        log_info "Removed ${SHARE_DIR}"
    fi

    # Try uninstalling shell integration if aie is still executable
    if [[ -x "${SCRIPT_DIR}/aie" ]]; then
        "${SCRIPT_DIR}/aie" --uninstall-integration >/dev/null 2>&1 || true
    fi

    log_success "AIE has been uninstalled."
    exit 0
}

check_python() {
    if ! command -v python3 >/dev/null 2>&1; then
        log_error "Python 3 is required but not installed."
        exit 1
    fi

    local py_ver
    py_ver="$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
    local major="${py_ver%%.*}"
    local minor="${py_ver##*.}"

    if [[ "${major}" -lt 3 || ("${major}" -eq 3 && "${minor}" -lt 10) ]]; then
        log_error "Python 3.10 or higher is required (found ${py_ver})."
        exit 1
    fi
    log_info "Found Python ${py_ver}"
}

main() {
    local method="auto"
    local dev_mode=0

    while [[ $# -gt 0 ]]; do
        case "$1" in
            -h|--help)
                show_help
                exit 0
                ;;
            --uninstall)
                uninstall_aie
                ;;
            --pipx)
                method="pipx"
                shift
                ;;
            --venv)
                method="venv"
                shift
                ;;
            --dev)
                dev_mode=1
                shift
                ;;
            *)
                log_error "Unknown option: $1"
                show_help
                exit 1
                ;;
        esac
    done

    check_python

    mkdir -p "${BIN_DIR}"

    if [[ "${method}" == "auto" ]]; then
        if command -v pipx >/dev/null 2>&1; then
            method="pipx"
        else
            method="venv"
        fi
    fi

    if [[ "${method}" == "pipx" ]]; then
        log_info "Installing via pipx..."
        local extra_flag=""
        if [[ ${dev_mode} -eq 1 ]]; then
            extra_flag="[dev]"
        fi
        pipx install "${SCRIPT_DIR}${extra_flag}" --force
    else
        log_info "Installing into dedicated virtual environment (${VENV_DIR})..."
        mkdir -p "${SHARE_DIR}"
        if [[ ! -d "${VENV_DIR}" ]]; then
            python3 -m venv "${VENV_DIR}"
        fi
        "${VENV_DIR}/bin/pip" install --upgrade pip setuptools wheel
        local pkg_spec="${SCRIPT_DIR}"
        if [[ ${dev_mode} -eq 1 ]]; then
            pkg_spec="${SCRIPT_DIR}[dev]"
        fi
        "${VENV_DIR}/bin/pip" install "${pkg_spec}"
        ln -sf "${VENV_DIR}/bin/aie" "${BIN_DIR}/aie"
    fi

    # Ensure binary is executable
    chmod +x "${BIN_DIR}/aie" 2>/dev/null || true

    log_success "AIE installed successfully to ${BIN_DIR}/aie"

    # Verify PATH
    if [[ ":$PATH:" != *":${BIN_DIR}:"* ]]; then
        log_warn "${BIN_DIR} is not in your PATH."
        log_warn "Add the following line to your ~/.bashrc or ~/.zshrc:"
        echo "    export PATH=\"\${HOME}/.local/bin:\$PATH\""
    fi

    echo ""
    log_info "Try running:"
    echo "    aie --version"
    echo "    aie \"how to check disk space\""
    echo "    aie --repl"
    echo "    aie --install-integration  # Enables Alt+I hotkey in Bash"
}

main "$@"
