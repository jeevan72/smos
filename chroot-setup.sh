#!/bin/bash
#======================================================
# SimpleMode OS — Chroot Setup Script
# Run this INSIDE the Cubic chroot terminal.
#
# This script customizes the base Linux filesystem:
#   - Applies branding (os-release, hostname)
#   - Installs packages
#   - Sets wallpaper
#   - Installs SimpleMode tools (wizard, assistant)
#   - Sets up first-boot welcome screen
#======================================================

set -e

echo ""
echo "╔══════════════════════════════════════════════╗"
echo "║  SiMod · SimpleMode OS — Chroot Customization ║"
echo "╚══════════════════════════════════════════════╝"
echo ""

# The directory where the script is located (the git clone directory)
PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
SIMPLEMODE_DIR="/opt/simplemode"

#------------------------------------------------------
# 1. Apply Branding
#------------------------------------------------------
echo "━━━ Step 1/7: Applying Branding ━━━"

# Custom os-release
if [ -f "${PROJECT_DIR}/debian/branding/os-release" ]; then
    cp "${PROJECT_DIR}/debian/branding/os-release" /etc/os-release
    echo "[✓] os-release updated"
else
    # Write it inline
    cat > /etc/os-release <<'OSEOF'
PRETTY_NAME="SimpleMode OS 1.0"
NAME="SimpleMode OS"
VERSION_ID="1.0"
VERSION="1.0 (Adaptive)"
VERSION_CODENAME=adaptive
ID=simplemode
ID_LIKE=debian
VARIANT="SimpleMode OS"
VARIANT_ID=simplemode
LOGO=simplemode
HOME_URL="https://github.com/jeevan72/smos"
SUPPORT_URL="https://github.com/jeevan72/smos/issues"
BUG_REPORT_URL="https://github.com/jeevan72/smos/issues"
OSEOF
    echo "[✓] os-release created"
fi

# Hostname
echo "simplemode" > /etc/hostname
echo "[✓] Hostname set to: simplemode"

# Install the SiMod application icon for desktop launchers and system menus across all standard sizes.
if [ -d "${PROJECT_DIR}/debian/branding/icons/hicolor" ]; then
    cp -r "${PROJECT_DIR}/debian/branding/icons/hicolor"/* /usr/share/icons/hicolor/
    if [ -d "${PROJECT_DIR}/debian/branding/icons/simod" ]; then
        mkdir -p /usr/share/icons/simod
        cp -r "${PROJECT_DIR}/debian/branding/icons/simod"/* /usr/share/icons/simod/
        gtk-update-icon-cache -f -t /usr/share/icons/simod >/dev/null 2>&1 || true
    fi
    install -Dm644 "${PROJECT_DIR}/debian/branding/icons/simplemode.png" /usr/share/pixmaps/simplemode.png
    gtk-update-icon-cache -f -t /usr/share/icons/hicolor >/dev/null 2>&1 || true
    echo "[✓] SiMod icon suite (16x16 to 512x512, scalable, symbolic) installed"
elif [ -f "${PROJECT_DIR}/debian/branding/icons/simplemode.svg" ]; then
    install -Dm644 "${PROJECT_DIR}/debian/branding/icons/simplemode.svg" \
        /usr/share/icons/hicolor/scalable/apps/simplemode.svg
    install -Dm644 "${PROJECT_DIR}/debian/branding/icons/simplemode-white.svg" \
        /usr/share/icons/hicolor/scalable/apps/simplemode-white.svg
    install -Dm644 "${PROJECT_DIR}/debian/branding/icons/simplemode.png" \
        /usr/share/pixmaps/simplemode.png
    gtk-update-icon-cache -f -t /usr/share/icons/hicolor >/dev/null 2>&1 || true
    echo "[✓] SiMod logo installed"
fi

# GDM greeter / login screen watermark branding
if [ -f "${PROJECT_DIR}/debian/branding/icons/simplemode-login-white.svg" ]; then
    install -Dm644 "${PROJECT_DIR}/debian/branding/icons/simplemode-login-white.svg" \
        /usr/share/pixmaps/ubuntu-logo-text-dark.svg
    install -Dm644 "${PROJECT_DIR}/debian/branding/icons/simplemode-login.svg" \
        /usr/share/pixmaps/ubuntu-logo-text.svg
    if [ -f "${PROJECT_DIR}/debian/branding/icons/simplemode-login-white.png" ]; then
        install -Dm644 "${PROJECT_DIR}/debian/branding/icons/simplemode-login-white.png" \
            /usr/share/pixmaps/ubuntu-logo-text-dark.png
        install -Dm644 "${PROJECT_DIR}/debian/branding/icons/simplemode-login.png" \
            /usr/share/pixmaps/ubuntu-logo-text.png
    fi
    install -Dm644 "${PROJECT_DIR}/debian/branding/icons/simplemode-white.svg" \
        /usr/share/pixmaps/ubuntu-logo.svg
    echo "[✓] SiMod GDM login screen branding installed"
fi

# Replace the Ubuntu spinner with the SiMod Plymouth theme during startup.
if [ -f "${PROJECT_DIR}/debian/branding/plymouth/simplemode/simplemode.plymouth" ]; then
    install -d /usr/share/plymouth/themes/simplemode
    install -m 0644 "${PROJECT_DIR}/debian/branding/plymouth/simplemode/simplemode.plymouth" \
        /usr/share/plymouth/themes/simplemode/simplemode.plymouth
    install -m 0644 "${PROJECT_DIR}/debian/branding/plymouth/simplemode/simplemode.script" \
        /usr/share/plymouth/themes/simplemode/simplemode.script
    install -m 0644 "${PROJECT_DIR}/debian/branding/plymouth/simplemode/simplemode.png" \
        /usr/share/plymouth/themes/simplemode/simplemode.png
    install -m 0644 "${PROJECT_DIR}/debian/branding/plymouth/simplemode/simplemode-white.png" \
        /usr/share/plymouth/themes/simplemode/simplemode-white.png
    update-alternatives --install /usr/share/plymouth/themes/default.plymouth default.plymouth \
        /usr/share/plymouth/themes/simplemode/simplemode.plymouth 200
    update-alternatives --set default.plymouth /usr/share/plymouth/themes/simplemode/simplemode.plymouth
    update-initramfs -u
    echo "[✓] SiMod boot splash installed"
fi

# Replace the base image's terminal identity with SimpleMode OS branding.
printf 'SimpleMode OS 1.0 \n \l\n' > /etc/issue
printf 'SimpleMode OS 1.0\n' > /etc/issue.net
printf 'Welcome to SimpleMode OS 1.0\n' > /etc/motd
echo "[✓] Login banners branded as SimpleMode OS"

# LSB release
if [ -f /etc/lsb-release ]; then
    cat > /etc/lsb-release <<'LSBEOF'
DISTRIB_ID=SimpleMode
DISTRIB_RELEASE=1.0
DISTRIB_CODENAME=adaptive
DISTRIB_DESCRIPTION="SimpleMode OS 1.0"
LSBEOF
    echo "[✓] lsb-release updated"
fi

# GRUB Branding
if [ -f /etc/default/grub ]; then
    sed -i 's/GRUB_DISTRIBUTOR=.*/GRUB_DISTRIBUTOR="SMOS"/g' /etc/default/grub
    update-grub 2>/dev/null || true
    echo "[✓] GRUB bootloader branded as SMOS"
fi

#------------------------------------------------------
# 2. Update & Install Packages
#------------------------------------------------------
echo ""
echo "━━━ Step 2/7: Installing Packages ━━━"

# Remove the cdrom repository which causes apt update to fail inside the Cubic chroot
sed -i '/cdrom/d' /etc/apt/sources.list 2>/dev/null || true
if [ -f /etc/apt/sources.list.d/ubuntu.sources ]; then
    sed -i 's/.*cdrom.*//g' /etc/apt/sources.list.d/ubuntu.sources 2>/dev/null || true
fi

apt update || echo "[!] apt update had some errors, continuing anyway..."

# policykit-1 was renamed to polkitd in Ubuntu 26.04+
POLKIT_PKG="policykit-1"
if ! apt-cache show policykit-1 >/dev/null 2>&1; then
    POLKIT_PKG="polkitd"
fi

# Core packages
apt install -y \
    python3 python3-pip python3-venv python3-gi gir1.2-gtk-4.0 "$POLKIT_PKG" \
    whiptail dialog figlet \
    firefox vlc gimp libreoffice \
    gnome-tweaks gnome-shell-extensions gnome-shell-extension-dash-to-panel gnome-shell-extension-ubuntu-dock \
    synaptic gdebi gnome-software gnome-software-plugin-snap gnome-software-plugin-flatpak snapd timeshift \
    htop neofetch curl wget git nano \
    network-manager network-manager-gnome \
    gnome-accessibility-themes orca onboard \
    fonts-noto fonts-liberation \
    cups system-config-printer hplip printer-driver-all \
    tesseract-ocr tesseract-ocr-eng \
    flatpak \
    2>/dev/null || echo "[!] Some packages may not be available"

echo "[✓] Packages installed"

# Wine is optional because availability varies between Debian and Ubuntu releases.
if apt install -y wine; then
    install -d /usr/share/applications
    cat > /usr/share/applications/simplemode-wine.desktop <<'EOF'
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
    command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database /usr/share/applications || true
else
    echo "[!] Wine unavailable; Windows executable support must be installed later"
fi

# Make locally downloaded Debian packages open in GNOME Software for every user.
# Keep unrelated MIME defaults already configured in the image.
python3 - <<'PY'
from pathlib import Path

path = Path("/etc/xdg/mimeapps.list")
section = "[Default Applications]"
defaults = {
    "application/vnd.debian.binary-package": "gnome-software-local-file-packagekit.desktop",
    "application/x-deb": "gnome-software-local-file-packagekit.desktop",
    "application/x-ms-dos-executable": "simplemode-wine.desktop",
    "application/x-msdownload": "simplemode-wine.desktop",
    "application/x-msdos-program": "simplemode-wine.desktop",
    "application/vnd.microsoft.portable-executable": "simplemode-wine.desktop",
    "application/vnd.snap": "gnome-software-local-file-snap.desktop",
    "application/vnd.flatpak": "gnome-software-local-file-flatpak.desktop",
    "application/vnd.flatpak.ref": "gnome-software-local-file-flatpak.desktop",
    "application/vnd.flatpak.repo": "gnome-software-local-file-flatpak.desktop",
}
if not Path("/usr/share/applications/simplemode-wine.desktop").exists():
    defaults = {key: value for key, value in defaults.items() if value != "simplemode-wine.desktop"}
lines = path.read_text().splitlines() if path.exists() else []
if section not in lines:
    if lines and lines[-1] != "":
        lines.append("")
    lines.append(section)
start = lines.index(section) + 1
end = next((i for i in range(start, len(lines)) if lines[i].startswith("[")), len(lines))
for mime_type, desktop_id in defaults.items():
    key = f"{mime_type}="
    matching = [i for i in range(start, end) if lines[i].startswith(key)]
    if matching:
        lines[matching[0]] = f"{key}{desktop_id};"
        for i in reversed(matching[1:]):
            del lines[i]
            end -= 1
    else:
        lines.insert(end, f"{key}{desktop_id};")
        end += 1
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text("\n".join(lines) + "\n")
PY
echo "[✓] .deb files open with GNOME Software"

# Provide a Flatpak catalogue to GNOME Software when the build has network access.
if command -v flatpak >/dev/null 2>&1; then
    flatpak remote-add --if-not-exists --system flathub \
        https://dl.flathub.org/repo/flathub.flatpakrepo >/dev/null 2>&1 \
        || echo "[!] Flathub could not be configured; add it later from Software settings"
fi

#------------------------------------------------------
# 3. Remove Unwanted Packages
#------------------------------------------------------
echo ""
echo "━━━ Step 3/7: Removing Bloat ━━━"

apt remove -y \
    gnome-games aisleriot gnome-mines gnome-sudoku \
    gnome-mahjongg 2>/dev/null || true

apt autoremove -y 2>/dev/null || true
echo "[✓] Bloat removed"

#------------------------------------------------------
# 4. Install SimpleMode Tools
#------------------------------------------------------
echo ""
echo "━━━ Step 4/7: Installing SimpleMode Tools ━━━"

mkdir -p "${SIMPLEMODE_DIR}"

# Copy simplemode tools from the repository
cp -r "${PROJECT_DIR}/assistant" "${SIMPLEMODE_DIR}/"
cp -r "${PROJECT_DIR}/knowledge" "${SIMPLEMODE_DIR}/"
cp -r "${PROJECT_DIR}/onboarding" "${SIMPLEMODE_DIR}/"
install -Dm644 "${PROJECT_DIR}/tools/agent_ready.py" "${SIMPLEMODE_DIR}/tools/agent_ready.py"
cat > /usr/local/bin/simplemode-agents <<'AGENTEOF'
#!/bin/sh
set -eu
exec python3 /opt/simplemode/tools/agent_ready.py "$@"
AGENTEOF
chmod +x /usr/local/bin/simplemode-agents
# Dictation is standard-library only; copy the adapter without installing backends/models.
install -Dm644 "${PROJECT_DIR}/tools/dictation.py" "${SIMPLEMODE_DIR}/tools/dictation.py"
install -Dm755 "${PROJECT_DIR}/tools/simplemode_voice.py" "${SIMPLEMODE_DIR}/tools/simplemode_voice.py"
install -Dm755 "${PROJECT_DIR}/tools/setup_simplemode_voice.sh" "${SIMPLEMODE_DIR}/tools/setup_simplemode_voice.sh"
cp "${PROJECT_DIR}/requirements.txt" "${SIMPLEMODE_DIR}/"
cp "${PROJECT_DIR}/requirements-hybrid.txt" "${SIMPLEMODE_DIR}/"
cp "${PROJECT_DIR}/simplemode-assistant.sh" "${SIMPLEMODE_DIR}/"
cp "${PROJECT_DIR}/simplemode-wizard.sh" "${SIMPLEMODE_DIR}/"
cp "${PROJECT_DIR}/simplemode-onboarding" "${SIMPLEMODE_DIR}/"
echo "[✓] SimpleMode files copied to ${SIMPLEMODE_DIR}"

# Set up Python venv for the assistant
python3 -m venv --system-site-packages "${SIMPLEMODE_DIR}/venv"
${SIMPLEMODE_DIR}/venv/bin/pip install -q -r "${SIMPLEMODE_DIR}/requirements.txt" 2>/dev/null || true
if [ "${SMOS_INSTALL_HYBRID:-0}" = "1" ]; then
    "${SIMPLEMODE_DIR}/venv/bin/pip" install -q -r "${SIMPLEMODE_DIR}/requirements-hybrid.txt"
fi
if [ "${SMOS_BUILD_RAG_NATIVE:-0}" = "1" ]; then
    "${SIMPLEMODE_DIR}/venv/bin/python" "${PROJECT_DIR}/tools/build_rag_native.py" \
        --destination "${SIMPLEMODE_DIR}/assistant" || {
        echo "[!] Native index build failed; using the Python indexer."
    }
fi
echo "[✓] Python environment set up"

# Create launcher script in /usr/local/bin
cat > /usr/local/bin/simplemode-assistant <<'LAUNCHEOF'
#!/bin/sh
set -e
MODE=$(PYTHONPATH="/opt/simplemode${PYTHONPATH:+:$PYTHONPATH}" /opt/simplemode/venv/bin/python \
    -m onboarding.profile --user-type)
exec /opt/simplemode/venv/bin/python /opt/simplemode/assistant/assistant.py \
    --knowledge /opt/simplemode/knowledge \
    --mode "$MODE" "$@"
LAUNCHEOF
chmod +x /usr/local/bin/simplemode-assistant

cat > /usr/local/bin/simplemode-mcp <<'MCPEOF'
#!/bin/sh
set -e
export SIMPLEMODE_INSTALL_ROOT="/opt/simplemode"
export SIMPLEMODE_KNOWLEDGE_DIR="${SIMPLEMODE_KNOWLEDGE_DIR:-/opt/simplemode/knowledge}"
exec "${SIMPLEMODE_MCP_PYTHON:-/opt/simplemode/venv/bin/python}" /opt/simplemode/assistant/mcp_server.py
MCPEOF
chmod +x /usr/local/bin/simplemode-mcp

cat > /usr/local/bin/simplemode-dictation <<'DICTEOF'
#!/bin/sh
set -e
if [ "$#" -eq 0 ]; then
    set -- launch
fi
exec /opt/simplemode/venv/bin/python /opt/simplemode/tools/dictation.py "$@"
DICTEOF
chmod +x /usr/local/bin/simplemode-dictation
/usr/local/bin/simplemode-dictation --help >/dev/null

cat > /usr/local/bin/simplemode-ocr <<'OCREOF'
#!/bin/sh
set -e
if [ "$#" -lt 1 ]; then
    printf '%s\n' 'Usage: simplemode-ocr IMAGE [--ocr-lang LANG] [--ocr-psm MODE]' >&2
    exit 2
fi
exec /opt/simplemode/venv/bin/python /opt/simplemode/assistant/assistant.py ocr "$@"
OCREOF
chmod +x /usr/local/bin/simplemode-ocr

cat > /usr/local/bin/ocr <<'OCREOF'
#!/bin/sh
set -e
exec /usr/local/bin/simplemode-ocr "$@"
OCREOF
chmod +x /usr/local/bin/ocr

cat > /usr/local/bin/aie <<'AIEEOF'
#!/bin/sh
set -e
MODE=$(PYTHONPATH="/opt/simplemode${PYTHONPATH:+:$PYTHONPATH}" /opt/simplemode/venv/bin/python \
    -m onboarding.profile --user-type)
PROVIDER="${AIE_PROVIDER:-ollama}"
if [ "$#" -gt 0 ]; then
    if [ "$1" = "ocr" ]; then
        shift
        if [ "$#" -lt 1 ]; then
            printf '%s\n' 'Usage: aie ocr <image> [--ocr-lang LANG] [--ocr-psm MODE]' >&2
            exit 2
        fi
        exec /opt/simplemode/venv/bin/python /opt/simplemode/assistant/assistant.py \
            --knowledge /opt/simplemode/knowledge --mode "$MODE" --provider "$PROVIDER" ocr "$@"
    fi
    exec /opt/simplemode/venv/bin/python /opt/simplemode/assistant/assistant.py \
        --knowledge /opt/simplemode/knowledge --mode "$MODE" --provider "$PROVIDER" --ask "$*"
fi
exec /opt/simplemode/venv/bin/python /opt/simplemode/assistant/assistant.py \
    --knowledge /opt/simplemode/knowledge --mode "$MODE" --provider "$PROVIDER"
AIEEOF
chmod +x /usr/local/bin/aie

cat > /usr/local/bin/simplemode-wizard <<'WIZEOF'
#!/bin/bash
bash /opt/simplemode/simplemode-wizard.sh
WIZEOF
chmod +x /usr/local/bin/simplemode-wizard

cat > /usr/local/bin/simplemode-onboarding <<'GUIEOF'
#!/bin/sh
set -e
export PYTHONPATH="/opt/simplemode:${PYTHONPATH:-}"
exec /opt/simplemode/venv/bin/python -m onboarding.app "$@"
GUIEOF
chmod +x /usr/local/bin/simplemode-onboarding

cat > /usr/local/bin/simplemode-center <<'HUBEOF'
#!/bin/sh
set -e
if [ "$#" -eq 1 ]; then
    case "$1" in
        --toggle|--shortcuts)
            if gapplication action org.simplemode.Hub "${1#--}" 2>/dev/null; then
                exit 0
            fi
            ;;
    esac
fi
export PYTHONPATH="/opt/simplemode:${PYTHONPATH:-}"
exec /opt/simplemode/venv/bin/python -m onboarding.hub "$@"
HUBEOF
chmod +x /usr/local/bin/simplemode-center

echo "[✓] Commands installed: simplemode-dictation, aie, ocr, simplemode-ocr, simplemode-assistant, simplemode-mcp, simplemode-wizard, simplemode-onboarding, simplemode-center"

# Put the SiMod hub and setup app in the desktop application menu/dock.
mkdir -p /usr/share/applications
cat > /usr/share/applications/simplemode-center.desktop <<'DESKTOPEOF'
[Desktop Entry]
Type=Application
Name=SimpleMode
Comment=Applications, settings, and SimpleMode help
Exec=/usr/local/bin/simplemode-center
Icon=simplemode
Terminal=false
StartupNotify=true
Categories=System;Settings;
DESKTOPEOF
cat > /usr/share/applications/simplemode-onboarding.desktop <<'DESKTOPEOF'
[Desktop Entry]
Type=Application
Name=SimpleMode setup
Comment=Choose your desktop style, accessibility mode, and software
Exec=/usr/local/bin/simplemode-onboarding
Icon=simplemode
Terminal=false
StartupNotify=true
Categories=Settings;System;
DESKTOPEOF
cat > /usr/share/applications/simplemode-ocr.desktop <<'DESKTOPEOF'
[Desktop Entry]
Type=Application
Name=SimpleMode OCR
Comment=Extract text from an image with local Tesseract OCR
Exec=/usr/local/bin/simplemode-ocr %f
Icon=simplemode
Terminal=true
StartupNotify=true
Categories=Utility;Accessibility;
MimeType=image/png;image/jpeg;image/tiff;image/bmp;image/webp;
Keywords=OCR;Tesseract;image;text;scan;
DESKTOPEOF
echo "[✓] SiMod launchers added to the application menu"

# Configure command interceptor globally in /etc/bash.bashrc
cat >> /etc/bash.bashrc <<'GLOBALBASHRC'

# --- SimpleMode OS Command Interceptor ---
if [ -f "/opt/simplemode/assistant/interceptor.py" ]; then
    # Backup original command_not_found_handle if it exists and hasn't been backed up yet
    if declare -f command_not_found_handle >/dev/null && ! declare -f original_command_not_found_handle >/dev/null; then
        eval "original_$(declare -f command_not_found_handle)"
    fi

    command_not_found_handle() {
        /opt/simplemode/venv/bin/python3 "/opt/simplemode/assistant/interceptor.py" "$@"
        local status=$?
        if [ $status -eq 127 ]; then
            if declare -f original_command_not_found_handle >/dev/null; then
                original_command_not_found_handle "$@"
            else
                echo "bash: $1: command not found" >&2
            fi
        fi
        return $status
    }
fi
GLOBALBASHRC
echo "[✓] Command interceptor configured in /etc/bash.bashrc"

#------------------------------------------------------
# 5. Linutil System Toolbox
#------------------------------------------------------
echo ""
echo "━━━ Step 5/7: Installing Linutil Toolbox ━━━"

# Linutil is Chris Titus Tech's terminal toolbox (distro-agnostic task catalog).
# Pinned release: https://github.com/ChrisTitusTech/linutil/releases
LINUTIL_VERSION="2026.07.17"
LINUTIL_RELEASE_BASE="https://github.com/ChrisTitusTech/linutil/releases/download/${LINUTIL_VERSION}"

install_linutil() {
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
            echo "[!] Unsupported architecture: $(uname -m)."
            return 1
            ;;
    esac

    local target="/usr/local/bin/linutil"
    if [ -f "${target}" ] && printf '%s  %s\n' "${sha256}" "${target}" | sha256sum -c - >/dev/null 2>&1; then
        echo "[i] linutil ${LINUTIL_VERSION} is already installed"
        return 0
    fi

    if ! command -v curl &> /dev/null; then
        echo "[!] curl not available — skipping Linutil install."
        return 1
    fi

    local tmp
    tmp="$(mktemp)"
    trap 'rm -f "${tmp}"' EXIT
    echo "[*] Downloading Linutil ${LINUTIL_VERSION}..."
    if ! curl -fsSL -o "${tmp}" "${LINUTIL_RELEASE_BASE}/${asset}"; then
        echo "[!] Failed to download Linutil — skipping (SMOS still works)."
        return 1
    fi

    if ! printf '%s  %s\n' "${sha256}" "${tmp}" | sha256sum -c - >/dev/null 2>&1; then
        echo "[!] Linutil checksum mismatch — skipping install."
        return 1
    fi

    install -m 0755 "${tmp}" "${target}"
    trap - EXIT
    rm -f "${tmp}"
    echo "[✓] Linutil installed: $(${target} --version 2>/dev/null | head -n1)"
}

install_linutil || echo "[!] Linutil was not installed; continuing chroot setup."

# Desktop launcher for the toolbox
mkdir -p /usr/share/applications
cat > /usr/share/applications/linutil.desktop <<LINUTILDESKTOP
[Desktop Entry]
Type=Application
Name=System Toolbox
GenericName=Linux Utility Toolbox
Comment=Chris Titus Tech's Linutil — setup, optimize, and maintain your system
Exec=/usr/local/bin/linutil
Icon=utilities-terminal
Terminal=true
Categories=System;Utility;
Keywords=linutil;toolbox;titus;maintenance;
LINUTILDESKTOP
echo "[✓] Linutil desktop launcher installed"

#------------------------------------------------------
# 6. Desktop Customization (GNOME)
#------------------------------------------------------
echo ""
echo "━━━ Step 6/7: Desktop Customization ━━━"

# Install Wallpaper
if [ -f "${PROJECT_DIR}/debian/branding/wallpapers/smos-default.png" ]; then
    mkdir -p /usr/share/backgrounds
    cp "${PROJECT_DIR}/debian/branding/wallpapers/smos-default.png" /usr/share/backgrounds/
    echo "[✓] Default wallpaper installed"
fi

# GNOME schema overrides for default settings
mkdir -p /usr/share/glib-2.0/schemas/
cat > /usr/share/glib-2.0/schemas/99_simplemode.gschema.override <<'SCHEMAEOF'
[org.gnome.desktop.interface]
gtk-theme='Adwaita-dark'
icon-theme='simod'
font-name='Noto Sans 11'
document-font-name='Noto Sans 11'
monospace-font-name='Noto Sans Mono 11'
enable-animations=false

[org.gnome.desktop.peripherals.keyboard]
delay=250
repeat-interval=20

[org.gnome.mutter]
edge-tiling=true

[org.gnome.mutter.keybindings]
toggle-tiled-left=['<Super>Left']
toggle-tiled-right=['<Super>Right']

[org.gnome.desktop.background]
picture-uri='file:///usr/share/backgrounds/smos-default.png'
picture-uri-dark='file:///usr/share/backgrounds/smos-default.png'
picture-options='zoom'

[org.gnome.desktop.wm.preferences]
titlebar-font='Noto Sans Bold 11'
button-layout='close,minimize,maximize:'

[org.gnome.shell]
favorite-apps=['simplemode-center.desktop', 'simplemode-onboarding.desktop', 'org.gnome.Software.desktop', 'firefox.desktop', 'org.gnome.Nautilus.desktop', 'org.gnome.Terminal.desktop', 'libreoffice-writer.desktop', 'org.gnome.Settings.desktop']
SCHEMAEOF

glib-compile-schemas /usr/share/glib-2.0/schemas/ 2>/dev/null || true
echo "[✓] GNOME defaults configured"

#------------------------------------------------------
# 7. First-Boot Welcome / Onboarding
#------------------------------------------------------
echo ""
echo "━━━ Step 7/7: Setting Up First-Boot Welcome ━━━"

# Install welcome script (kept in sync with debian/welcome/welcome.sh)
mkdir -p /usr/local/bin
cp "${PROJECT_DIR}/debian/welcome/welcome.sh" /usr/local/bin/simplemode-welcome
chmod +x /usr/local/bin/simplemode-welcome

# Create autostart entry (runs on first login)
mkdir -p /etc/skel/.config/autostart
cat > /etc/skel/.config/autostart/simplemode-center.desktop <<'CENTEREOF'
[Desktop Entry]
Type=Application
Name=SimpleMode app center
Exec=/usr/local/bin/simplemode-center --background
OnlyShowIn=GNOME;Unity;
X-GNOME-Autostart-enabled=true
Terminal=false
CENTEREOF
cat > /etc/skel/.config/autostart/simplemode-welcome.desktop <<'AUTOEOF'
[Desktop Entry]
Type=Application
Name=SimpleMode Welcome
Comment=First-boot setup wizard for SimpleMode OS
Exec=/usr/local/bin/simplemode-welcome
X-GNOME-Autostart-enabled=true
X-GNOME-Autostart-Delay=8
Terminal=false
AUTOEOF

echo "[✓] First-boot welcome configured"

#------------------------------------------------------
# Done!
#------------------------------------------------------
echo ""
echo "╔══════════════════════════════════════════════╗"
echo "║  ✓ SimpleMode OS customization complete!     ║"
echo "║                                              ║"
echo "║  Installed:                                  ║"
echo "║    • Custom branding (SimpleMode OS 1.0)     ║"
echo "║    • Pre-installed applications              ║"
echo "║    • Onboarding wizard (first-boot)          ║"
echo "║    • Terminal assistant                      ║"
echo "║    • Linutil system toolbox                  ║"
echo "║    • PageTree knowledge base                 ║"
echo "║    • GNOME desktop customization             ║"
echo "║                                              ║"
echo "║  Now click NEXT in Cubic to generate ISO.    ║"
echo "╚══════════════════════════════════════════════╝"
echo ""

# Clean up
apt clean
rm -rf /tmp/*.bak 2>/dev/null || true
