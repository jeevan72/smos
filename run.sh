#!/bin/bash
#======================================================
# SimpleMode OS — Main Auto-Runner
#
# If no profile exists, launches onboarding wizard first.
# Then automatically runs the terminal assistant.
#======================================================

set -e

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
PYTHON_BIN="${PROJECT_DIR}/venv/bin/python"
if [ ! -x "$PYTHON_BIN" ]; then
    PYTHON_BIN="python3"
fi

profile_is_valid() {
    PYTHONPATH="${PROJECT_DIR}${PYTHONPATH:+:$PYTHONPATH}" "$PYTHON_BIN" \
        -m onboarding.profile --valid >/dev/null 2>&1
}

if ! profile_is_valid; then
    printf '%s\n' "No valid configuration found. Launching Onboarding Wizard..."
    bash "${PROJECT_DIR}/simplemode-wizard.sh"
fi

if profile_is_valid; then
    exec bash "${PROJECT_DIR}/simplemode-assistant.sh"
fi
printf '%s\n' "Setup incomplete. Exiting." >&2
exit 1
