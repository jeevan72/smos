#!/bin/sh
# Apply SiMod branding to the currently running Ubuntu installation.
# Run as root: sudo ./debian/branding/apply-live.sh
set -eu

if [ "$(id -u)" -ne 0 ]; then
    echo "Run this script with sudo." >&2
    exit 1
fi

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PROJECT_DIR=$(CDPATH= cd -- "${SCRIPT_DIR}/../.." && pwd)
STAMP=$(date +%Y%m%d-%H%M%S)
BACKUP_DIR="/var/backups/simod-branding-${STAMP}"
mkdir -p "${BACKUP_DIR}"

backup() {
    if [ -e "$1" ] || [ -L "$1" ]; then
        mkdir -p "${BACKUP_DIR}$(dirname "$1")"
        cp -a "$1" "${BACKUP_DIR}$1"
    fi
}

replace() {
    source="$1"
    target="$2"
    backup "${target}"
    install -Dm644 "${source}" "${target}"
}

replace_gnome_resource_logo() {
    resource_file="$1"
    [ -f "${resource_file}" ] || return 0
    command -v gresource >/dev/null 2>&1 || return 0
    command -v glib-compile-resources >/dev/null 2>&1 || return 0

    resource_dir=$(mktemp -d)
    gresource list "${resource_file}" | while IFS= read -r resource_path; do
        relative_path=${resource_path#/org/gnome/shell/theme/}
        mkdir -p "${resource_dir}/$(dirname "${relative_path}")"
        gresource extract "${resource_file}" "${resource_path}" > "${resource_dir}/${relative_path}"
    done
    install -m 0644 "${WHITE}" "${resource_dir}/gnome-shell-start.svg"
    {
        printf '%s\n' '<?xml version="1.0" encoding="UTF-8"?>'
        printf '%s\n' '<gresources><gresource prefix="/org/gnome/shell/theme">'
        find "${resource_dir}" -type f ! -name 'theme.gresource.xml' ! -name 'simod-theme.gresource' \
            -printf '%P\n' | sort | while IFS= read -r entry; do
                printf '  <file>%s</file>\n' "${entry}"
            done
        printf '%s\n' '</gresource></gresources>'
    } > "${resource_dir}/theme.gresource.xml"
    glib-compile-resources --target="${resource_dir}/simod-theme.gresource" \
        --sourcedir="${resource_dir}" "${resource_dir}/theme.gresource.xml"
    backup "${resource_file}"
    install -m 0644 "${resource_dir}/simod-theme.gresource" "${resource_file}"
    rm -rf "${resource_dir}"
}

WHITE="${SCRIPT_DIR}/icons/simplemode-white.svg"
BLACK="${SCRIPT_DIR}/icons/simplemode.svg"
PNG="${SCRIPT_DIR}/icons/simplemode.png"
LOGIN_WHITE="${SCRIPT_DIR}/icons/simplemode-login-white.svg"
LOGIN_BLACK="${SCRIPT_DIR}/icons/simplemode-login.svg"
LOGIN_WHITE_PNG="${SCRIPT_DIR}/icons/simplemode-login-white.png"
LOGIN_BLACK_PNG="${SCRIPT_DIR}/icons/simplemode-login.png"

# OS identity (keep Ubuntu's technical ID/codename for package compatibility).
backup /etc/os-release
sed -i \
    -e 's/^PRETTY_NAME=.*/PRETTY_NAME="SimpleMode OS 1.0"/' \
    -e 's/^NAME=.*/NAME="SimpleMode OS"/' \
    -e 's/^VERSION=.*/VERSION="1.0 (SiMod)"/' \
    -e 's#^HOME_URL=.*#HOME_URL="https://github.com/jeevan72/smos"#' \
    -e 's#^SUPPORT_URL=.*#SUPPORT_URL="https://github.com/jeevan72/smos/issues"#' \
    -e 's#^BUG_REPORT_URL=.*#BUG_REPORT_URL="https://github.com/jeevan72/smos/issues"#' \
    /etc/os-release
grep -q '^LOGO=' /etc/os-release || printf '%s\n' 'LOGO=simplemode' >> /etc/os-release

if [ -f /etc/lsb-release ]; then
    backup /etc/lsb-release
    sed -i \
        -e 's/^DISTRIB_ID=.*/DISTRIB_ID=SimpleMode/' \
        -e 's/^DISTRIB_DESCRIPTION=.*/DISTRIB_DESCRIPTION="SimpleMode OS 1.0"/' \
        /etc/lsb-release
fi

for banner in /etc/issue /etc/issue.net /etc/motd; do
    backup "${banner}"
done
printf 'SimpleMode OS 1.0 \\n \\l\n' > /etc/issue
printf 'SimpleMode OS 1.0\n' > /etc/issue.net
printf 'Welcome to SimpleMode OS 1.0\n' > /etc/motd

# System icon theme, login/startup artwork, and legacy Ubuntu logo lookups.
if [ -d "${SCRIPT_DIR}/icons/hicolor" ]; then
    cp -r "${SCRIPT_DIR}/icons/hicolor"/* /usr/share/icons/hicolor/
fi
if [ -d "${SCRIPT_DIR}/icons/simod" ]; then
    mkdir -p /usr/share/icons/simod
    cp -r "${SCRIPT_DIR}/icons/simod"/* /usr/share/icons/simod/
    gtk-update-icon-cache -f -t /usr/share/icons/simod >/dev/null 2>&1 || true
fi
replace "${BLACK}" /usr/share/icons/hicolor/scalable/apps/simplemode.svg
replace "${WHITE}" /usr/share/icons/hicolor/scalable/apps/simplemode-white.svg
replace "${PNG}" /usr/share/pixmaps/simplemode.png
replace "${WHITE}" /usr/share/pixmaps/ubuntu-logo.svg
replace "${LOGIN_BLACK}" /usr/share/pixmaps/ubuntu-logo-text.svg
replace "${LOGIN_WHITE}" /usr/share/pixmaps/ubuntu-logo-text-dark.svg
if [ -f "${LOGIN_BLACK_PNG}" ]; then
    replace "${LOGIN_BLACK_PNG}" /usr/share/pixmaps/ubuntu-logo-text.png
fi
if [ -f "${LOGIN_WHITE_PNG}" ]; then
    replace "${LOGIN_WHITE_PNG}" /usr/share/pixmaps/ubuntu-logo-text-dark.png
fi
for theme in Yaru Yaru-dark; do
    replace "${WHITE}" "/usr/share/gnome-shell/theme/${theme}/gnome-shell-start.svg"
    replace "${WHITE}" "/usr/share/icons/${theme}/scalable/actions/view-app-grid-ubuntu-symbolic.svg"
    replace "${WHITE}" "/usr/share/icons/${theme}/scalable/actions/view-app-grid-symbolic.svg"
done

# GDM's login screen loads its logo from compiled resources. Rebuild the two
# resources that contain the startup mark so the replacement is real, not just
# a loose file that GDM never reads.
replace_gnome_resource_logo /usr/share/gnome-shell/gdm-theme.gresource
replace_gnome_resource_logo /usr/share/gnome-shell/theme/Yaru/gnome-shell-theme.gresource

# Boot splash: Plymouth runs before GNOME and needs its own theme and image.
install -d /usr/share/plymouth/themes/simplemode
replace "${SCRIPT_DIR}/plymouth/simplemode/simplemode.plymouth" \
    /usr/share/plymouth/themes/simplemode/simplemode.plymouth
replace "${SCRIPT_DIR}/plymouth/simplemode/simplemode.script" \
    /usr/share/plymouth/themes/simplemode/simplemode.script
replace "${SCRIPT_DIR}/plymouth/simplemode/simplemode.png" \
    /usr/share/plymouth/themes/simplemode/simplemode.png
replace "${SCRIPT_DIR}/plymouth/simplemode/simplemode-white.png" \
    /usr/share/plymouth/themes/simplemode/simplemode-white.png
update-alternatives --install /usr/share/plymouth/themes/default.plymouth default.plymouth \
    /usr/share/plymouth/themes/simplemode/simplemode.plymouth 200
update-alternatives --set default.plymouth /usr/share/plymouth/themes/simplemode/simplemode.plymouth

# Ensure Ubuntu Dock uses the SiMod launcher list where the current session permits it.
if command -v gsettings >/dev/null 2>&1 && [ -n "${DBUS_SESSION_BUS_ADDRESS:-}" ]; then
    gsettings set org.gnome.shell favorite-apps \
        "['simplemode-onboarding.desktop', 'org.gnome.Software.desktop', 'firefox_firefox.desktop', 'org.gnome.Nautilus.desktop', 'org.gnome.Settings.desktop']" \
        >/dev/null 2>&1 || true
fi

# Refresh icon caches and boot assets when those tools are installed.
gtk-update-icon-cache -f -t /usr/share/icons/Yaru >/dev/null 2>&1 || true
gtk-update-icon-cache -f -t /usr/share/icons/Yaru-dark >/dev/null 2>&1 || true
update-grub >/dev/null 2>&1 || true
update-initramfs -u >/dev/null 2>&1 || true

echo "SiMod branding applied. Backup: ${BACKUP_DIR}"
echo "Log out and reboot to refresh GDM, GNOME Shell, and Plymouth."
