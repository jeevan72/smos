#!/usr/bin/env python3
"""Build the optional Rust indexer for the Python interpreter running this tool."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def validate_binary(path: Path, timeout: int = 15) -> None:
    """Load in a child process so a broken extension cannot crash the builder."""
    probe = (
        "import importlib.util,sys; "
        "s=importlib.util.spec_from_file_location('smos_rag_native',sys.argv[1]); "
        "m=importlib.util.module_from_spec(s); s.loader.exec_module(m); "
        "assert m.INDEX_VERSION==1; "
        "idf,features,postings=m.build_index([('wifi network','wifi',False)],frozenset()); "
        "assert 'wifi' in idf and len(features)==1 and postings['wifi']==[0]"
    )
    subprocess.run([sys.executable, "-c", probe, str(path)], check=True,
                   capture_output=True, text=True, timeout=timeout)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, help="Installed assistant directory")
    parser.add_argument("--offline", action="store_true", help="Use cached Cargo dependencies only")
    parser.add_argument("--timeout", type=int, default=180, help="Maximum build time in seconds")
    args = parser.parse_args()
    if sys.version_info < (3, 12):
        parser.error("The native indexer requires Python 3.12 or newer")
    if args.timeout < 1:
        parser.error("--timeout must be positive")
    project = Path(__file__).resolve().parents[1]
    crate = project / "crates" / "rag-native"
    env = dict(os.environ, PYO3_PYTHON=sys.executable)
    # Keep the output location predictable even if the caller uses CARGO_TARGET_DIR.
    target = crate / "target"
    command = [
        "cargo", "build", "--release", "--locked", "--manifest-path", str(crate / "Cargo.toml"),
        "--target-dir", str(target),
    ]
    if args.offline:
        command.append("--offline")
    try:
        subprocess.run(command, env=env, check=True, timeout=args.timeout)
    except (OSError, subprocess.SubprocessError) as error:
        print(f"Native build unavailable: {error}. The Python indexer remains usable. "
              "Install Cargo and provision the locked PyO3 dependencies on a connected machine; "
              "retry without --offline only when network access is available.", file=sys.stderr)
        return 1
    if sys.platform == "win32":
        source, filename = "smos_rag_native.dll", "smos_rag_native.pyd"
    elif sys.platform == "darwin":
        source, filename = "libsmos_rag_native.dylib", "smos_rag_native.abi3.so"
    else:
        source, filename = "libsmos_rag_native.so", "smos_rag_native.abi3.so"
    destination = args.destination or project / "assistant"
    destination.mkdir(parents=True, exist_ok=True)
    built = target / "release" / source
    temporary = None
    try:
        validate_binary(built)
        # Replace only after validating a staged copy, preserving a working binary on failure.
        with tempfile.TemporaryDirectory(prefix="smos-native-", dir=destination) as staging:
            temporary = Path(staging) / filename
            shutil.copy2(built, temporary)
            validate_binary(temporary)
            os.replace(temporary, destination / filename)
        manifest = {
            "schema": 1, "python": sys.version.split()[0], "platform": sys.platform,
            "binary_sha256": hashlib.sha256((destination / filename).read_bytes()).hexdigest(),
            "source_sha256": {str(path.relative_to(crate)): hashlib.sha256(path.read_bytes()).hexdigest()
                              for path in [crate / 'Cargo.toml', crate / 'Cargo.lock', *sorted((crate / 'src').rglob('*.rs'))]},
        }
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=destination,
                                         prefix=".native-build-", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(manifest, stream, indent=2)
            stream.write("\n")
        os.replace(temporary, destination / "smos_rag_native.build.json")
    except (OSError, subprocess.SubprocessError) as error:
        print(f"Native validation/install failed: {error}. Use the Python indexer.", file=sys.stderr)
        return 1
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    print(f"Built and validated Rust indexer: {destination / filename}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
