#!/usr/bin/env bash
# PyInstaller is a build-only extra; never install it automatically.
set -euo pipefail
if [[ "${1:-}" == --help || "${1:-}" == -h ]]; then
    printf 'Usage: bash scripts/build_binary.sh [OUTPUT_DIR]\nRequires Python with aie dependencies and PyInstaller installed. Downloads nothing.\nBuild separately on each target architecture/libc; output is not universally portable.\n'
    exit 0
fi
[[ $# -le 1 ]] || { printf 'Expected at most one output directory\n' >&2; exit 2; }
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
OUTPUT="${1:-$ROOT/dist}"
PYTHON="${PYTHON:-python3}"
"$PYTHON" -c 'import PyInstaller, rich, rapidfuzz' || {
    printf 'Pre-provision the binary extra (aie[binary]) in your build environment. No dependencies were downloaded.\n' >&2
    exit 1
}
mkdir -p -- "$OUTPUT"
OUTPUT="$(cd -- "$OUTPUT" && pwd -P)"
STAGE="$(mktemp -d)"
trap 'rm -rf -- "$STAGE"' EXIT
"$PYTHON" - "$ROOT" "$STAGE" <<'PY'
from pathlib import Path
import shutil
import sys

root, stage = map(Path, sys.argv[1:])
knowledge = stage / 'knowledge'
knowledge.mkdir()
for source in (root / 'src/aie/knowledge').rglob('*'):
    if source.is_file() and not source.is_symlink() and source.suffix in {'.md', '.json'}:
        target = knowledge / source.relative_to(root / 'src/aie/knowledge')
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
(stage / 'entry.py').write_text('from aie.assistant import main\nraise SystemExit(main())\n')
PY
"$PYTHON" -m PyInstaller --noconfirm --clean --onefile --name aie \
    --paths "$ROOT/src" --add-data "$STAGE/knowledge:aie/knowledge" \
    --collect-submodules aie --collect-submodules rich \
    --collect-all rapidfuzz --copy-metadata rich --copy-metadata rapidfuzz \
    --distpath "$OUTPUT" --workpath "$STAGE/build" --specpath "$STAGE" "$STAGE/entry.py"
printf 'Built %s/aie for %s. Record libc/OS and architecture before releasing.\n' "$OUTPUT" "$(uname -m)"
