import importlib.util
from pathlib import Path
from unittest import TestCase
from unittest.mock import MagicMock, patch

spec = importlib.util.spec_from_file_location('simplemode_voice', Path(__file__).with_name('simplemode_voice.py'))
voice = importlib.util.module_from_spec(spec)
spec.loader.exec_module(voice)

class VoiceTests(TestCase):
    def test_toggle_sends_one_command_to_running_service(self):
        client = MagicMock()
        with patch.object(voice.sys, 'argv', ['simplemode-voice', 'toggle']), \
             patch.object(voice.socket, 'socket') as factory:
            factory.return_value.__enter__.return_value = client
            self.assertEqual(voice.main(), 0)
        client.connect.assert_called_once_with(str(voice.SOCKET))
        client.sendall.assert_called_once_with(b'toggle')

    def test_toggle_reports_unavailable_service(self):
        with patch.object(voice.sys, 'argv', ['simplemode-voice', 'toggle']), \
             patch.object(voice.socket, 'socket', side_effect=OSError('unavailable')):
            self.assertEqual(voice.main(), 1)

    def test_processing_ignores_another_toggle(self):
        app = voice.Voice.__new__(voice.Voice)
        app.state = 'processing'
        with patch.object(voice.subprocess, 'Popen') as launch:
            app.toggle()
        launch.assert_not_called()

    def test_pcm_snapshot_retains_only_recent_complete_samples(self):
        import tempfile
        import wave
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / 'audio.raw'
            out = Path(temp) / 'audio.wav'
            source.write_bytes(b'\x01\x00' * 20000 + b'\x7f')
            voice.Voice.snapshot_pcm(source, out, max_seconds=1)
            with wave.open(str(out), 'rb') as wav:
                self.assertEqual((wav.getnchannels(), wav.getframerate(), wav.getsampwidth()), (1, 16000, 2))
                self.assertEqual(wav.getnframes(), 16000)

    def test_preview_update_ignores_late_result(self):
        app = voice.Voice.__new__(voice.Voice)
        app.state = 'processing'
        app.preview_label = MagicMock()
        app.show_preview('late')
        app.preview_label.set_text.assert_not_called()
        app.state = 'recording'
        app.show_preview('hello')
        app.preview_label.set_text.assert_called_once_with('hello')
