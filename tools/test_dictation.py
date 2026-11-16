"""Adapter contract tests; no microphone, models, or installed backends needed."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import wave

from tools import dictation as d


class DictationTests(unittest.TestCase):
    def test_immediate_gui_failure_is_reported(self):
        with patch.dict(os.environ, {'DISPLAY': ':0'}), patch.object(d, 'speech_note_command', return_value=['dsnote']), patch.object(d.subprocess, 'Popen') as popen:
            popen.return_value.wait.return_value = 3
            with self.assertRaisesRegex(d.DictationError, 'exited during startup'):
                d.launch()

    def test_running_gui_is_not_timed_out_or_killed(self):
        with patch.dict(os.environ, {'DISPLAY': ':0'}), patch.object(d, 'speech_note_command', return_value=['dsnote']), patch.object(d.subprocess, 'Popen') as popen:
            popen.return_value.wait.side_effect = subprocess.TimeoutExpired('dsnote', .3)
            d.launch()
            popen.return_value.kill.assert_not_called()

    def test_doctor_fails_when_no_backend_is_usable(self):
        with patch.object(d.shutil, 'which', return_value=None), patch.dict(os.environ, {}, clear=True), contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(d.main(['doctor', '--json']), 1)
            report = json.loads(output.getvalue())
            self.assertFalse(report['ready'])
            self.assertFalse(report['model_ready'])

    def test_doctor_does_not_treat_missing_model_as_transcription_ready(self):
        with patch.object(d.shutil, 'which', side_effect=lambda name: '/bin/whisper-cli' if name == 'whisper-cli' else None), contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(d.main(['doctor', '--model', '/nonexistent/smos-model.bin', '--json']), 1)
            self.assertFalse(json.loads(output.getvalue())['file_transcription_ready'])

    def test_headless_launch(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(d, 'speech_note_command') as command:
            with self.assertRaisesRegex(d.DictationError, 'No graphical desktop'):
                d.launch()
            command.assert_not_called()

    def test_native_preferred(self):
        with patch.object(d.shutil, 'which', side_effect=lambda n: '/bin/dsnote' if n == 'dsnote' else None):
            self.assertEqual(d.speech_note_command(), ['/bin/dsnote'])

    def test_installed_flatpak_fallback(self):
        with patch.object(d.shutil, 'which', side_effect=lambda n: '/bin/flatpak' if n == 'flatpak' else None), patch.object(d, 'run') as run:
            self.assertEqual(d.speech_note_command(), ['/bin/flatpak', 'run', 'net.mkiol.SpeechNote'])
            run.assert_called_once_with(['/bin/flatpak', 'info', 'net.mkiol.SpeechNote'], 10)

    def test_flatpak_runtime_without_app(self):
        with patch.object(d.shutil, 'which', side_effect=lambda n: '/bin/flatpak' if n == 'flatpak' else None), patch.object(d, 'run', side_effect=d.DictationError('not installed')):
            with self.assertRaisesRegex(d.DictationError, 'Speech Note is unavailable'):
                d.speech_note_command()

    def test_missing_backends(self):
        with patch.object(d.shutil, 'which', return_value=None):
            with self.assertRaisesRegex(d.DictationError, 'nerd-dictation is unavailable'):
                d.nerd('begin', 1)

    def test_wayland_rejected_without_starting(self):
        with patch.object(d.shutil, 'which', return_value='/bin/nerd-dictation'), patch.dict(os.environ, {'WAYLAND_DISPLAY': 'wayland-1'}, clear=True), patch.object(d.subprocess, 'run') as run:
            with self.assertRaisesRegex(d.DictationError, 'Wayland'):
                d.nerd('begin', 1)
            run.assert_not_called()

    def test_end_allowed_without_display(self):
        with patch.object(d.shutil, 'which', return_value='/bin/nerd-dictation'), patch.dict(os.environ, {}, clear=True), patch.object(d, 'run') as run:
            d.nerd('end', 2)
            run.assert_called_once_with(['/bin/nerd-dictation', 'end'], 2)

    def test_live_failure_reported(self):
        with patch.object(d.shutil, 'which', return_value='/bin/nerd-dictation'), patch.dict(os.environ, {'DISPLAY': ':0'}, clear=True), patch.object(d.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1)):
            with self.assertRaisesRegex(d.DictationError, 'Vosk model'):
                d.nerd('begin', 1)

    def test_process_errors(self):
        for error in (FileNotFoundError('gone'), subprocess.TimeoutExpired('whisper-cli', 1)):
            with self.subTest(error=error), patch.object(d.subprocess, 'run', side_effect=error):
                with self.assertRaises(d.DictationError):
                    d.run(['whisper-cli'], 1)
        with patch.object(d.subprocess, 'run', return_value=subprocess.CompletedProcess([], 3, '', 'bad model')):
            with self.assertRaisesRegex(d.DictationError, 'bad model'):
                d.run(['whisper-cli'])

    def test_transcription_contract(self):
        with tempfile.TemporaryDirectory() as directory:
            model = Path(directory) / 'local model.bin'
            model.write_bytes(b'mock model')
            audio = Path(directory) / 'recording.wav'
            with wave.open(str(audio), 'wb') as wav:
                wav.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
                wav.writeframes(b'\0\0' * 160)
            outputs = []
            def fake_run(command, timeout):
                self.assertEqual(command[:3], ['/bin/whisper-cpp', '-m', str(model)])
                self.assertEqual(timeout, 7)
                output = Path(command[command.index('-of') + 1] + '.txt')
                output.write_text(' hello world \n')
                outputs.append(output)
            with patch.object(d.shutil, 'which', side_effect=lambda n: '/bin/whisper-cpp' if n == 'whisper-cpp' else None), patch.object(d, 'run', side_effect=fake_run):
                self.assertEqual(d.transcribe(audio, model, 'auto', 7), 'hello world')
                self.assertFalse(outputs[0].exists())
                with patch.dict(os.environ, {'HOME': directory}):
                    self.assertEqual(d.transcribe(Path('~/recording.wav'), Path('~/local model.bin'), 'auto', 7), 'hello world')
            with patch.object(d.shutil, 'which', return_value='/bin/whisper-cli'), patch.object(d, 'run'):
                with self.assertRaisesRegex(d.DictationError, 'no readable transcript'):
                    d.transcribe(audio, model, 'auto', 7)
            with wave.open(str(audio), 'wb') as wav:
                wav.setparams((2, 2, 44100, 0, 'NONE', 'not compressed'))
                wav.writeframes(b'\0' * 16)
            with self.assertRaisesRegex(d.DictationError, '16000 Hz'):
                d.transcribe(audio, model, 'auto', 7)
            with self.assertRaisesRegex(d.DictationError, 'missing or empty'):
                d.transcribe(audio, Path(directory) / 'missing', 'auto', 7)

    def test_cli_failure_exit_status(self):
        with patch.object(d, 'launch', side_effect=d.DictationError('open app menu')), contextlib.redirect_stderr(io.StringIO()) as stderr:
            self.assertEqual(d.main(['launch']), 1)
            self.assertIn('open app menu', stderr.getvalue())


if __name__ == '__main__':
    unittest.main()
