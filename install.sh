#!/bin/sh
set -e
#======================================================
# SimpleMode OS — Single-Command Installer
#
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/jeevan72/smos/main/install.sh | sh
#
# Optional controls:
#   SMOS_INTERACTIVE=auto|always|never
#   SMOS_REF=<git-commit-or-tag>
#   SMOS_SHA256=<source-archive-sha256>
#======================================================

RC='\033[0m'
RED='\033[31m'
GREEN='\033[32m'
YELLOW='\033[33m'
CYAN='\033[36m'

SMOS_INTERACTIVE="${SMOS_INTERACTIVE:-auto}"
SMOS_REF="${SMOS_REF:-}"
SMOS_SHA256="${SMOS_SHA256:-}"
SMOS_BRANCH="main"
SMOS_INSTALL_ROOT="${HOME}/.local/share/simplemode"
SMOS_BIN_DIR="${HOME}/.local/bin"
SMOS_DESKTOP_DIR="${HOME}/.local/share/applications"
SMOS_UI_ENABLED=false

LINUTIL_VERSION="2026.07.17"
LINUTIL_RELEASE_BASE="https://github.com/ChrisTitusTech/linutil/releases/download/${LINUTIL_VERSION}"

fail() {
    printf "%b\n" "${RED}Error: $1${RC}" >&2
    exit 1
}

info() {
    printf "%b\n" "${CYAN}$1${RC}"
}

warn() {
    printf "%b\n" "${YELLOW}$1${RC}" >&2
}

success() {
    printf "%b\n" "${GREEN}$1${RC}"
}

terminal_available() {
    [ -r /dev/tty ] && [ -w /dev/tty ] || return 1
    : </dev/tty >/dev/tty 2>/dev/null
}

tty_printf() {
    format="$1"
    shift
    printf "$format" "$@" > /dev/tty
}

tty_read() {
    IFS= read -r "$1" < /dev/tty
}

configure_interactive_mode() {
    case "${SMOS_INTERACTIVE}" in
        auto)
            if terminal_available; then
                SMOS_UI_ENABLED=true
            fi
            ;;
        always)
            terminal_available || fail "SMOS_INTERACTIVE=always requires a controlling terminal."
            SMOS_UI_ENABLED=true
            ;;
        never)
            SMOS_UI_ENABLED=false
            ;;
        *)
            fail "SMOS_INTERACTIVE must be auto, always, or never."
            ;;
    esac
}

ui_info() {
    if [ "${SMOS_UI_ENABLED}" = true ]; then
        tty_printf "%b\n" "${CYAN}$1${RC}"
    else
        info "$1"
    fi
}

ui_warn() {
    if [ "${SMOS_UI_ENABLED}" = true ]; then
        tty_printf "%b\n" "${YELLOW}$1${RC}"
    else
        warn "$1"
    fi
}

ui_step() {
    if [ "${SMOS_UI_ENABLED}" = true ]; then
        tty_printf "%b\n" "${GREEN}[✓]${RC} $1"
    else
        info "$1"
    fi
}

preflight_environment() {
    if [ "$(id -u)" -eq 0 ]; then
        fail "Do not run this installer as root. Run it as your normal desktop user."
    fi

    command -v curl >/dev/null 2>&1 || fail "curl is required. Install curl and run this command again."
    command -v sudo >/dev/null 2>&1 || fail "sudo is required to install system dependencies."
    command -v apt-get >/dev/null 2>&1 || fail "This installer supports Debian/Ubuntu systems with apt-get."
    command -v tar >/dev/null 2>&1 || fail "tar is required to extract the SimpleMode source."
    command -v sha256sum >/dev/null 2>&1 || fail "sha256sum is required for release verification."

    case "$(uname -m)" in
        x86_64|amd64)
            LINUTIL_ASSET="linutil"
            LINUTIL_SHA256="3e7dd8da45b644e7af3ff29bfba391ebd13772865eeefb55ea88a48c74f7d1ff"
            ;;
        aarch64|arm64)
            LINUTIL_ASSET="linutil-aarch64"
            LINUTIL_SHA256="0504580240adc8977c831d18030469dd3c3848ce8fed3b310d94374899a8b708"
            ;;
        *)
            fail "Unsupported architecture: $(uname -m)."
            ;;
    esac

    if [ -n "${SMOS_REF}" ]; then
        SMOS_ARCHIVE_URL="https://github.com/jeevan72/smos/archive/${SMOS_REF}.tar.gz"
        SMOS_LABEL="ref ${SMOS_REF}"
        [ -n "${SMOS_SHA256}" ] || fail "SMOS_SHA256 is required when SMOS_REF is set."
    elif [ -n "${SMOS_SHA256}" ]; then
        fail "SMOS_SHA256 requires a pinned SMOS_REF."
    else
        SMOS_ARCHIVE_URL="https://github.com/jeevan72/smos/archive/refs/heads/${SMOS_BRANCH}.tar.gz"
        SMOS_LABEL="branch ${SMOS_BRANCH}"
    fi

    if [ -n "${SMOS_SHA256}" ]; then
        [ "${#SMOS_SHA256}" -eq 64 ] || fail "SMOS_SHA256 must be a 64-character SHA-256 digest."
        case "${SMOS_SHA256}" in
            *[!0123456789abcdefABCDEF]*) fail "SMOS_SHA256 must contain only hexadecimal characters." ;;
        esac
    fi

    # Select the available PolicyKit package without relying on base-distro
    # branding fields in /etc/os-release.
    if apt-cache show policykit-1 >/dev/null 2>&1; then
        POLKIT_PKG="policykit-1"
    else
        POLKIT_PKG="polkitd pkexec"
    fi

    REQUIRED_PKGS="python3 python3-gi gir1.2-gtk-4.0 ${POLKIT_PKG} python3-pip python3-venv whiptail curl tar tesseract-ocr tesseract-ocr-eng gnome-software xdg-utils"
    OPTIONAL_PKGS="dialog git wget flatpak gnome-terminal gnome-shell-extensions gnome-shell-extension-dash-to-panel gnome-shell-extension-ubuntu-dock gnome-software-plugin-snap gnome-software-plugin-flatpak snapd wine"
}

show_preflight() {
    if [ -n "${SMOS_REF}" ]; then
        :
    else
        ui_warn "Installing from moving branch tip (${SMOS_BRANCH}) without source verification."
    fi
    ui_info "SimpleMode OS installer"
    ui_info "Source: ${SMOS_LABEL}"
    ui_info "Target: ${SMOS_INSTALL_ROOT}"
    ui_info "Architecture: $(uname -m)"
    if [ -e "${SMOS_INSTALL_ROOT}" ]; then
        ui_info "Existing installation: it will be replaced after staging."
    else
        ui_info "Existing installation: none detected."
    fi
}

confirm_install() {
    [ "${SMOS_UI_ENABLED}" = true ] || return 0
    tty_printf "\nInstall required system packages and SimpleMode now? [y/N] "
    answer=""
    if ! tty_read answer; then
        return 130
    fi
    case "${answer}" in
        y|Y|yes|YES|Yes) return 0 ;;
        *) tty_printf "Installation cancelled.\n"; return 130 ;;
    esac
}

ensure_path() {
    case ":${PATH}:" in
        *":${SMOS_BIN_DIR}:"*) ;;
        *) export PATH="${SMOS_BIN_DIR}:${PATH}" ;;
    esac

    for rcfile in "${HOME}/.profile" "${HOME}/.bashrc"; do
        if [ -f "${rcfile}" ] || [ "${rcfile}" = "${HOME}/.profile" ]; then
            if ! grep -Fqs 'SimpleMode OS user commands' "${rcfile}" 2>/dev/null; then
                printf '\n# SimpleMode OS user commands\nexport PATH="$HOME/.local/bin:$PATH"\n' >> "${rcfile}"
            fi
        fi
    done
}

install_system_packages() {
    ui_info "Installing required system packages..."
    # shellcheck disable=SC2086
    sudo apt-get update
    # shellcheck disable=SC2086
    sudo apt-get install -y ${REQUIRED_PKGS} || fail "Required package installation failed."

    if command -v xdg-mime >/dev/null 2>&1; then
        xdg-mime default gnome-software-local-file-packagekit.desktop \
            application/vnd.debian.binary-package || true
        xdg-mime default gnome-software-local-file-packagekit.desktop \
            application/x-deb || true
        xdg-mime default gnome-software-local-file-snap.desktop \
            application/vnd.snap || true
        for mime_type in application/vnd.flatpak application/vnd.flatpak.ref application/vnd.flatpak.repo; do
            xdg-mime default gnome-software-local-file-flatpak.desktop "${mime_type}" || true
        done
    fi

    for pkg in ${OPTIONAL_PKGS}; do
        if ! sudo apt-get install -y "${pkg}" >/dev/null 2>&1; then
            ui_warn "Optional package unavailable: ${pkg}"
        fi
    done
    if command -v flatpak >/dev/null 2>&1; then
        flatpak remote-add --user --if-not-exists flathub \
            https://dl.flathub.org/repo/flathub.flatpakrepo >/dev/null 2>&1 \
            || ui_warn "Flathub could not be configured; add it later from Software settings."
    fi
    ui_step "System packages ready"
}

create_transaction_state() {
    TMP_ROOT="$(mktemp -d)"
    BACKUP_DIR=""
    USER_BACKUP_DIR="${TMP_ROOT}/user-backup"
    USER_STATE_BACKED_UP=false
    INSTALL_SWAPPED=false
    INSTALL_FINALIZED=false
    ARCHIVE="${TMP_ROOT}/simplemode.tar.gz"
    SOURCE_DIR="${TMP_ROOT}/source"
    STAGE_DIR="${TMP_ROOT}/stage"
    trap cleanup 0
    trap 'exit 130' HUP INT TERM
}

backup_user_file() {
    key="$1"
    path="$2"
    mkdir -p "${USER_BACKUP_DIR}"
    if [ -e "${path}" ] || [ -L "${path}" ]; then
        cp -a "${path}" "${USER_BACKUP_DIR}/${key}" || fail "Could not back up ${path}."
        : > "${USER_BACKUP_DIR}/${key}.present"
    else
        : > "${USER_BACKUP_DIR}/${key}.absent"
    fi
}

backup_user_state() {
    ui_info "Backing up user installation files..."
    backup_user_file "linutil" "${SMOS_BIN_DIR}/linutil"
    backup_user_file "simplemode-onboarding" "${SMOS_BIN_DIR}/simplemode-onboarding"
    backup_user_file "simplemode-wizard" "${SMOS_BIN_DIR}/simplemode-wizard"
    backup_user_file "simplemode-assistant" "${SMOS_BIN_DIR}/simplemode-assistant"
    backup_user_file "simplemode-mcp" "${SMOS_BIN_DIR}/simplemode-mcp"
    backup_user_file "simplemode-agents" "${SMOS_BIN_DIR}/simplemode-agents"
    backup_user_file "simplemode-dictation" "${SMOS_BIN_DIR}/simplemode-dictation"
    backup_user_file "simplemode-ocr" "${SMOS_BIN_DIR}/simplemode-ocr"
    backup_user_file "ocr" "${SMOS_BIN_DIR}/ocr"
    backup_user_file "aie" "${SMOS_BIN_DIR}/aie"
    backup_user_file "simplemode" "${SMOS_BIN_DIR}/simplemode"
    backup_user_file "bashrc" "${HOME}/.bashrc"
    backup_user_file "profile" "${HOME}/.profile"
    backup_user_file "desktop-entry" "${SMOS_DESKTOP_DIR}/simplemode-onboarding.desktop"
    backup_user_file "wine-desktop-entry" "${SMOS_DESKTOP_DIR}/simplemode-wine.desktop"
    backup_user_file "ocr-desktop-entry" "${SMOS_DESKTOP_DIR}/simplemode-ocr.desktop"
    backup_user_file "center-autostart" "${HOME}/.config/autostart/simplemode-center.desktop"
    USER_STATE_BACKED_UP=true
}

restore_user_file() {
    key="$1"
    path="$2"
    if [ -f "${USER_BACKUP_DIR}/${key}.present" ]; then
        rm -f "${path}"
        mkdir -p "$(dirname "${path}")"
        cp -a "${USER_BACKUP_DIR}/${key}" "${path}" || true
    elif [ -f "${USER_BACKUP_DIR}/${key}.absent" ]; then
        rm -f "${path}"
    fi
}

restore_user_state() {
    restore_user_file "linutil" "${SMOS_BIN_DIR}/linutil"
    restore_user_file "simplemode-onboarding" "${SMOS_BIN_DIR}/simplemode-onboarding"
    restore_user_file "simplemode-wizard" "${SMOS_BIN_DIR}/simplemode-wizard"
    restore_user_file "simplemode-assistant" "${SMOS_BIN_DIR}/simplemode-assistant"
    restore_user_file "simplemode-mcp" "${SMOS_BIN_DIR}/simplemode-mcp"
    restore_user_file "simplemode-agents" "${SMOS_BIN_DIR}/simplemode-agents"
    restore_user_file "simplemode-dictation" "${SMOS_BIN_DIR}/simplemode-dictation"
    restore_user_file "simplemode-ocr" "${SMOS_BIN_DIR}/simplemode-ocr"
    restore_user_file "ocr" "${SMOS_BIN_DIR}/ocr"
    restore_user_file "aie" "${SMOS_BIN_DIR}/aie"
    restore_user_file "simplemode" "${SMOS_BIN_DIR}/simplemode"
    restore_user_file "bashrc" "${HOME}/.bashrc"
    restore_user_file "profile" "${HOME}/.profile"
    restore_user_file "desktop-entry" "${SMOS_DESKTOP_DIR}/simplemode-onboarding.desktop"
    restore_user_file "wine-desktop-entry" "${SMOS_DESKTOP_DIR}/simplemode-wine.desktop"
    restore_user_file "ocr-desktop-entry" "${SMOS_DESKTOP_DIR}/simplemode-ocr.desktop"
    restore_user_file "center-autostart" "${HOME}/.config/autostart/simplemode-center.desktop"
}

cleanup() {
    if [ "${USER_STATE_BACKED_UP:-false}" = true ] && [ "${INSTALL_FINALIZED:-false}" != true ]; then
        restore_user_state
    fi
    if [ "${INSTALL_SWAPPED:-false}" = true ]; then
        rm -rf "${SMOS_INSTALL_ROOT}"
        if [ -n "${BACKUP_DIR:-}" ] && [ -d "${BACKUP_DIR}" ]; then
            mv "${BACKUP_DIR}" "${SMOS_INSTALL_ROOT}"
            printf '%b\n' "${YELLOW}Previous SimpleMode installation restored after failure.${RC}" >&2
        fi
    fi
    if [ -n "${TMP_ROOT:-}" ]; then
        rm -rf "${TMP_ROOT}"
    fi
}

download_source() {
    ui_info "Downloading SimpleMode source..."
    curl -fsSL -o "${ARCHIVE}" "${SMOS_ARCHIVE_URL}" || fail "Could not download SimpleMode source."
    if [ -n "${SMOS_SHA256}" ]; then
        printf '%s  %s\n' "${SMOS_SHA256}" "${ARCHIVE}" | sha256sum -c - >/dev/null 2>&1 \
            || fail "SimpleMode source checksum verification failed."
        ui_step "Source archive checksum verified"
    else
        ui_warn "Source archive downloaded without checksum verification."
    fi
}

extract_and_validate_source() {
    ui_info "Validating and extracting source archive..."
    mkdir -p "${SOURCE_DIR}"
    ARCHIVE_ENTRIES="${TMP_ROOT}/archive-entries"
    tar -tzf "${ARCHIVE}" > "${ARCHIVE_ENTRIES}" || fail "Could not inspect SimpleMode source archive."
    awk '
        BEGIN { ok = 1 }
        /^\// || /(^|\/)\.\.($|\/)/ || /(^|\/)\.git(\/|$)/ { ok = 0; exit }
        END { exit ok ? 0 : 1 }
    ' "${ARCHIVE_ENTRIES}" || fail "SimpleMode source archive contains unsafe entries."
    tar -tvzf "${ARCHIVE}" | awk '$1 ~ /^[lh]/ { bad = 1 } END { exit bad ? 1 : 0 }' \
        || fail "SimpleMode source archive contains links."
    TOP_LEVEL=$(awk -F/ 'NF { print $1; exit }' "${ARCHIVE_ENTRIES}")
    [ -n "${TOP_LEVEL}" ] || fail "SimpleMode source archive is empty."
    awk -F/ -v root="${TOP_LEVEL}" 'NF && $1 != root { bad = 1 } END { exit bad ? 1 : 0 }' "${ARCHIVE_ENTRIES}" \
        || fail "SimpleMode source archive has an invalid layout."
    tar -xzf "${ARCHIVE}" -C "${SOURCE_DIR}" --strip-components=1 || fail "Could not extract SimpleMode source."

    mkdir -p "${STAGE_DIR}"
    cp -a "${SOURCE_DIR}/." "${STAGE_DIR}/"
    [ -f "${STAGE_DIR}/simplemode-onboarding" ] || fail "Source archive has an invalid layout."
    [ -f "${STAGE_DIR}/onboarding/app.py" ] || fail "Source archive is missing onboarding files."
    [ -f "${STAGE_DIR}/aie" ] || fail "Source archive is missing the AI assistant launcher."
    [ -f "${STAGE_DIR}/assistant/ocr.py" ] || fail "Source archive is missing OCR support."
    [ -f "${STAGE_DIR}/tools/agent_ready.py" ] || fail "Source archive is missing agent support."
    [ -f "${STAGE_DIR}/tools/dictation.py" ] || fail "Source archive is missing dictation support."
    [ -f "${STAGE_DIR}/assistant/mcp_server.py" ] || fail "Source archive is missing MCP support."
    [ -f "${STAGE_DIR}/requirements.txt" ] || fail "Source archive is missing runtime requirements."
    chmod +x \
        "${STAGE_DIR}/simplemode-onboarding" \
        "${STAGE_DIR}/simplemode-wizard.sh" \
        "${STAGE_DIR}/simplemode-assistant.sh" \
        "${STAGE_DIR}/aie" \
        "${STAGE_DIR}/run.sh" \
        "${STAGE_DIR}/install.sh" 2>/dev/null || true
    ui_step "Source archive validated"
}

prepare_python_environment() {
    ui_info "Preparing the SimpleMode Python environment..."
    # GTK's PyGObject binding is supplied by python3-gi, not requirements.txt.
    python3 -m venv --system-site-packages "${STAGE_DIR}/venv" || fail "Could not create the SimpleMode Python environment."
    "${STAGE_DIR}/venv/bin/pip" install --quiet --upgrade pip || fail "Could not update pip."
    "${STAGE_DIR}/venv/bin/pip" install --quiet -r "${STAGE_DIR}/requirements.txt" \
        || fail "Could not install Python dependencies."
    if [ "${SMOS_BUILD_RAG_NATIVE:-0}" = "1" ]; then
        "${STAGE_DIR}/venv/bin/python" "${STAGE_DIR}/tools/build_rag_native.py" \
            || ui_info "Native index build failed; using the Python indexer."
    fi
    if [ "${SMOS_INSTALL_HYBRID:-0}" = "1" ]; then
        "${STAGE_DIR}/venv/bin/pip" install --quiet -r "${STAGE_DIR}/requirements-hybrid.txt" \
            || fail "Could not install optional hybrid dependencies; retry without SMOS_INSTALL_HYBRID."
    fi
    ui_step "Python environment ready"
}

install_linutil() {
    ui_info "Verifying Linutil system toolbox..."
    mkdir -p "${SMOS_BIN_DIR}"
    LINUTIL_TARGET="${SMOS_BIN_DIR}/linutil"
    LINUTIL_TMP="${TMP_ROOT}/linutil"
    if [ -f "${LINUTIL_TARGET}" ] && printf '%s  %s\n' "${LINUTIL_SHA256}" "${LINUTIL_TARGET}" | sha256sum -c - >/dev/null 2>&1; then
        ui_step "Linutil ${LINUTIL_VERSION} already verified"
        return 0
    fi
    if ! curl -fsSL -o "${LINUTIL_TMP}" "${LINUTIL_RELEASE_BASE}/${LINUTIL_ASSET}"; then
        fail "Could not download Linutil."
    fi
    printf '%s  %s\n' "${LINUTIL_SHA256}" "${LINUTIL_TMP}" | sha256sum -c - >/dev/null 2>&1 \
        || fail "Linutil checksum verification failed."
    install -m 0755 "${LINUTIL_TMP}" "${LINUTIL_TARGET}" || fail "Could not install Linutil."
    ui_step "Linutil installed and verified"
}

swap_installation() {
    ui_info "Activating staged installation..."
    mkdir -p "$(dirname "${SMOS_INSTALL_ROOT}")"
    if [ -e "${SMOS_INSTALL_ROOT}" ]; then
        BACKUP_DIR="${SMOS_INSTALL_ROOT}.bak.$$"
        mv "${SMOS_INSTALL_ROOT}" "${BACKUP_DIR}" \
            || fail "Could not stage the existing SimpleMode install."
    fi
    if ! mv "${STAGE_DIR}" "${SMOS_INSTALL_ROOT}"; then
        [ -n "${BACKUP_DIR}" ] && mv "${BACKUP_DIR}" "${SMOS_INSTALL_ROOT}"
        fail "Could not replace the existing SimpleMode install."
    fi
    INSTALL_SWAPPED=true
    ui_step "SimpleMode files installed"
}

generate_launchers() {
    ui_info "Generating user launchers..."
    cat > "${SMOS_BIN_DIR}/simplemode-onboarding" <<EOF
#!/bin/sh
set -e
export PYTHONPATH="${SMOS_INSTALL_ROOT}:\${PYTHONPATH:-}"
exec "${SMOS_INSTALL_ROOT}/venv/bin/python" -m onboarding.app "\$@"
EOF

    cat > "${SMOS_BIN_DIR}/simplemode-wizard" <<EOF
#!/bin/sh
set -e
exec bash "${SMOS_INSTALL_ROOT}/simplemode-wizard.sh" "\$@"
EOF

    cat > "${SMOS_BIN_DIR}/simplemode-assistant" <<EOF
#!/bin/sh
set -e
MODE=\$(PYTHONPATH="${SMOS_INSTALL_ROOT}:\${PYTHONPATH:-}" "${SMOS_INSTALL_ROOT}/venv/bin/python" -m onboarding.profile --user-type)
exec "${SMOS_INSTALL_ROOT}/venv/bin/python" "${SMOS_INSTALL_ROOT}/assistant/assistant.py" \\
    --knowledge "${SMOS_INSTALL_ROOT}/knowledge" \\
    --mode "\$MODE" "\$@"
EOF

    cat > "${SMOS_BIN_DIR}/simplemode-agents" <<EOF
#!/bin/sh
set -eu
exec python3 "${SMOS_INSTALL_ROOT}/tools/agent_ready.py" "\$@"
EOF

    cat > "${SMOS_BIN_DIR}/simplemode-mcp" <<EOF
#!/bin/sh
set -e
export SIMPLEMODE_INSTALL_ROOT="${SMOS_INSTALL_ROOT}"
export SIMPLEMODE_KNOWLEDGE_DIR="\${SIMPLEMODE_KNOWLEDGE_DIR:-${SMOS_INSTALL_ROOT}/knowledge}"
exec "\${SIMPLEMODE_MCP_PYTHON:-${SMOS_INSTALL_ROOT}/venv/bin/python}" "${SMOS_INSTALL_ROOT}/assistant/mcp_server.py"
EOF

    cat > "${SMOS_BIN_DIR}/simplemode-dictation" <<EOF
#!/bin/sh
set -e
if [ "\$#" -eq 0 ]; then
    set -- launch
fi
exec "${SMOS_INSTALL_ROOT}/venv/bin/python" "${SMOS_INSTALL_ROOT}/tools/dictation.py" "\$@"
EOF

    cat > "${SMOS_BIN_DIR}/simplemode-ocr" <<EOF
#!/bin/sh
set -e
if [ "\$#" -lt 1 ]; then
    printf '%s\\n' 'Usage: simplemode-ocr IMAGE [--ocr-lang LANG] [--ocr-psm MODE]' >&2
    exit 2
fi
exec "${SMOS_INSTALL_ROOT}/venv/bin/python" "${SMOS_INSTALL_ROOT}/assistant/assistant.py" ocr "\$@"
EOF

    cat > "${SMOS_BIN_DIR}/ocr" <<EOF
#!/bin/sh
set -e
exec "${SMOS_BIN_DIR}/simplemode-ocr" "\$@"
EOF

    cat > "${SMOS_BIN_DIR}/aie" <<EOF
#!/bin/sh
set -e
MODE=\$(PYTHONPATH="${SMOS_INSTALL_ROOT}:\${PYTHONPATH:-}" "${SMOS_INSTALL_ROOT}/venv/bin/python" -m onboarding.profile --user-type)
PROVIDER="\${AIE_PROVIDER:-ollama}"
if [ "\$#" -gt 0 ]; then
    if [ "\$1" = "ocr" ]; then
        shift
        if [ "\$#" -lt 1 ]; then
            printf '%s\\n' 'Usage: aie ocr <image> [--ocr-lang LANG] [--ocr-psm MODE]' >&2
            exit 2
        fi
        exec "${SMOS_INSTALL_ROOT}/venv/bin/python" "${SMOS_INSTALL_ROOT}/assistant/assistant.py" \\
            --knowledge "${SMOS_INSTALL_ROOT}/knowledge" --mode "\$MODE" --provider "\$PROVIDER" ocr "\$@"
    fi
    exec "${SMOS_INSTALL_ROOT}/venv/bin/python" "${SMOS_INSTALL_ROOT}/assistant/assistant.py" \\
        --knowledge "${SMOS_INSTALL_ROOT}/knowledge" --mode "\$MODE" --provider "\$PROVIDER" --ask "\$*"
fi
exec "${SMOS_INSTALL_ROOT}/venv/bin/python" "${SMOS_INSTALL_ROOT}/assistant/assistant.py" \\
    --knowledge "${SMOS_INSTALL_ROOT}/knowledge" --mode "\$MODE" --provider "\$PROVIDER"
EOF

    cat > "${SMOS_BIN_DIR}/simplemode-center" <<EOF
#!/bin/sh
set -e
if [ "\$#" -eq 1 ]; then
    case "\$1" in
        --toggle|--shortcuts)
            if gapplication action org.simplemode.Hub "\${1#--}" 2>/dev/null; then
                exit 0
            fi
            ;;
    esac
fi
export PYTHONPATH="${SMOS_INSTALL_ROOT}:\${PYTHONPATH:-}"
exec "${SMOS_INSTALL_ROOT}/venv/bin/python" -m onboarding.hub "\$@"
EOF

    cat > "${SMOS_BIN_DIR}/simplemode" <<EOF
#!/bin/sh
set -e
if ! PYTHONPATH="${SMOS_INSTALL_ROOT}:\${PYTHONPATH:-}" "${SMOS_INSTALL_ROOT}/venv/bin/python" -m onboarding.profile --valid >/dev/null 2>&1; then
    printf '%s\n' 'No valid configuration found. Launching Onboarding Wizard...'
    if [ -n "\${DISPLAY:-}\${WAYLAND_DISPLAY:-}" ]; then
        if "${SMOS_BIN_DIR}/simplemode-onboarding" "\$@"; then
            exit 0
        fi
    fi
    exec "${SMOS_BIN_DIR}/simplemode-wizard" --skip-desktop
fi
MODE=\$(PYTHONPATH="${SMOS_INSTALL_ROOT}:\${PYTHONPATH:-}" "${SMOS_INSTALL_ROOT}/venv/bin/python" -m onboarding.profile --user-type)
exec "${SMOS_INSTALL_ROOT}/venv/bin/python" "${SMOS_INSTALL_ROOT}/assistant/assistant.py" \\
    --knowledge "${SMOS_INSTALL_ROOT}/knowledge" \\
    --mode "\$MODE" "\$@"
EOF

    chmod 0755 \
        "${SMOS_BIN_DIR}/simplemode-onboarding" \
        "${SMOS_BIN_DIR}/simplemode-wizard" \
        "${SMOS_BIN_DIR}/simplemode-assistant" \
        "${SMOS_BIN_DIR}/simplemode-mcp" \
        "${SMOS_BIN_DIR}/simplemode-agents" \
        "${SMOS_BIN_DIR}/simplemode-dictation" \
        "${SMOS_BIN_DIR}/simplemode-ocr" \
        "${SMOS_BIN_DIR}/ocr" \
        "${SMOS_BIN_DIR}/aie" \
        "${SMOS_BIN_DIR}/simplemode-center" \
        "${SMOS_BIN_DIR}/simplemode"
    ui_step "Launchers generated"
}

configure_interceptor() {
    ui_info "Configuring Bash command interceptor..."
    rcfile="${HOME}/.bashrc"
    marker="SimpleMode OS command interceptor"
    if ! grep -Fqs "${marker}" "${rcfile}" 2>/dev/null; then
        if [ ! -f "${rcfile}" ]; then
            touch "${rcfile}"
        fi
        cat >> "${rcfile}" <<INTERCEPTOR

# --- ${marker} ---
if [ -f "${SMOS_INSTALL_ROOT}/assistant/interceptor.py" ]; then
    if declare -f command_not_found_handle >/dev/null 2>&1 && ! declare -f original_command_not_found_handle >/dev/null 2>&1; then
        eval "original_\$(declare -f command_not_found_handle)"
    fi
    command_not_found_handle() {
        "${SMOS_INSTALL_ROOT}/venv/bin/python" "${SMOS_INSTALL_ROOT}/assistant/interceptor.py" "\$@"
        local _smos_rc=\$?
        if [ \$_smos_rc -eq 127 ] && declare -f original_command_not_found_handle >/dev/null 2>&1; then
            original_command_not_found_handle "\$@"
        elif [ \$_smos_rc -eq 127 ]; then
            printf 'bash: %s: command not found\\n' "\$1" >&2
        fi
        return \$_smos_rc
    }
fi
INTERCEPTOR
    fi
    ui_step "Bash interceptor configured"
}

install_desktop_entry() {
    ui_info "Installing desktop menu entry..."
    mkdir -p "${SMOS_DESKTOP_DIR}"
    local icon_dir="${HOME}/.local/share/icons/hicolor/scalable/apps"
    mkdir -p "${icon_dir}"
    cp "${SMOS_INSTALL_ROOT}/debian/branding/icons/simplemode.svg" "${icon_dir}/simplemode.svg"
    mkdir -p "${HOME}/.local/share/icons/hicolor/512x512/apps"
    cp "${SMOS_INSTALL_ROOT}/debian/branding/icons/simplemode.png" \
        "${HOME}/.local/share/icons/hicolor/512x512/apps/simplemode.png"
    desktop_exec=$(printf '%s' "${SMOS_BIN_DIR}/simplemode-onboarding" | sed 's/[\\ ]/\\\\&/g')
    cat > "${SMOS_DESKTOP_DIR}/simplemode-onboarding.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=SimpleMode setup
Comment=Choose your desktop style, accessibility mode, and software
TryExec=${desktop_exec}
Exec=${desktop_exec}
Icon=${icon_dir}/simplemode.svg
Terminal=false
StartupNotify=true
Categories=Settings;System;
Keywords=SimpleMode;setup;onboarding;desktop;
EOF

    center_exec=$(printf '%s' "${SMOS_BIN_DIR}/simplemode-center" | sed 's/[\\ ]/\\\\&/g')
    mkdir -p "${HOME}/.config/autostart"
    cat > "${HOME}/.config/autostart/simplemode-center.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=SimpleMode app center
Exec=${center_exec} --background
TryExec=${center_exec}
OnlyShowIn=GNOME;Unity;
X-GNOME-Autostart-enabled=true
Terminal=false
EOF
    cat > "${SMOS_DESKTOP_DIR}/simplemode-center.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=SimpleMode
Comment=Open applications, settings, and SimpleMode help
TryExec=${center_exec}
Exec=${center_exec}
Icon=${icon_dir}/simplemode.svg
Terminal=false
StartupNotify=true
Categories=System;Settings;
Keywords=SimpleMode;applications;settings;help;
EOF

    ocr_exec=$(printf '%s' "${SMOS_BIN_DIR}/simplemode-ocr" | sed 's/[\\ ]/\\\\&/g')
    cat > "${SMOS_DESKTOP_DIR}/simplemode-ocr.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=SimpleMode OCR
Comment=Extract text from an image with local Tesseract OCR
TryExec=${ocr_exec}
Exec=${ocr_exec} %f
Icon=${icon_dir}/simplemode.svg
Terminal=true
StartupNotify=true
Categories=Utility;Accessibility;
MimeType=image/png;image/jpeg;image/tiff;image/bmp;image/webp;
Keywords=OCR;Tesseract;image;text;scan;
EOF

    cat > "${SMOS_DESKTOP_DIR}/simplemode-wine.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Windows application (Wine)
Comment=Run a Windows installer or application with Wine
Exec=wine %f
TryExec=wine
Icon=application-x-ms-dos-executable
Terminal=false
NoDisplay=true
MimeType=application/x-ms-dos-executable;application/x-msdownload;application/x-msdos-program;application/vnd.microsoft.portable-executable;
EOF
    if command -v wine >/dev/null 2>&1 && command -v xdg-mime >/dev/null 2>&1; then
        for mime_type in application/x-ms-dos-executable application/x-msdownload application/x-msdos-program application/vnd.microsoft.portable-executable; do
            xdg-mime default simplemode-wine.desktop "${mime_type}" || true
        done
    fi

    if command -v update-desktop-database >/dev/null 2>&1; then
        update-desktop-database "${SMOS_DESKTOP_DIR}" >/dev/null 2>&1 || true
    fi
    if command -v gsettings >/dev/null 2>&1 && [ -n "${DBUS_SESSION_BUS_ADDRESS:-}" ]; then
        gsettings set org.gnome.shell favorite-apps \
            "['simplemode-center.desktop', 'simplemode-onboarding.desktop', 'org.gnome.Software.desktop', 'firefox.desktop', 'org.gnome.Nautilus.desktop', 'org.gnome.Terminal.desktop', 'org.gnome.Settings.desktop']" \
            >/dev/null 2>&1 || true
    fi
    ui_step "Desktop entry installed"
}

run_smoke_checks() {
    ui_info "Running install smoke checks..."
    [ -f "${SMOS_INSTALL_ROOT}/onboarding/catalog.toml" ] || fail "Missing onboarding catalog after install."
    [ -f "${SMOS_INSTALL_ROOT}/onboarding/app.py" ] || fail "Missing onboarding app after install."
    [ -f "${SMOS_INSTALL_ROOT}/onboarding/profile.py" ] || fail "Missing profile module after install."
    [ -f "${SMOS_INSTALL_ROOT}/assistant/interceptor.py" ] || fail "Missing interceptor after install."
    [ -x "${SMOS_BIN_DIR}/simplemode-onboarding" ] || fail "Onboarding launcher is not executable."
    [ -x "${SMOS_BIN_DIR}/simplemode-wizard" ] || fail "Wizard launcher is not executable."
    [ -x "${SMOS_BIN_DIR}/simplemode-assistant" ] || fail "Assistant launcher is not executable."
    [ -x "${SMOS_BIN_DIR}/simplemode-mcp" ] || fail "MCP launcher is not executable."
    [ -f "${SMOS_INSTALL_ROOT}/tools/dictation.py" ] || fail "Missing dictation support after install."
    [ -x "${SMOS_BIN_DIR}/simplemode-dictation" ] || fail "Dictation launcher is not executable."
    "${SMOS_BIN_DIR}/simplemode-dictation" --help >/dev/null \
        || fail "Dictation launcher smoke check failed."
    [ -x "${SMOS_BIN_DIR}/simplemode-ocr" ] || fail "OCR launcher is not executable."
    [ -x "${SMOS_BIN_DIR}/ocr" ] || fail "Global OCR command is not executable."
    [ -x "${SMOS_BIN_DIR}/aie" ] || fail "AI assistant launcher is not executable."
    [ -x "${SMOS_BIN_DIR}/simplemode-center" ] || fail "SimpleMode hub launcher is not executable."
    [ -x "${SMOS_BIN_DIR}/simplemode" ] || fail "SimpleMode launcher is not executable."
    [ -x "${LINUTIL_TARGET}" ] || fail "Linutil is not executable."
    PYTHONPATH="${SMOS_INSTALL_ROOT}" "${SMOS_INSTALL_ROOT}/venv/bin/python" \
        -c 'import onboarding.profile, onboarding.software, onboarding.desktop, onboarding.hub' \
        || fail "SimpleMode Python package import failed."
    grep -Fqs "SimpleMode OS command interceptor" "${HOME}/.bashrc" \
        || fail "Command interceptor not configured in .bashrc."
    ui_step "Install smoke checks passed"
}

finalize_installation() {
    if [ -n "${BACKUP_DIR}" ]; then
        rm -rf "${BACKUP_DIR}"
        BACKUP_DIR=""
    fi
    INSTALL_SWAPPED=false
    INSTALL_FINALIZED=true
    success "SimpleMode OS installed successfully."
}

profile_is_valid() {
    PYTHONPATH="${SMOS_INSTALL_ROOT}" "${SMOS_INSTALL_ROOT}/venv/bin/python" \
        -m onboarding.profile --valid >/dev/null 2>&1
}

graphical_session_usable() {
    [ -n "${DISPLAY:-}" ] || [ -n "${WAYLAND_DISPLAY:-}" ]
    [ -x "${SMOS_BIN_DIR}/simplemode-onboarding" ]
}

offer_onboarding() {
    if [ "${SMOS_INTERACTIVE}" = never ]; then
        info "Onboarding skipped (SMOS_INTERACTIVE=never)."
        return 0
    fi
    if profile_is_valid; then
        success "Existing SimpleMode profile detected; onboarding skipped."
        return 0
    fi
    if [ "${SMOS_UI_ENABLED}" != true ]; then
        info "Onboarding skipped because no interactive terminal is available."
        return 0
    fi

    tty_printf "\nLaunch SimpleMode onboarding now? [Y/n] "
    answer=""
    if ! tty_read answer; then
        ui_warn "Onboarding skipped; run simplemode-onboarding later."
        return 0
    fi
    case "${answer}" in
        n|N|no|NO|No)
            ui_info "Onboarding declined. Run simplemode-onboarding later."
            return 0
            ;;
        ""|y|Y|yes|YES|Yes) ;;
        *)
            ui_warn "Unrecognized response; onboarding skipped."
            return 0
            ;;
    esac

    if graphical_session_usable; then
        ui_info "Launching graphical onboarding..."
        if "${SMOS_BIN_DIR}/simplemode-onboarding" </dev/tty >/dev/tty 2>&1 && profile_is_valid; then
            success "Graphical onboarding completed."
            return 0
        fi
        ui_warn "Graphical onboarding was unavailable or incomplete."
    fi

    if terminal_available; then
        ui_info "Launching terminal onboarding fallback..."
        if graphical_session_usable; then
            if "${SMOS_BIN_DIR}/simplemode-wizard" </dev/tty >/dev/tty 2>&1 && profile_is_valid; then
                success "Terminal onboarding completed."
                return 0
            fi
        elif "${SMOS_BIN_DIR}/simplemode-wizard" --skip-desktop </dev/tty >/dev/tty 2>&1 && profile_is_valid; then
            success "Terminal onboarding completed without desktop changes."
            return 0
        fi
    fi
    ui_warn "Onboarding was not completed. Run simplemode-onboarding or simplemode-wizard later."
    return 0
}

configure_interactive_mode
preflight_environment
show_preflight
if ! confirm_install; then
    exit 130
fi

install_system_packages
create_transaction_state
download_source
extract_and_validate_source
prepare_python_environment
backup_user_state
install_linutil
swap_installation
generate_launchers
configure_interceptor
install_desktop_entry
ensure_path
run_smoke_checks
finalize_installation
offer_onboarding

printf "%b\n" "${YELLOW}Launch commands:${RC}"
printf "  %s\n" "${SMOS_BIN_DIR}/simplemode-onboarding"
printf "  %s\n" "${SMOS_BIN_DIR}/simplemode-wizard"
printf "  simplemode"
printf "%b\n" "${YELLOW}Pinned install: curl -fsSL https://raw.githubusercontent.com/jeevan72/smos/main/install.sh | SMOS_REF=<git-commit> SMOS_SHA256=<sha256> sh${RC}"
