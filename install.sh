#!/usr/bin/env bash
set -euo pipefail

# AIE - Offline-First Local AI Terminal Assistant Installer

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET_BIN_DIR="${HOME}/.local/bin"
TARGET_LINK="${TARGET_BIN_DIR}/aie"

echo "=== Installing AIE Local Assistant ==="

# Check Python 3
if ! command -v python3 >/dev/null 2>&1; then
    echo "Error: python3 is required but not found." >&2
    exit 1
fi

echo "✓ Python 3 found: $(python3 --version)"

# Ensure target bin directory exists
mkdir -p "${TARGET_BIN_DIR}"

# Set up virtual environment if needed
VENV_DIR="${SCRIPT_DIR}/venv"
if [ ! -d "${VENV_DIR}" ]; then
    echo "Setting up Python virtual environment..."
    if python3 -m venv "${VENV_DIR}" >/dev/null 2>&1; then
        echo "✓ Virtual environment created."
        "${VENV_DIR}/bin/pip" install --upgrade pip
        "${VENV_DIR}/bin/pip" install -r "${SCRIPT_DIR}/requirements.txt"
    else
        rm -rf "${VENV_DIR}"
        echo "Notice: python3-venv not available. Using system Python or existing environment."
    fi
fi

# Ensure launcher is executable
chmod +x "${SCRIPT_DIR}/aie"

# Create symlink in ~/.local/bin
if [ -L "${TARGET_LINK}" ] || [ -f "${TARGET_LINK}" ]; then
    rm -f "${TARGET_LINK}"
fi
ln -s "${SCRIPT_DIR}/aie" "${TARGET_LINK}"
echo "✓ Symlinked ${TARGET_LINK} -> ${SCRIPT_DIR}/aie"

# Check PATH
if [[ ":$PATH:" != *":${TARGET_BIN_DIR}:"* ]]; then
    echo "Notice: ${TARGET_BIN_DIR} is not in your PATH."
    echo "Add the following line to your ~/.bashrc or ~/.profile:"
    echo '  export PATH="$HOME/.local/bin:$PATH"'
fi

# Check Ollama and local model
if command -v ollama >/dev/null 2>&1; then
    echo "✓ Ollama is installed."
    if ollama list 2>/dev/null | grep -q "qwen3.5:0.8b"; then
        echo "✓ Model 'qwen3.5:0.8b' is ready."
    else
        echo "Notice: Default model 'qwen3.5:0.8b' is not downloaded yet."
        echo "To download, run:"
        echo "  ollama pull qwen3.5:0.8b"
    fi
else
    echo "Notice: Ollama not found. You can still use AIE in offline mode with:"
    echo "  AIE_PROVIDER=offline aie \"<question>\""
fi

echo "=== AIE Installation Complete! ==="
echo "Try running:"
echo "  aie commands"
echo "  aie \"How do I connect to Wi-Fi?\""
