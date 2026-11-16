#!/usr/bin/env python3
"""Apply/undo the diagnosed Hyprland hardware-cursor workaround locally."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

MARKER = '# SimpleMode cursor-plane workaround'


def patched_config(text: str) -> str:
    if MARKER in text:
        raise ValueError('Workaround already exists; use --check or --restore.')
    return text.rstrip() + '\n\n' + MARKER + '\ncursor {\n    no_hardware_cursors = true\n}\n'


def hypr(*args: str) -> str:
    result = subprocess.run(['hyprctl', *args], capture_output=True, text=True, timeout=5, check=True)
    return result.stdout.strip()


def cursor_mode() -> int:
    result = json.loads(hypr('-j', 'getoption', 'cursor:no_hardware_cursors'))
    value = result.get('int')
    if type(value) is not int or value not in (0, 1, 2):
        raise ValueError('Unexpected cursor mode from Hyprland; no changes made.')
    return value


def atomic_write(path: Path, content: str, mode: int = 0o600) -> None:
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(content)
        temporary.chmod(mode)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def apply(config: Path, state: Path) -> None:
    if config.is_symlink():
        raise ValueError('Configuration is a symlink; resolve its intended target before editing.')
    original = config.read_text(encoding='utf-8')
    updated = patched_config(original)
    previous_mode = cursor_mode()  # Confirm IPC works before writing anything.
    if state.exists():
        raise ValueError(f'A repair backup already exists: {state}. Restore it before reapplying.')
    state.parent.mkdir(parents=True, exist_ok=True)
    permissions = config.stat().st_mode & 0o777
    snapshot = {'config': str(config.resolve()), 'original': original,
                'sha256_after': digest(updated), 'cursor_mode': previous_mode, 'permissions': permissions}
    # Exclusive backup creation never overwrites a previous recovery point.
    with state.open('x', encoding='utf-8') as stream:
        state.chmod(0o600)
        json.dump(snapshot, stream)
    try:
        atomic_write(config, updated, permissions)
        hypr('keyword', 'cursor:no_hardware_cursors', 'true')
        if cursor_mode() != 1:
            raise RuntimeError('Hyprland did not enable software cursors.')
    except Exception:
        atomic_write(config, original, permissions)
        try:
            hypr('keyword', 'cursor:no_hardware_cursors', str(previous_mode))
        except (OSError, ValueError, subprocess.SubprocessError):
            print(f'Original file restored. Live rollback could not be verified; recovery backup: {state}')
        else:
            state.unlink()
        raise
    print('Software cursors enabled and verified; configuration saved for the next login.')
    print(f'Backup: {state}\nMove the mouse to confirm whether the stutter is gone. Use --restore to undo.')


def restore(state: Path) -> None:
    snapshot = json.loads(state.read_text(encoding='utf-8'))
    config = Path(snapshot['config'])
    if config.is_symlink() or digest(config.read_text(encoding='utf-8')) != snapshot['sha256_after']:
        raise ValueError('Configuration changed since the repair. Preserve it and restore manually from the backup.')
    mode = snapshot['cursor_mode']
    if type(mode) is not int or mode not in (0, 1, 2):
        raise ValueError('Invalid backup cursor mode.')
    hypr('keyword', 'cursor:no_hardware_cursors', str(mode))
    atomic_write(config, snapshot['original'], snapshot['permissions'])
    state.unlink()
    print('Original cursor configuration restored.')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--apply', action='store_true')
    action.add_argument('--restore', action='store_true')
    parser.add_argument('--config', type=Path, default=Path.home() / '.config/hypr/hyprland.conf')
    parser.add_argument('--state', type=Path, default=Path.home() / '.local/state/simplemode/mouse-repair.json')
    args = parser.parse_args()
    try:
        if args.restore:
            restore(args.state)
        elif args.apply:
            apply(args.config, args.state)
        else:
            print(f'Current no_hardware_cursors mode: {cursor_mode()} (0=hardware, 1=software, 2=auto).')
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
        print(f'Mouse repair could not complete: {error}')
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
