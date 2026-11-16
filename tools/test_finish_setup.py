"""Provisioning must not run during planning or claim success after failure."""
import json
import os
from pathlib import Path
import sys

from tools import finish_setup as setup


def test_plan_has_no_side_effects(monkeypatch):
    monkeypatch.setattr(setup.subprocess, 'Popen', lambda *a, **kw: (_ for _ in ()).throw(AssertionError('No process in plan')))
    assert setup.main([]) == 0


def test_network_failure_prevents_partial_installs(tmp_path, monkeypatch):
    seen = []
    def run(name, *args, **kwargs):
        seen.append(name)
        return {'name': name, 'status': 'failed', 'log': name + '.log'}
    monkeypatch.setattr(setup, 'run_step', run)
    output = tmp_path / 'result'
    assert setup.main(['--apply', '--output', str(output)]) == 1
    assert seen == ['network']
    assert not json.loads((output / 'setup.json').read_text())['ready']


def test_dependency_failure_blocks_model_and_reports_failure(tmp_path, monkeypatch):
    seen = []
    def run(name, *args, **kwargs):
        seen.append(name)
        return {'name': name, 'status': 'failed' if name == 'dependencies' else 'passed'}
    monkeypatch.setattr(setup, 'run_step', run)
    output = tmp_path / 'result'
    assert setup.main(['--apply', '--output', str(output)]) == 1
    report = json.loads((output / 'setup.json').read_text())
    assert not report['ready']
    assert 'embedding_model' not in seen
    assert next(s for s in report['steps'] if s['name'] == 'embedding_model')['status'] == 'blocked'
    assert 'target_readiness' in seen


def test_failure_to_create_venv_stops_all_installs(tmp_path, monkeypatch):
    seen = []
    def run(name, *args, **kwargs):
        seen.append(name)
        return {'name': name, 'status': 'passed' if name == 'network' else 'failed'}
    monkeypatch.setattr(setup, 'run_step', run)
    assert setup.main(['--apply', '--output', str(tmp_path / 'result')]) == 1
    assert seen == ['network', 'python_environment']


def test_readiness_failure_cannot_be_hidden_by_successful_installs(tmp_path, monkeypatch):
    def run(name, *args, **kwargs):
        return {'name': name, 'status': 'failed' if name == 'target_readiness' else 'passed'}
    monkeypatch.setattr(setup, 'run_step', run)
    assert setup.main(['--apply', '--output', str(tmp_path / 'result')]) == 1


def test_command_deadline_kills_child(tmp_path):
    entry = setup.run_step('slow', [sys.executable, '-c', 'import time;time.sleep(20)'], .1, tmp_path)
    assert entry['status'] == 'timeout'
    assert entry['exit_code'] != 0


def test_explicit_provisioning_clears_offline_flags(tmp_path, monkeypatch):
    monkeypatch.setenv('HF_HUB_OFFLINE', '1')
    monkeypatch.setenv('TRANSFORMERS_OFFLINE', '1')
    entry = setup.run_step('flags', [sys.executable, '-c', "import os;print(os.getenv('HF_HUB_OFFLINE'));print(os.getenv('TRANSFORMERS_OFFLINE'))"], 3, tmp_path)
    assert entry['status'] == 'passed'
    assert (tmp_path / 'flags.log').read_text().splitlines() == ['None', 'None']


def test_optional_llm_requires_explicit_flag():
    assert not any(name == 'ollama_model' for name, _, _ in setup.plan())
    model_step = next(argv for name, argv, _ in setup.plan(with_llm=True) if name == 'ollama_model')
    assert model_step == ['ollama', 'pull', 'qwen3.5:0.8b']
