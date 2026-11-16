#!/bin/bash
#======================================================
# SimpleMode OS — Full Setup Script
# Clone from GitHub, run this, and you're ready.
# Tested on: Ubuntu 24.04+ / Ubuntu 26.04 / Debian 12+
#
# Usage:
#   git clone https://github.com/jeevan72/smos.git
#   cd smos
#   chmod +x setup.sh
#   ./setup.sh
#======================================================

set -e

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
CYAN='\033[0;36m'
YELLOW='\033[1;33m'
BOLD='\033[1m'
NC='\033[0m'

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"

print_banner() {
    echo ""
    echo -e "${CYAN}╔══════════════════════════════════════════════════════╗${NC}"
    echo -e "${CYAN}║${NC}  ${BOLD}SiMod · SimpleMode OS — Setup & Installer${NC}         ${CYAN}║${NC}"
    echo -e "${CYAN}║${NC}     Adaptive Linux for Everyone                     ${CYAN}║${NC}"
    echo -e "${CYAN}╚══════════════════════════════════════════════════════╝${NC}"
    echo ""
}

print_step() { echo -e "  ${GREEN}[✓]${NC} $1"; }
print_info() { echo -e "  ${YELLOW}[i]${NC} $1"; }
print_err()  { echo -e "  ${RED}[✗]${NC} $1"; }

#------------------------------------------------------
# Pre-checks
#------------------------------------------------------
print_banner

if ! command -v apt &> /dev/null; then
    print_err "This script requires a Debian/Ubuntu-based system."
    exit 1
fi

OS_NAME=$(lsb_release -ds 2>/dev/null || grep PRETTY_NAME /etc/os-release | cut -d= -f2 | tr -d '"')
print_info "OS: ${OS_NAME}"
print_info "Project: ${PROJECT_DIR}"
echo ""

#------------------------------------------------------
# Step 1: System packages
#------------------------------------------------------
echo -e "${BOLD}━━━ Step 1/4: System Dependencies ━━━${NC}"

echo "Updating package list..."
sudo apt update || { print_err "apt update failed."; exit 1; }

echo "Installing required packages..."
# policykit-1 was renamed to polkitd in Ubuntu 26.04+
POLKIT_PKG="policykit-1"
if ! apt-cache show policykit-1 >/dev/null 2>&1; then
    POLKIT_PKG="polkitd"
fi
sudo apt install -y \
    python3 \
    python3-pip \
    python3-venv \
    python3-gi \
    gir1.2-gtk-4.0 \
    "$POLKIT_PKG" \
    git \
    curl \
    wget \
    whiptail \
    dialog \
    figlet \
    flatpak \
    gnome-software \
    gnome-software-plugin-snap \
    gnome-software-plugin-flatpak \
    snapd \
    toilet \
    tesseract-ocr \
    tesseract-ocr-eng || print_err "Failed to install some packages"

if command -v flatpak >/dev/null 2>&1; then
    flatpak remote-add --if-not-exists --user flathub \
        https://dl.flathub.org/repo/flathub.flatpakrepo \
        || print_info "Flathub could not be configured; add it later from Software settings"
fi

print_step "System packages installed"

#------------------------------------------------------
# Step 2: Python environment
#------------------------------------------------------
echo ""
echo -e "${BOLD}━━━ Step 2/4: Python Environment ━━━${NC}"

if [ ! -d "${PROJECT_DIR}/venv" ]; then
    python3 -m venv --system-site-packages "${PROJECT_DIR}/venv"
    print_step "Virtual environment created"
else
    python3 -m venv --system-site-packages "${PROJECT_DIR}/venv"
    print_info "Virtual environment refreshed with system GTK bindings"
fi

source "${PROJECT_DIR}/venv/bin/activate"

pip install --upgrade pip -q 2>/dev/null

pip install -q -r "${PROJECT_DIR}/requirements.txt"
if [ "${SMOS_INSTALL_HYBRID:-0}" = "1" ]; then
    pip install -q -r "${PROJECT_DIR}/requirements-hybrid.txt"
fi

if [ "${SMOS_BUILD_RAG_NATIVE:-0}" = "1" ]; then
    python "${PROJECT_DIR}/tools/build_rag_native.py" || {
        print_info "Native index build failed; using the Python indexer."
    }
fi

print_step "Python packages installed (rapidfuzz, rich, markdown, pytesseract)"

#------------------------------------------------------
# Step 3: Make scripts executable
#------------------------------------------------------
echo ""
echo -e "${BOLD}━━━ Step 3/4: Setting Permissions ━━━${NC}"

chmod +x "${PROJECT_DIR}/setup.sh" 2>/dev/null || true
chmod +x "${PROJECT_DIR}/simplemode-wizard.sh" 2>/dev/null || true
chmod +x "${PROJECT_DIR}/simplemode-assistant.sh" 2>/dev/null || true
chmod +x "${PROJECT_DIR}/aie" 2>/dev/null || true
chmod +x "${PROJECT_DIR}/debian/welcome/welcome.sh" 2>/dev/null || true
chmod +x "${PROJECT_DIR}/chroot-setup.sh" 2>/dev/null || true
chmod +x "${PROJECT_DIR}/run.sh" 2>/dev/null || true
chmod +x "${PROJECT_DIR}/assistant/interceptor.py" 2>/dev/null || true
chmod +x "${PROJECT_DIR}/simplemode-onboarding" 2>/dev/null || true
chmod +x "${PROJECT_DIR}/simplemode-agents" 2>/dev/null || true

# Add interceptor to ~/.bashrc if not already present
BASHRC_FILE="${HOME}/.bashrc"
INTERCEPTOR_MARKER="SimpleMode OS command interceptor"
INTERCEPTOR_PATH="${PROJECT_DIR}/assistant/interceptor.py"
if ! grep -Fq "${INTERCEPTOR_MARKER}" "${BASHRC_FILE}" 2>/dev/null; then
    print_info "Configuring command interceptor in ${BASHRC_FILE}..."
    cat >> "${BASHRC_FILE}" <<BASHRC_EOF

# --- ${INTERCEPTOR_MARKER} ---
if [ -f "${INTERCEPTOR_PATH}" ]; then
    if declare -f command_not_found_handle >/dev/null 2>&1 && ! declare -f original_command_not_found_handle >/dev/null 2>&1; then
        eval "original_\$(declare -f command_not_found_handle)"
    fi

    command_not_found_handle() {
        python3 "${INTERCEPTOR_PATH}" "\$@"
        local status=\$?
        if [ \$status -eq 127 ]; then
            if declare -f original_command_not_found_handle >/dev/null 2>&1; then
                original_command_not_found_handle "\$@"
            else
                printf 'bash: %s: command not found\\n' "\$1" >&2
            fi
        fi
        return \$status
    }
fi
BASHRC_EOF
    print_step "Command interceptor configured in ${BASHRC_FILE}"
else
    print_info "Command interceptor already configured in ${BASHRC_FILE}"
fi

print_step "Scripts made executable"

#------------------------------------------------------
# Step 3.5: Linutil System Toolbox (dev machine)
#------------------------------------------------------
echo ""
echo -e "${BOLD}━━━ Step 3.5: Linutil Toolbox ━━━${NC}"

# Linutil is Chris Titus Tech's terminal toolbox (distro-agnostic task catalog).
# Pinned release: https://github.com/ChrisTitusTech/linutil/releases
LINUTIL_VERSION="2026.07.17"
LINUTIL_RELEASE_BASE="https://github.com/ChrisTitusTech/linutil/releases/download/${LINUTIL_VERSION}"

install_linutil() {
    local bin_dir="${HOME}/.local/bin"
    local target="${bin_dir}/linutil"
    local asset
    local sha256
    case "$(uname -m)" in
        x86_64|amd64)
            asset="linutil"
            sha256="3e7dd8da45b644e7af3ff29bfba391ebd13772865eeefb55ea88a48c74f7d1ff"
            ;;
        aarch64|arm64)
            asset="linutil-aarch64"
            sha256="0504580240adc8977c831d18030469dd3c3848ce8fed3b310d94374899a8b708"
            ;;
        *)
            print_err "Unsupported architecture: $(uname -m)."
            return 1
            ;;
    esac

    if [ -f "${target}" ] && printf '%s  %s\n' "${sha256}" "${target}" | sha256sum -c - >/dev/null 2>&1; then
        print_info "linutil ${LINUTIL_VERSION} is already installed"
        return 0
    fi

    if ! command -v curl &> /dev/null; then
        print_err "curl not available — skipping Linutil install."
        return 1
    fi

    mkdir -p "${bin_dir}"
    local tmp
    tmp="$(mktemp)"
    trap 'rm -f "${tmp}"' EXIT
    echo "  Downloading Linutil ${LINUTIL_VERSION}..."
    if ! curl -fsSL -o "${tmp}" "${LINUTIL_RELEASE_BASE}/${asset}"; then
        print_err "Failed to download Linutil — skipping."
        return 1
    fi

    if ! printf '%s  %s\n' "${sha256}" "${tmp}" | sha256sum -c - >/dev/null 2>&1; then
        print_err "Linutil checksum mismatch — skipping install."
        return 1
    fi

    install -m 0755 "${tmp}" "${target}"
    trap - EXIT
    rm -f "${tmp}"
    print_step "Linutil installed: $(${target} --version 2>/dev/null | head -n1)"

    mkdir -p "${HOME}/.local/share/applications"
    cat > "${HOME}/.local/share/applications/linutil.desktop" <<LINUTILDESKTOP
[Desktop Entry]
Type=Application
Name=System Toolbox
GenericName=Linux Utility Toolbox
Comment=Chris Titus Tech's Linutil — setup, optimize, and maintain your system
Exec=${target}
Icon=utilities-terminal
Terminal=true
Categories=System;Utility;
Keywords=linutil;toolbox;titus;maintenance;
LINUTILDESKTOP
    print_step "Linutil desktop launcher created"
}

install_linutil || print_err "Linutil was not installed; continuing setup."

# Make sure ~/.local/bin is on PATH
if ! grep -Fq "SimpleMode OS user commands" "${BASHRC_FILE}" 2>/dev/null; then
    print_info "Adding ~/.local/bin to PATH in ${BASHRC_FILE}..."
    cat >> "${BASHRC_FILE}" <<'PATH_EOF'

# --- SimpleMode OS user commands ---
export PATH="$HOME/.local/bin:$PATH"
PATH_EOF
fi
case ":${PATH}:" in
    *":${HOME}/.local/bin:"*) ;;
    *) export PATH="${HOME}/.local/bin:${PATH}" ;;
esac

#------------------------------------------------------
# Step 4: Verify project
#------------------------------------------------------
echo ""
echo -e "${BOLD}━━━ Step 4/4: Project Verification ━━━${NC}"

REQUIRED_FILES=(
    "simplemode-wizard.sh"
    "simplemode-assistant.sh"
    "simplemode-onboarding"
    "onboarding/app.py"
    "onboarding/catalog.toml"
    "chroot-setup.sh"
    "knowledge/index.json"
    "debian/packages.list"
    "debian/branding/os-release"
    "debian/branding/icons/simplemode.svg"
    "debian/branding/icons/simplemode.png"
    "requirements.txt"
)

ALL_OK=true
for f in "${REQUIRED_FILES[@]}"; do
    if [ -f "${PROJECT_DIR}/${f}" ]; then
        print_step "${f}"
    else
        print_err "${f} — MISSING"
        ALL_OK=false
    fi
done
if [ "${ALL_OK}" != true ]; then
    print_err "Project verification failed. Setup is incomplete."
    exit 1
fi

#------------------------------------------------------
# Done
#------------------------------------------------------
echo ""
echo -e "${CYAN}╔══════════════════════════════════════════════════════╗${NC}"
echo -e "${CYAN}║${NC}  ${GREEN}✓ Setup Complete!${NC}                                   ${CYAN}║${NC}"
echo -e "${CYAN}╠══════════════════════════════════════════════════════╣${NC}"
echo -e "${CYAN}║${NC}                                                      ${CYAN}║${NC}"
echo -e "${CYAN}║${NC}  ${BOLD}Available Commands:${NC}                                  ${CYAN}║${NC}"
echo -e "${CYAN}║${NC}                                                      ${CYAN}║${NC}"
echo -e "${CYAN}║${NC}  ${YELLOW}1. Run Onboarding Wizard (TUI):${NC}                     ${CYAN}║${NC}"
echo -e "${CYAN}║${NC}     ./simplemode-wizard.sh                            ${CYAN}║${NC}"
echo -e "${CYAN}║${NC}                                                      ${CYAN}║${NC}"
echo -e "${CYAN}║${NC}  ${YELLOW}2. Run Terminal Assistant:${NC}                           ${CYAN}║${NC}"
echo -e "${CYAN}║${NC}     ./simplemode-assistant.sh                         ${CYAN}║${NC}"
echo -e "${CYAN}║${NC}                                                      ${CYAN}║${NC}"
echo -e "${CYAN}║${NC}  ${YELLOW}3. Open System Toolbox (Linutil):${NC}                     ${CYAN}║${NC}"
echo -e "${CYAN}║${NC}     linutil                                          ${CYAN}║${NC}"
echo -e "${CYAN}║${NC}                                                      ${CYAN}║${NC}"
echo -e "${CYAN}╚══════════════════════════════════════════════════════╝${NC}"
echo ""
