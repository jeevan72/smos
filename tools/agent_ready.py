#!/usr/bin/env python3
"""Local agent readiness and portable configuration fragments (standard library only)."""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, ProxyHandler, build_opener


def local_endpoint(value: str) -> str:
    parsed = urlsplit(value)
    if (parsed.scheme != 'http' or parsed.hostname not in {'localhost', '127.0.0.1', '::1'}
            or parsed.username or parsed.password or parsed.path not in {'', '/'}
            or parsed.query or parsed.fragment):
        raise argparse.ArgumentTypeError('Use a loopback Ollama URL, e.g. http://127.0.0.1:11434 (no /v1).')
    try:
        parsed.port
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc
    return value.rstrip('/')


def request_json(base: str, route: str, payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    request = Request(base + route, data=data, headers={'Content-Type': 'application/json'})
    # Local model data must never pass through an HTTP proxy.
    with build_opener(ProxyHandler({})).open(request, timeout=8) as response:
        return json.load(response)


def doctor(base: str, model: str) -> dict:
    report = {'endpoint': base, 'model': model,
              'commands': {name: shutil.which(name) for name in ('ollama', 'openclaw', 'hermes', 'paperclip', 'node', 'docker')},
              'ready': False}
    try:
        tags = request_json(base, '/api/tags')
        names = [item['name'] for item in tags.get('models', [])]
        report['installed_models'] = names
        if model not in names and model + ':latest' not in names:
            report['error'] = f'Model missing. Run: ollama pull {model}'
            return report
        info = request_json(base, '/api/show', {'model': model})
        report['capabilities'] = info.get('capabilities', [])
        report['ready'] = 'tools' in report['capabilities']
        if not report['ready']:
            report['error'] = 'Selected model does not advertise tool support. Choose a tool-capable local model.'
        report['note'] = 'Readiness checks metadata only; run a real tool-call task in each agent before relying on it.'
    except (OSError, ValueError, KeyError, TypeError) as exc:
        report['error'] = f'Ollama check failed: {exc}. Install Ollama or start ollama serve.'
    return report


def fragments(base: str, model: str, mcp: Path) -> dict:
    return {
        'openclaw': {
            'models': {'providers': {'ollama': {'baseUrl': base, 'api': 'ollama',
                'apiKey': 'ollama-local', 'models': [{'id': model, 'name': model}]}}},
            'agents': {'defaults': {'model': {'primary': 'ollama/' + model}}}},
        # JSON is valid YAML; merge these keys into Hermes config.yaml.
        'hermes': {'model': {'provider': 'custom', 'default': model,
                            'base_url': base + '/v1', 'api_key': 'ollama'}},
        'mcp': {'mcpServers': {'simplemode-os': {'command': str(mcp), 'args': []}}},
        'openai': {'base_url': base + '/v1', 'api_key': 'ollama', 'model': model},
        'paperclip': {
            'instructions': 'Configure Hermes using the hermes fragment, then select the Hermes local adapter in Paperclip. Run adapter environment validation. This file is guidance, not a Paperclip import schema.',
            'runtime': shutil.which('hermes') or 'hermes',
            'provider': 'custom', 'base_url': base + '/v1', 'model': model,
            'alternative': 'Use the OpenClaw Gateway adapter for an already configured OpenClaw gateway; configure gateway authentication in Paperclip.'},
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--endpoint', type=local_endpoint, default='http://127.0.0.1:11434')
    parser.add_argument('--model', required=True, help='Exact locally installed Ollama model with tool support')
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('doctor', help='Check local Ollama and agent executables; JSON output')
    config = sub.add_parser('config', help='Print a configuration fragment; never changes agent settings')
    config.add_argument('target', choices=['openclaw', 'hermes', 'mcp', 'openai', 'paperclip'])
    config.add_argument('--mcp-command', type=Path, default=Path(shutil.which('simplemode-mcp') or Path(__file__).resolve().parents[1] / 'simplemode-mcp'))
    args = parser.parse_args(argv)
    if not args.model.strip() or args.model.startswith('-') or any(c.isspace() for c in args.model) or 'cloud' in args.model.lower():
        parser.error('Choose a non-cloud local model name without whitespace.')
    if args.command == 'doctor':
        report = doctor(args.endpoint, args.model)
        print(json.dumps(report, indent=2))
        return 0 if report['ready'] else 1
    print(json.dumps(fragments(args.endpoint, args.model, args.mcp_command.expanduser().resolve())[args.target], indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
