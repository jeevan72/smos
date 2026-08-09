#!/bin/bash
#======================================================
# SimpleMode OS — First Boot Welcome Script
#======================================================

WELCOME_FLAG="$HOME/.simplemode-welcomed"

if [ -f "$WELCOME_FLAG" ]; then
    exit 0
fi

profile_is_valid() {
    if [ -x "/opt/simplemode/venv/bin/python" ] && [ -f "/opt/simplemode/onboarding/profile.py" ]; then
        PYTHONPATH="/opt/simplemode${PYTHONPATH:+:$PYTHONPATH}" \
            /opt/simplemode/venv/bin/python -m onboarding.profile --valid >/dev/null 2>&1
        return $?
    fi
    if [ -x "$HOME/.local/share/simplemode/venv/bin/python" ] && [ -f "$HOME/.local/share/simplemode/onboarding/profile.py" ]; then
        PYTHONPATH="$HOME/.local/share/simplemode${PYTHONPATH:+:$PYTHONPATH}" \
            "$HOME/.local/share/simplemode/venv/bin/python" -m onboarding.profile --valid >/dev/null 2>&1
        return $?
    fi
    if [ -f "$HOME/.simplemode-profile" ]; then
        grep -Eq '^USER_TYPE=(elder|beginner|advanced)$' "$HOME/.simplemode-profile" && \
            grep -Eq '^DESKTOP_STYLE=(windows|macos|linux)$' "$HOME/.simplemode-profile"
    else
        return 1
    fi
}

if profile_is_valid; then
    touch "$WELCOME_FLAG"
    exit 0
fi

launch_onboarding() {
    local onboarding_launcher="${HOME}/.local/bin/simplemode-onboarding"
    local wizard_launcher="${HOME}/.local/bin/simplemode-wizard"
    if [ ! -x "$onboarding_launcher" ]; then
        onboarding_launcher="$(command -v simplemode-onboarding 2>/dev/null || true)"
    fi
    if [ ! -x "$wizard_launcher" ]; then
        wizard_launcher="$(command -v simplemode-wizard 2>/dev/null || true)"
    fi
    if [ -x "$onboarding_launcher" ] && [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
        if "$onboarding_launcher"; then
            return 0
        fi
    fi

    if [ -z "$wizard_launcher" ]; then
        return 1
    elif command -v gnome-terminal >/dev/null 2>&1; then
        gnome-terminal --wait -- bash -c \
            "\"$wizard_launcher\"; status=\$?; echo ''; echo 'Press Enter to close...'; read; exit \$status"
        return $?
    elif command -v xfce4-terminal >/dev/null 2>&1; then
        xfce4-terminal -e "bash -c '\"$wizard_launcher\"; status=\$?; echo \"Press Enter to close...\"; read; exit \$status'"
        return $?
    elif command -v xterm >/dev/null 2>&1; then
        xterm -e "bash -c '\"$wizard_launcher\"; status=\$?; echo \"Press Enter to close...\"; read; exit \$status'"
        return $?
    fi
    return 1
}

if launch_onboarding && profile_is_valid; then
    touch "$WELCOME_FLAG"
else
    if command -v zenity >/dev/null 2>&1; then
        zenity --warning \
            --title="SimpleMode setup was not completed" \
            --text="Open a terminal and run: simplemode-wizard" \
            --width=420 \
            --height=180 || true
    fi
fi

exit 0
