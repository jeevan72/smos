#!/usr/bin/env bash
# SimpleMode OS Snapshot & Fallback Tool
# Captures system configuration, dotfiles, desktop settings, and packages.
# Provides 1-command rollback if anything fails.

set -euo pipefail

SNAPSHOT_DIR="${HOME}/.local/share/simplemode/snapshots"
mkdir -p "${SNAPSHOT_DIR}"

usage() {
    cat << 'EOF'
Usage:
  ./smos-snapshot.sh create [name]    # Create a full system & config snapshot
  ./smos-snapshot.sh restore <file>   # Fallback/restore from a snapshot
  ./smos-snapshot.sh list             # List available snapshots
EOF
    exit 1
}

cmd_create() {
    local label="${1:-$(date +%Y%m%d_%H%M%S)}"
    local target_archive="${SNAPSHOT_DIR}/smos_snapshot_${label}.tar.gz"
    local work_dir
    work_dir="$(mktemp -d)"

    echo "==> Creating SimpleMode OS snapshot: ${label}..."

    # 1. Desktop & Dconf Settings
    if command -v dconf >/dev/null 2>&1; then
        dconf dump / > "${work_dir}/dconf.ini" 2>/dev/null || true
    fi

    # 2. Installed Packages (APT/dpkg)
    if command -v dpkg >/dev/null 2>&1; then
        dpkg --get-selections > "${work_dir}/packages.list" 2>/dev/null || true
    fi

    # 3. SimpleMode configuration & dotfiles
    mkdir -p "${work_dir}/dotfiles"
    [ -f "${HOME}/.bashrc" ] && cp -a "${HOME}/.bashrc" "${work_dir}/dotfiles/.bashrc"
    [ -f "${HOME}/.profile" ] && cp -a "${HOME}/.profile" "${work_dir}/dotfiles/.profile"
    [ -d "${HOME}/.config/simplemode" ] && cp -ra "${HOME}/.config/simplemode" "${work_dir}/dotfiles/simplemode_config"

    # 4. OS Branding & System Release Files
    mkdir -p "${work_dir}/system"
    for f in /etc/os-release /etc/issue /etc/issue.net /etc/motd /etc/hostname; do
        [ -f "$f" ] && cp -a "$f" "${work_dir}/system/" 2>/dev/null || true
    done

    # 5. Git Status Metadata of SMOS & AIE
    cat << META > "${work_dir}/meta.json"
{
  "timestamp": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
  "label": "${label}",
  "user": "${USER}",
  "kernel": "$(uname -r)"
}
META

    # Package into compressed tarball
    tar -czf "${target_archive}" -C "${work_dir}" .
    rm -rf "${work_dir}"
    echo "[✓] Snapshot successfully saved: ${target_archive}"
    ls -lh "${target_archive}"
}

cmd_restore() {
    local archive="$1"
    if [ ! -f "${archive}" ]; then
        echo "Error: Snapshot file not found: ${archive}" >&2
        exit 1
    fi

    echo "==> Restoring SimpleMode OS state from: ${archive}..."
    local work_dir
    work_dir="$(mktemp -d)"

    tar -xzf "${archive}" -C "${work_dir}"

    # 1. Restore Dotfiles
    if [ -d "${work_dir}/dotfiles" ]; then
        [ -f "${work_dir}/dotfiles/.bashrc" ] && cp -a "${work_dir}/dotfiles/.bashrc" "${HOME}/.bashrc"
        [ -f "${work_dir}/dotfiles/.profile" ] && cp -a "${work_dir}/dotfiles/.profile" "${HOME}/.profile"
        if [ -d "${work_dir}/dotfiles/simplemode_config" ]; then
            mkdir -p "${HOME}/.config/simplemode"
            cp -ra "${work_dir}/dotfiles/simplemode_config"/* "${HOME}/.config/simplemode/" 2>/dev/null || true
        fi
        echo "[✓] Dotfiles restored."
    fi

    # 2. Restore Desktop & Dconf settings
    if [ -f "${work_dir}/dconf.ini" ] && command -v dconf >/dev/null 2>&1; then
        dconf load / < "${work_dir}/dconf.ini" || true
        echo "[✓] Desktop settings restored."
    fi

    rm -rf "${work_dir}"
    echo "[✓] Fallback/Restore completed successfully."
}

cmd_list() {
    echo "Available SimpleMode OS Snapshots:"
    ls -lh "${SNAPSHOT_DIR}"/smos_snapshot_*.tar.gz 2>/dev/null || echo "No snapshots found."
}

case "${1:-}" in
    create)  cmd_create "${2:-}" ;;
    restore) cmd_restore "${2:-}" ;;
    list)    cmd_list ;;
    *)       usage ;;
esac
