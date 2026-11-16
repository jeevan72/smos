"""Target readiness contract tests; no hardware, desktop, or speech backend needed."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import validate_target as target


class ProbeTests(unittest.TestCase):
    def test_missing_executable_is_unavailable(self):
        result = target.run_probe(['/nonexistent/smos-probe'], 1)
        self.assertEqual(result['status'], 'unavailable')
        self.assertEqual(result['argv'], ['/nonexistent/smos-probe'])
        self.assertEqual(result['timeout_seconds'], 1)

    def test_nonzero_preserves_raw_evidence(self):
        argv = [sys.executable, '-c', "import sys;print('out');print('err',file=sys.stderr);sys.exit(7)"]
        result = target.run_probe(argv, 2)
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['returncode'], 7)
        self.assertEqual(result['stdout'], 'out\n')
        self.assertEqual(result['stderr'], 'err\n')
        self.assertEqual(result['argv'], argv)

    def test_timeout_keeps_partial_output(self):
        result = target.run_probe([sys.executable, '-u', '-c',
            "import time;print('started');time.sleep(30)"], .2)
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['reason'], 'timeout')
        self.assertIn('started', result['stdout'])
        self.assertLess(result['elapsed_seconds'], 2)

    def test_large_both_streams_do_not_deadlock(self):
        result = target.run_probe([sys.executable, '-c',
            "import os;os.write(1,b'x'*1000000);os.write(2,b'y'*1000000)"], 3)
        self.assertEqual(result['status'], 'ok')
        for name in ('stdout', 'stderr'):
            self.assertEqual(len(result[name]), target.LIMIT)
            self.assertTrue(result[name + '_truncated'])

    def test_missing_import_versus_broken_import(self):
        self.assertEqual(target.import_probe(['smos_nonexistent_dependency'], 2)['status'], 'unavailable')
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, 'broken.py').write_text("raise RuntimeError('broken dependency')")
            result = target.python_probe(f"import sys;sys.path.insert(0,{directory!r});import broken", 2)
        self.assertEqual(result['status'], 'failed')
        self.assertIn('broken dependency', result['stderr'])

    def test_python_probe_uses_same_interpreter(self):
        result = target.python_probe('import sys;print(sys.executable)', 2)
        self.assertEqual(result['argv'][0], sys.executable)
        self.assertEqual(result['stdout'].strip(), sys.executable)


class WerTests(unittest.TestCase):
    def test_repeated_word_alignment(self):
        result = target.word_errors('go go home now later', 'go home now later later')
        self.assertEqual(result['errors'], 2)
        self.assertEqual(result['deletions'], 1)
        self.assertEqual(result['insertions'], 1)
        self.assertEqual(result['substitutions'], 0)
        self.assertEqual(result['wer'], .4)

    def test_repeated_word_deletion(self):
        result = target.word_errors('a b a b a', 'a b a')
        self.assertEqual(result['errors'], 2)
        self.assertEqual(result['deletions'], 2)

    def test_casefold_empty_hypothesis_and_insertions(self):
        self.assertEqual(target.word_errors('HELLO there', 'hello THERE')['wer'], 0)
        self.assertEqual(target.word_errors('one two', '')['deletions'], 2)
        self.assertEqual(target.word_errors('one', 'one two three')['wer'], 2)
        with self.assertRaises(ValueError):
            target.word_errors('  ', 'hello')


class CliTests(unittest.TestCase):
    def test_partial_inputs_and_invalid_timeouts(self):
        for argv in (['--audio', 'x.wav'], ['--timeout', 'nan'], ['--timeout', '0'],
                     ['--speech-timeout', 'inf']):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
                target.main(argv)
            self.assertEqual(raised.exception.code, 2)

    def test_required_failure_exit_and_json(self):
        with patch.object(target, 'collect', return_value={'ready': False, 'missing_required': ['gui']}):
            with contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(target.main([]), 1)
            self.assertEqual(json.loads(output.getvalue())['missing_required'], ['gui'])

    def test_required_selection_and_omitted_speech(self):
        args = type('Args', (), dict(timeout=2, audio=None, require=['gui']))()
        with patch.object(target, 'python_probe', return_value={'status': 'ok', 'stdout': '{}\n'}), \
             patch.object(target, 'import_probe', return_value={'status': 'unavailable'}), \
             patch.object(target.shutil, 'which', return_value=None):
            report = target.collect(args)
        self.assertTrue(report['ready'])
        self.assertEqual(report['probes']['speech']['status'], 'unavailable')
        args.require = ['native']
        with patch.object(target, 'python_probe', return_value={'status': 'ok', 'stdout': '{}\n'}), \
             patch.object(target, 'import_probe', return_value={'status': 'unavailable'}), \
             patch.object(target.shutil, 'which', return_value=None):
            self.assertEqual(target.collect(args)['missing_required'], ['native'])

    def test_speech_uses_existing_adapter_and_records_rtf(self):
        # A fake adapter avoids inference but exercises the real child process,
        # WAV duration, reference reading, alignment, and RTF JSON path.
        import wave
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tools = root / 'tools'
            tools.mkdir()
            (tools / 'dictation.py').write_text('def transcribe(audio, model, language, timeout):\n return "go home"\n')
            (tools / 'validate_target.py').write_text(Path(target.__file__).read_text())
            audio = root / 'sample.wav'
            with wave.open(str(audio), 'wb') as wav:
                wav.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
                wav.writeframes(b'\0\0' * 16000)
            reference = root / 'reference.txt'
            reference.write_text('go go home')
            args = type('Args', (), dict(audio=audio, model=root / 'model',
                reference=reference, language='en', speech_timeout=2))()
            with patch.object(target, 'ROOT', root):
                # run_probe's cwd default is bound at definition; select the
                # sandbox explicitly while retaining the production subprocess.
                original = target.run_probe
                with patch.object(target, 'run_probe', side_effect=lambda argv, timeout: original(argv, timeout, cwd=root)):
                    result = target.speech_probe(args)
            self.assertEqual(result['status'], 'ok', result)
            measured = result['measurement']
            self.assertAlmostEqual(measured['wer'], 1 / 3)
            self.assertEqual(measured['audio_seconds'], 1)
            self.assertGreaterEqual(measured['rtf'], 0)


if __name__ == '__main__':
    unittest.main()
