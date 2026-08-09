#!/bin/bash
#======================================================
# SimpleMode OS — Terminal Assistant Launcher
#======================================================

set -e

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
PYTHON_BIN="${PROJECT_DIR}/venv/bin/python"
if [ ! -x "$PYTHON_BIN" ]; then
    echo "Virtual environment not found. Run ./setup.sh first."
    exit 1
fi

if [ ! -f "${PROJECT_DIR}/assistant/assistant.py" ]; then
    echo "Assistant source not found in ${PROJECT_DIR}."
    exit 1
fi

MODE="beginner"
if [ -f "${HOME}/.config/simplemode/profile.json" ] || [ -f "${HOME}/.simplemode-profile" ]; then
    MODE=$(PYTHONPATH="${PROJECT_DIR}${PYTHONPATH:+:$PYTHONPATH}" "$PYTHON_BIN" -m onboarding.profile --user-type)
fi

exec "$PYTHON_BIN" "${PROJECT_DIR}/assistant/assistant.py" \
    --knowledge "${PROJECT_DIR}/knowledge" \
    --mode "$MODE" "$@"
