"""Offline tests: cursor repair rollback and RL data/reward contracts."""
import importlib.util
from pathlib import Path
import subprocess

import pytest


def load(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mouse = load('fix_mouse')
rl = load('train_local_rl')


def test_cursor_repair_and_restore_preserve_original(tmp_path, monkeypatch):
    config = tmp_path / 'hyprland.conf'
    original = 'input {\n sensitivity = 0\n}\n'
    config.write_text(original)
    state = tmp_path / 'state/mouse.json'
    current = [0]
    monkeypatch.setattr(mouse, 'cursor_mode', lambda: current[0])
    def run(*args):
        current[0] = 1 if args[-1] == 'true' else int(args[-1])
    monkeypatch.setattr(mouse, 'hypr', run)
    mouse.apply(config, state)
    assert current[0] == 1 and state.exists()
    assert 'no_hardware_cursors = true' in config.read_text()
    mouse.restore(state)
    assert current[0] == 0 and config.read_text() == original and not state.exists()


def test_cursor_permission_failure_never_edits_config(tmp_path, monkeypatch):
    config, state = tmp_path / 'hyprland.conf', tmp_path / 'backup.json'
    config.write_text('original')
    def denied():
        raise PermissionError('IPC blocked')
    monkeypatch.setattr(mouse, 'cursor_mode', denied)
    with pytest.raises(PermissionError):
        mouse.apply(config, state)
    assert config.read_text() == 'original' and not state.exists()


def test_cursor_failure_rolls_back_file_and_live_mode(tmp_path, monkeypatch):
    config, state = tmp_path / 'hyprland.conf', tmp_path / 'backup.json'
    config.write_text('original')
    calls = []
    monkeypatch.setattr(mouse, 'cursor_mode', lambda: 0)
    def run(*args):
        calls.append(args)
        if args[-1] == 'true':
            raise subprocess.CalledProcessError(1, args)
    monkeypatch.setattr(mouse, 'hypr', run)
    with pytest.raises(subprocess.CalledProcessError):
        mouse.apply(config, state)
    assert config.read_text() == 'original' and not state.exists()
    assert calls[-1][-1] == '0'


def test_restore_refuses_to_overwrite_later_edits(tmp_path, monkeypatch):
    config, state = tmp_path / 'hyprland.conf', tmp_path / 'backup.json'
    config.write_text('original')
    monkeypatch.setattr(mouse, 'cursor_mode', lambda: 1)
    monkeypatch.setattr(mouse, 'hypr', lambda *a: '')
    mouse.apply(config, state)
    config.write_text(config.read_text() + '# user edit\n')
    with pytest.raises(ValueError, match='changed'):
        mouse.restore(state)
    assert '# user edit' in config.read_text() and state.exists()


def test_reward_rejects_extra_commands_or_partial_matching():
    assert rl.exact_reward('free -m\n', ['free -m']) == 1
    for answer in ('free -h', 'free -m; reboot', 'Use free -m', '```sh\nfree -m\n```'):
        assert rl.exact_reward(answer, ['free -m']) == 0
    assert rl.advantages([1., 0., 1., 0.]) == [.5, -.5, .5, -.5]
    assert rl.advantages([0., 0.]) == [0., 0.]


def test_seed_corpora_are_disjoint():
    root = Path(__file__).resolve().parents[1] / 'training'
    train = rl.load_tasks(root / 'seed_train.jsonl')
    heldout = rl.load_tasks(root / 'seed_heldout.jsonl')
    rl.ensure_disjoint(train, heldout)
    with pytest.raises(ValueError, match='overlap'):
        rl.ensure_disjoint(train, train)


def test_missing_training_packages_fail_clearly(monkeypatch):
    monkeypatch.setattr(rl.importlib.util, 'find_spec', lambda _: None)
    with pytest.raises(RuntimeError, match='torch, transformers, peft'):
        rl.dependencies()


def test_bandit_updates_can_improve_validation_ranking():
    trainer = load('train_rag_policy')
    from assistant.rag import RagChunk
    from assistant.rag_policy import RagPolicy
    wrong = RagChunk('printer', Path('printer.md'), 'scan printed paper', .8)
    right = RagChunk('ocr', Path('ocr.md'), 'extract image text', .6)
    train = [({'query': 'optical text', 'relevant': ['ocr.md']}, (wrong, right))]
    dev = [({'query': 'optical', 'relevant': ['ocr.md']}, (wrong, right))]
    assert trainer.evaluate(dev)['top1_accuracy'] == 0
    weights, stats = trainer.learn(train, dev, epochs=200)
    assert stats['policy_updates'] == 200
    assert trainer.evaluate(dev, RagPolicy(weights))['top1_accuracy'] == 1
