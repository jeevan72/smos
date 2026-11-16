#!/usr/bin/env python3
"""Provision optional features from a normal desktop terminal, with logged checks.

Default is a plan only. --apply downloads dependencies, embedding weights and
Speech Note; --with-llm also pulls the configured Ollama model. No sudo, arbitrary
shell commands, service changes, recording, or changes to desktop preferences.
Speech Note's microphone/model selection still requires its first-run interface.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shlex
import signal
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def plan(root=ROOT, with_llm=False, model='qwen3.5:0.8b'):
    python = str(root / 'venv/bin/python')
    steps = [
        ('python_environment', [sys._base_executable, '-m', 'venv', '--system-site-packages', str(root / 'venv')], 60),
        ('dependencies', [python, '-m', 'pip', 'install', '--disable-pip-version-check', '--retries', '1', '--timeout', '20', '-r', str(root / 'requirements.txt'), '-r', str(root / 'requirements-hybrid.txt')], 600),
        ('embedding_model', [python, str(root / 'tools/prepare_hybrid_model.py'), '--download'], 600),
        ('native_build', [python, str(root / 'tools/build_rag_native.py'), '--timeout', '300'], 330),
        ('speech_note', ['flatpak', 'install', '--user', '--noninteractive', 'flathub', 'net.mkiol.SpeechNote'], 1200),
    ]
    if with_llm:
        steps.append(('ollama_model', ['ollama', 'pull', model], 1800))
    steps.extend([
        ('mcp_protocol', [python, '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_mcp.py', '-v'], 90),
        ('dictation_readiness', [python, str(root / 'tools/dictation.py'), 'doctor', '--json'], 20),
        ('target_readiness', [python, str(root / 'tools/validate_target.py')], 120),
    ])
    return steps


def run_step(name, argv, timeout, output, *, root=ROOT):
    """Stream full output to disk, with process-group cleanup on deadline."""
    entry = {'name': name, 'argv': argv, 'timeout_seconds': timeout,
             'started_utc': datetime.now(timezone.utc).isoformat(), 'log': name + '.log'}
    env = dict(os.environ)
    # Explicit provisioning must not inherit an application's offline-only mode.
    for key in ('HF_HUB_OFFLINE', 'TRANSFORMERS_OFFLINE'):
        env.pop(key, None)
    with (output / entry['log']).open('w', encoding='utf-8') as log:
        try:
            process = subprocess.Popen(argv, cwd=root, env=env, stdin=subprocess.DEVNULL,
                                       stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            try:
                code = process.wait(timeout=timeout)
                entry.update(status='passed' if code == 0 else 'failed', exit_code=code)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait()
                entry.update(status='timeout', exit_code=process.returncode)
            except BaseException:
                if process.poll() is None:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    process.wait()
                raise
        except OSError as error:
            entry.update(status='unavailable', error=str(error), exit_code=None)
    entry['finished_utc'] = datetime.now(timezone.utc).isoformat()
    return entry


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--with-llm', action='store_true')
    parser.add_argument('--model', default='qwen3.5:0.8b')
    parser.add_argument('--output', type=Path, help='New log directory; required with --apply')
    args = parser.parse_args(argv)
    steps = plan(with_llm=args.with_llm, model=args.model)
    if not args.apply:
        for name, command, _ in steps:
            print(f'{name}: {shlex.join(command)}')
        print('Plan only. Use --apply --output NEW_DIRECTORY from your desktop terminal.')
        return 0
    if args.output is None:
        parser.error('--apply requires --output NEW_DIRECTORY')
    output = args.output.expanduser().resolve()
    try:
        output.mkdir(parents=True, exist_ok=False)
    except OSError as error:
        parser.error(str(error))
    report = {'schema': 1, 'steps': [], 'ready': False,
              'limits': 'Setup does not validate microphone recognition, independent research labels or a bootable ISO.'}
    def save():
        (output / 'setup.json').write_text(json.dumps(report, indent=2) + '\n')
    save()
    # Fail before partial provisioning when the package index cannot be resolved.
    dns = run_step('network', [sys.executable, '-c', "import socket; socket.getaddrinfo('pypi.org',443); print('PyPI DNS resolved')"], 10, output)
    report['steps'].append(dns)
    save()
    if dns['status'] != 'passed':
        print(f'Network unavailable; no setup steps ran. See {output / dns["log"]}', file=sys.stderr)
        return 1
    dependencies_ok = False
    for name, command, timeout in steps:
        if name == 'embedding_model' and not dependencies_ok:
            entry = {'name': name, 'status': 'blocked', 'reason': 'Dependency installation did not pass'}
        else:
            print(f'Running {name}…', flush=True)
            entry = run_step(name, command, timeout, output)
        report['steps'].append(entry)
        if name == 'dependencies':
            dependencies_ok = entry['status'] == 'passed'
        save()
        print(f'{name}: {entry["status"]}', flush=True)
        if name == 'python_environment' and entry['status'] != 'passed':
            print('Cannot prepare the environment; stopping before installs.', file=sys.stderr)
            return 1
    report['ready'] = all(step['status'] == 'passed' for step in report['steps'])
    save()
    print(f'Results: {output / "setup.json"}')
    print('Open Speech Note once to select its microphone and speech model. No recognition test was performed.')
    return 0 if report['ready'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
