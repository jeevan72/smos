#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
INSTALLER="$ROOT/install.sh"

assert_failure() {
    if "$@" >/dev/null 2>&1; then
        printf 'expected failure: %s\n' "$*" >&2
        exit 1
    fi
}

if [ "$(id -u)" -eq 0 ]; then
    assert_failure sh "$INSTALLER"
else
    assert_failure env SMOS_INTERACTIVE=invalid sh "$INSTALLER"
    assert_failure env SMOS_INTERACTIVE=always sh "$INSTALLER"
    assert_failure env SMOS_REF=test-ref sh "$INSTALLER"
    assert_failure env SMOS_SHA256=not-a-digest sh "$INSTALLER"
fi

printf '%s\n' 'installer preflight tests passed'
