#!/bin/bash
#======================================================
# SimpleMode OS — Onboarding Wizard (Terminal UI)
# Uses whiptail for beautiful terminal dialogs
#======================================================

set -e

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROFILE_FILE="${HOME}/.simplemode-profile"
SKIP_DESKTOP=false
case "${1:-}" in
    --skip-desktop)
        SKIP_DESKTOP=true
        shift
        ;;
    "") ;;
    *)
        printf 'Usage: %s [--skip-desktop]\n' "$0" >&2
        exit 2
        ;;
esac

# Colors for non-whiptail output
GREEN='\033[0;32m'
CYAN='\033[0;36m'
YELLOW='\033[1;33m'
BOLD='\033[1m'
NC='\033[0m'

# Terminal dimensions
TERM_HEIGHT=$(tput lines 2>/dev/null || echo 24)
TERM_WIDTH=$(tput cols 2>/dev/null || echo 80)
DIALOG_HEIGHT=$((TERM_HEIGHT - 4))
DIALOG_WIDTH=$((TERM_WIDTH - 10))
[ "$DIALOG_WIDTH" -gt 76 ] && DIALOG_WIDTH=76
[ "$DIALOG_HEIGHT" -gt 24 ] && DIALOG_HEIGHT=24
[ "$DIALOG_WIDTH" -lt 60 ] && DIALOG_WIDTH=60
[ "$DIALOG_HEIGHT" -lt 15 ] && DIALOG_HEIGHT=15

#------------------------------------------------------
# Step 1: Welcome Screen
#------------------------------------------------------
welcome_screen() {
    whiptail --title "SimpleMode OS" \
        --msgbox "\
    ╔═══════════════════════════════════════╗
    ║                                       ║
    ║     SiMod  Welcome to SimpleMode OS   ║
    ║                                       ║
    ║   Your Personalized Linux Experience  ║
    ║                                       ║
    ║   This wizard will configure your     ║
    ║   desktop in just 2 simple steps.     ║
    ║                                       ║
    ╚═══════════════════════════════════════╝

    SimpleMode OS adapts its interface based on
    your experience level and preferred style.

    Press OK to begin setup..." \
        $DIALOG_HEIGHT $DIALOG_WIDTH
}

#------------------------------------------------------
# Step 2: Select User Type
#------------------------------------------------------
select_user_type() {
    if ! USER_TYPE=$(whiptail --title "SimpleMode OS — Step 1 of 2" \
        --radiolist "\
Select your experience level:

Use ARROW KEYS to move, SPACE to select, ENTER to confirm.
" "$DIALOG_HEIGHT" "$DIALOG_WIDTH" 3 \
        "elder"    "Elder / Senior — Bigger icons, bigger fonts, high contrast" OFF \
        "beginner" "Beginner — Simplified menus, help buttons everywhere"       ON \
        "advanced" "Advanced — Full Linux desktop, all features enabled"        OFF \
        3>&1 1>&2 2>&3); then
        printf '%s\n' 'Setup cancelled.'
        exit 1
    fi
}

#------------------------------------------------------
# Step 3: Select Desktop Style
#------------------------------------------------------
select_desktop_style() {
    if ! DESKTOP_STYLE=$(whiptail --title "SimpleMode OS — Step 2 of 2" \
        --radiolist "\
Choose your preferred desktop layout:

Use ARROW KEYS to move, SPACE to select, ENTER to confirm.
" "$DIALOG_HEIGHT" "$DIALOG_WIDTH" 3 \
        "windows" "Windows Style — Bottom taskbar, start menu, system tray"    OFF \
        "macos"   "macOS Style — Top menu bar, bottom dock"                    OFF \
        "linux"   "Linux Style — GNOME top bar, Activities overview"           ON \
        3>&1 1>&2 2>&3); then
        printf '%s\n' 'Setup cancelled.'
        exit 1
    fi
}

#------------------------------------------------------
# Step 4: Confirmation
#------------------------------------------------------
confirm_selection() {
    case "$USER_TYPE" in
        elder)    TYPE_DISPLAY="👴 Elder / Senior";;
        beginner) TYPE_DISPLAY="🌱 Beginner";;
        advanced) TYPE_DISPLAY="⚡ Advanced";;
        *) return 1;;
    esac

    case "$DESKTOP_STYLE" in
        windows) STYLE_DISPLAY="🪟 Windows Style";;
        macos)   STYLE_DISPLAY="🍎 macOS Style";;
        linux)   STYLE_DISPLAY="SiMod Linux Style";;
        *) return 1;;
    esac

    whiptail --title "SimpleMode OS — Confirm Setup" \
        --yesno "\
Your personalized configuration:

    ┌─────────────────────────────────────┐
    │                                     │
    │  Experience Level:                  │
    │    ${TYPE_DISPLAY}                  
    │                                     │
    │  Desktop Style:                     │
    │    ${STYLE_DISPLAY}                 
    │                                     │
    └─────────────────────────────────────┘

Apply these settings?" \
        "$DIALOG_HEIGHT" "$DIALOG_WIDTH"
}

#------------------------------------------------------
# Step 5: Save Profile & Apply Settings
#------------------------------------------------------
apply_settings() {
    local python_bin="${PROJECT_DIR}/venv/bin/python"
    if [ ! -x "$python_bin" ]; then
        python_bin="python3"
    fi

    cli_args=(
        --user-type "$USER_TYPE"
        --desktop-style "$DESKTOP_STYLE"
    )
    if [ "$SKIP_DESKTOP" = true ] || { [ -z "$DISPLAY" ] && [ -z "$WAYLAND_DISPLAY" ]; }; then
        cli_args+=(--skip-desktop)
    fi
    PYTHONPATH="$PROJECT_DIR${PYTHONPATH:+:$PYTHONPATH}" "$python_bin" -m onboarding.cli "${cli_args[@]}"
}

save_profile() {
    echo ""
    echo -e "${GREEN}╔══════════════════════════════════════════════╗${NC}"
    echo -e "${GREEN}║  ✓ Profile saved successfully!              ║${NC}"
    echo -e "${GREEN}╚══════════════════════════════════════════════╝${NC}"
    echo ""
    echo -e "  ${BOLD}User Type:${NC}     ${USER_TYPE}"
    echo -e "  ${BOLD}Desktop Style:${NC} ${DESKTOP_STYLE}"
    echo -e "  ${BOLD}Profile File:${NC}  ${PROFILE_FILE}"
    echo ""
    echo -e "  ${YELLOW}What's next:${NC}"
    echo -e "    • Run the assistant:  ${CYAN}./simplemode-assistant.sh${NC}"
    echo -e "    • Open the web demo:  ${CYAN}xdg-open demo/index.html${NC}"
    echo ""
}

#------------------------------------------------------
# Main
#------------------------------------------------------
run_wizard() {
    welcome_screen
    while true; do
        select_user_type
        select_desktop_style
        if confirm_selection; then
            break
        fi
    done
    apply_settings
    save_profile
}

# Check for whiptail
if ! command -v whiptail &> /dev/null; then
    echo "Installing whiptail..."
    if ! sudo apt install -y whiptail 2>/dev/null; then
        echo "ERROR: 'whiptail' is required for the wizard but could not be installed."
        exit 1
    fi
fi

run_wizard
