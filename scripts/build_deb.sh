#!/usr/bin/env bash
# Build an offline, pure-Python Debian package without invoking pip.
set -euo pipefail
if [[ "${1:-}" == --help || "${1:-}" == -h ]]; then
    printf 'Usage: bash scripts/build_deb.sh [OUTPUT_DIR]\nRequires python3 and dpkg-deb; downloads nothing. Targets Debian 12+ / compatible Ubuntu.\n'
    exit 0
fi
[[ $# -le 1 ]] || { printf 'Expected at most one output directory\n' >&2; exit 2; }
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
OUTPUT="${1:-$ROOT/dist}"
command -v dpkg-deb >/dev/null || { printf 'dpkg-deb is required\n' >&2; exit 1; }
mkdir -p -- "$OUTPUT"
OUTPUT="$(cd -- "$OUTPUT" && pwd -P)"
STAGE="$(mktemp -d)"
trap 'rm -rf -- "$STAGE"' EXIT
VERSION="$(python3 - "$ROOT" "$STAGE" <<'PY'
import os
import gzip
from pathlib import Path
import re
import shutil
import sys

root, stage = map(Path, sys.argv[1:])
version = re.search(r'^version = "([0-9]+\.[0-9]+\.[0-9]+)"$', (root / 'pyproject.toml').read_text(), re.M)
if not version:
    sys.exit('Expected a stable X.Y.Z project version; define a Debian version mapping before prereleases')
version = version[1] + '-1'
package = stage / 'usr/share/aie/aie'
for source in sorted((root / 'src/aie').rglob('*')):
    relative = source.relative_to(root / 'src/aie')
    if source.is_symlink() or '__pycache__' in relative.parts:
        continue
    if source.is_file() and (source.suffix == '.py' or (relative.parts[0] == 'knowledge' and source.suffix in {'.md', '.json'})):
        target = package / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        target.chmod(0o644)
launcher = stage / 'usr/bin/aie'
launcher.parent.mkdir(parents=True)
launcher.write_text('#!/usr/bin/python3 -I\nimport sys\nsys.path.insert(0, "/usr/share/aie")\nfrom aie.assistant import main\nraise SystemExit(main())\n')
launcher.chmod(0o755)
doc = stage / 'usr/share/doc/aie'
doc.mkdir(parents=True)
shutil.copyfile(root / 'LICENSE', doc / 'copyright')
shutil.copyfile(root / 'docs/distribution.md', doc / 'distribution.md')
manual = stage / 'usr/share/man/man1/aie.1.gz'
manual.parent.mkdir(parents=True)
manual.write_bytes(gzip.compress((root / 'docs/aie.1').read_bytes(), mtime=0))
completion = stage / 'usr/share/bash-completion/completions/aie'
completion.parent.mkdir(parents=True)
shutil.copyfile(root / 'scripts/aie.bash-completion', completion)
icon = stage / 'usr/share/icons/hicolor/scalable/apps/aie.svg'
icon.parent.mkdir(parents=True)
shutil.copyfile(root / 'docs/aie.svg', icon)
control = stage / 'DEBIAN'
control.mkdir()
size = sum(p.stat().st_size for p in (stage / 'usr').rglob('*') if p.is_file())
(control / 'control').write_text(f'''Package: aie
Version: {version}
Section: utils
Priority: optional
Architecture: all
Maintainer: jeevan72 <jeevan.l07022005@gmail.com>
Depends: python3 (>= 3.10), python3-rich (>= 13.3.1), python3-rapidfuzz (>= 2.13.7)
Suggests: man-db
Installed-Size: {(size + 1023) // 1024}
Homepage: https://github.com/jeevan72/aie
Description: Offline-first local AI terminal assistant
 Bundles curated Linux knowledge and uses system Python dependencies.
 Optional Ollama models and expanded knowledge are not included.
''')
for directory, _, files in os.walk(stage):
    Path(directory).chmod(0o755)
    for name in files:
        path = Path(directory) / name
        path.chmod(0o755 if path == launcher else 0o644)
print(version)
PY
)"
dpkg-deb --root-owner-group --build "$STAGE" "$OUTPUT/aie_${VERSION}_all.deb"
