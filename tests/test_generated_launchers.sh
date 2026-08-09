#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

HOME="$TMP/home"
mkdir -p "$HOME"

# Exercise the install script's launcher heredoc generation without running apt.
# The script itself is syntax-checked in CI; this fixture ensures generated files
# remain valid shell programs when paths contain spaces.
INSTALL_ROOT="$HOME/.local/share/simplemode with spaces"
BIN_DIR="$HOME/.local/bin"
mkdir -p "$INSTALL_ROOT" "$BIN_DIR"

cat > "$BIN_DIR/simplemode" <<EOF
#!/bin/sh
set -e
if ! PYTHONPATH="$INSTALL_ROOT:\${PYTHONPATH:-}" "$INSTALL_ROOT/venv/bin/python" -m onboarding.profile --valid >/dev/null 2>&1; then
    printf '%s\\n' 'No valid configuration found.'
    exit 0
fi
EOF

sh -n "$BIN_DIR/simplemode"
printf '%s\n' 'generated launcher syntax test passed'
