#!/usr/bin/python3
"""SimpleMode Voice: local English dictation for Wayland/Hyprland.

The recording/processing indicator and focus-safe output approach were informed
by Handy (MIT, Copyright 2025 CJ Pais): https://github.com/cjpais/Handy.
"""
import os
import fcntl
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import wave
from pathlib import Path

import gi
gi.require_version('Gtk', '3.0')
gi.require_version('GtkLayerShell', '0.1')
from gi.repository import Gtk, GtkLayerShell, GLib

try:
    gi.require_version('AyatanaAppIndicator3', '0.1')
    from gi.repository import AyatanaAppIndicator3 as AppIndicator
except (ImportError, ValueError):
    AppIndicator = None

ROOT = Path(os.environ.get('XDG_DATA_HOME', Path.home() / '.local/share')) / 'simplemode-voice'
SOCKET = Path(os.environ.get('XDG_RUNTIME_DIR', '/tmp')) / f'simplemode-voice-{os.getuid()}.sock'
MODEL = ROOT / 'ggml-base.en-q8_0.bin'
ENGINE = ROOT / 'whisper-cli'

class Voice:
    def __init__(self, server):
        self.server = server
        self.state = 'idle'
        self.recorder = None
        self.audio = None
        self.preview_stop = threading.Event()
        self.preview_process = None
        self.preview_lock = threading.Lock()
        self.indicator = None
        self.tray_action = None
        self.setup_tray()
        self.window = Gtk.Window(title='SimpleMode Voice')
        self.window.set_wmclass('simplemode-voice', 'simplemode-voice')
        self.window.set_default_size(330, 100)
        self.window.set_keep_above(True)
        self.window.set_accept_focus(False)
        self.layer_supported = bool(GtkLayerShell.is_supported())
        if self.layer_supported:
            self.configure_layer()
        self.button = Gtk.Button(label='🎙  Ready · Alt+Space')
        self.button.connect('clicked', lambda _: self.toggle())
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        content.set_border_width(10)
        content.pack_start(self.button, False, False, 0)
        self.preview_label = Gtk.Label(label='Your speech appears here while listening.')
        self.preview_label.set_line_wrap(True)
        self.preview_label.set_max_width_chars(45)
        self.preview_label.set_xalign(0)
        preview_scroll = Gtk.ScrolledWindow()
        preview_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        preview_scroll.set_min_content_height(54)
        preview_scroll.set_max_content_height(150)
        preview_scroll.add(self.preview_label)
        content.pack_start(preview_scroll, True, True, 0)
        self.window.add(content)
        self.window.connect('destroy', self.close)
        self.window.show_all()
        GLib.timeout_add(100, self.poll)

    def configure_layer(self):
        GtkLayerShell.init_for_window(self.window)
        GtkLayerShell.set_layer(self.window, GtkLayerShell.Layer.TOP)
        GtkLayerShell.set_anchor(self.window, GtkLayerShell.Edge.TOP, True)
        GtkLayerShell.set_anchor(self.window, GtkLayerShell.Edge.RIGHT, True)
        GtkLayerShell.set_margin(self.window, GtkLayerShell.Edge.TOP, 16)
        GtkLayerShell.set_margin(self.window, GtkLayerShell.Edge.RIGHT, 20)
        GtkLayerShell.set_keyboard_mode(self.window, GtkLayerShell.KeyboardMode.NONE)

    def setup_tray(self):
        if AppIndicator is None:
            return
        self.indicator = AppIndicator.Indicator.new(
            'simplemode-voice', 'audio-input-microphone-symbolic',
            AppIndicator.IndicatorCategory.APPLICATION_STATUS)
        self.indicator.set_title('SimpleMode Voice · Ready')
        self.indicator.set_status(AppIndicator.IndicatorStatus.ACTIVE)
        menu = Gtk.Menu()
        self.tray_action = Gtk.MenuItem(label='Start dictation (Alt+Space)')
        self.tray_action.connect('activate', lambda _: self.toggle())
        menu.append(self.tray_action)
        quit_item = Gtk.MenuItem(label='Quit SimpleMode Voice')
        quit_item.connect('activate', lambda _: self.window.destroy())
        menu.append(quit_item)
        menu.show_all()
        self.indicator.set_menu(menu)

    def display(self, state, text):
        self.state = state
        self.button.set_label(text)
        if self.indicator:
            icons = {'idle': 'audio-input-microphone-symbolic',
                     'recording': 'media-record-symbolic',
                     'processing': 'system-run-symbolic',
                     'error': 'dialog-warning-symbolic'}
            titles = {'idle': 'Ready', 'recording': 'Listening',
                      'processing': 'Transcribing', 'error': 'Error'}
            self.indicator.set_icon_full(icons.get(state, icons['idle']), titles.get(state, state))
            self.indicator.set_title('SimpleMode Voice · ' + titles.get(state, state))
            self.tray_action.set_label('Stop recording (Alt+Space)' if state == 'recording' else 'Start dictation (Alt+Space)')
            self.tray_action.set_sensitive(state != 'processing')
        self.button.set_tooltip_text('Click or press Alt+Space to start or stop dictation')
        return False

    def poll(self):
        try:
            while True:
                client, _ = self.server.accept()
                with client:
                    command = client.recv(64)
                    if command == b'status':
                        client.sendall(self.state.encode())
                if command == b'toggle':
                    self.toggle()
        except BlockingIOError:
            pass
        return True

    def toggle(self):
        if self.state == 'idle' or self.state == 'error':
            if not ENGINE.is_file() or not MODEL.is_file() or not shutil.which('pw-record'):
                self.display('error', '⚠ Voice setup missing')
                return
            fd, path = tempfile.mkstemp(prefix='simplemode-voice-', suffix='.raw')
            os.close(fd)
            self.audio = Path(path)
            try:
                self.recorder = subprocess.Popen(['pw-record', '--raw', '--rate', '16000', '--channels', '1', '--format', 's16', str(self.audio)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            except OSError:
                self.audio.unlink(missing_ok=True)
                self.display('error', '⚠ Microphone unavailable')
                return
            self.preview_stop.clear()
            self.preview_label.set_text('Listening…')
            self.display('recording', '●  Listening · Alt+Space')
            threading.Thread(target=self.preview, args=(self.audio,), daemon=True).start()
        elif self.state == 'recording':
            self.preview_stop.set()
            with self.preview_lock:
                if self.preview_process and self.preview_process.poll() is None:
                    self.preview_process.terminate()
            self.display('processing', '◌  Transcribing…')
            recorder, audio = self.recorder, self.audio
            threading.Thread(target=self.transcribe, args=(recorder, audio), daemon=True).start()

    @staticmethod
    def snapshot_pcm(audio, output, max_seconds=None):
        with audio.open('rb') as source:
            if max_seconds is not None:
                start = max(0, source.seek(0, os.SEEK_END) - max_seconds * 32000)
                source.seek(start - start % 2)
            pcm = source.read()
        pcm = pcm[:len(pcm) - len(pcm) % 2]
        if not pcm:
            raise RuntimeError('No microphone audio')
        with wave.open(str(output), 'wb') as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(16000)
            wav.writeframes(pcm)

    def preview(self, audio):
        # A bounded, recent snapshot gives a rolling preview; the final pass
        # transcribes the full recording. No microphone data leaves the device.
        while not self.preview_stop.wait(4):
            try:
                with tempfile.TemporaryDirectory(prefix='simplemode-preview-') as temp:
                    wav = Path(temp) / 'preview.wav'
                    self.snapshot_pcm(audio, wav, max_seconds=12)
                    prefix = Path(temp) / 'preview'
                    with self.preview_lock:
                        if self.preview_stop.is_set():
                            return
                        proc = subprocess.Popen([str(ENGINE), '-m', str(MODEL), '-f', str(wav), '-l', 'en', '-otxt', '-of', str(prefix), '-nt', '-t', '2'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                        self.preview_process = proc
                    try:
                        code = proc.wait(timeout=60)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
                        continue
                    finally:
                        with self.preview_lock:
                            if self.preview_process is proc:
                                self.preview_process = None
                    if code == 0 and not self.preview_stop.is_set():
                        text = prefix.with_suffix('.txt').read_text(encoding='utf-8').strip()
                        if text:
                            GLib.idle_add(self.show_preview, text)
            except (OSError, RuntimeError, UnicodeError):
                continue

    def show_preview(self, text):
        if self.state == 'recording':
            self.preview_label.set_text(text)
        return False

    def transcribe(self, recorder, audio):
        try:
            if recorder.poll() is None:
                recorder.send_signal(signal.SIGINT)
            recorder.wait(timeout=5)
            with tempfile.TemporaryDirectory(prefix='simplemode-transcript-') as temp:
                wav = Path(temp) / 'recording.wav'
                self.snapshot_pcm(audio, wav)
                prefix = Path(temp) / 'result'
                result = subprocess.run([str(ENGINE), '-m', str(MODEL), '-f', str(wav), '-l', 'en', '-otxt', '-of', str(prefix), '-nt'], capture_output=True, timeout=180)
                if result.returncode:
                    raise RuntimeError('Transcription failed')
                text = prefix.with_suffix('.txt').read_text(encoding='utf-8').strip()
                if not text:
                    GLib.idle_add(self.display, 'idle', '🎙  No speech heard')
                    return
                GLib.idle_add(self.preview_label.set_text, text)
                subprocess.run(['wl-copy', '--', text], check=True, timeout=5)
                if self.layer_supported:
                    subprocess.run(['wtype', '-M', 'ctrl', '-k', 'v', '-m', 'ctrl'], check=True, timeout=5)
                    GLib.idle_add(self.display, 'idle', '🎙  Ready · Alt+Space')
                else:
                    subprocess.run(['notify-send', 'SimpleMode Voice', 'Text copied. Press Ctrl+V to paste.'], check=False, timeout=5)
                    GLib.idle_add(self.display, 'idle', '🎙  Copied · Ctrl+V')
        except (OSError, subprocess.SubprocessError, RuntimeError, UnicodeError):
            GLib.idle_add(self.display, 'error', '⚠ Dictation failed')
        finally:
            audio.unlink(missing_ok=True)

    def close(self, *_):
        self.preview_stop.set()
        with self.preview_lock:
            if self.preview_process and self.preview_process.poll() is None:
                self.preview_process.terminate()
        if self.recorder and self.recorder.poll() is None:
            self.recorder.terminate()
        self.server.close()
        SOCKET.unlink(missing_ok=True)
        Gtk.main_quit()


def main():
    command = sys.argv[1] if len(sys.argv) > 1 else 'show'
    if command in ('toggle', 'status'):
        try:
            with socket.socket(socket.AF_UNIX) as client:
                client.connect(str(SOCKET))
                client.sendall(command.encode())
                if command == 'status':
                    print(client.recv(128).decode())
            return 0
        except OSError:
            print('SimpleMode Voice is not running. Open it from the application menu.', file=sys.stderr)
            return 1
    lock = open(str(SOCKET) + '.lock', 'w')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print('SimpleMode Voice is already running.', file=sys.stderr)
        return 1
    SOCKET.unlink(missing_ok=True)
    server = socket.socket(socket.AF_UNIX)
    server.bind(str(SOCKET))
    os.chmod(SOCKET, 0o600)
    server.listen(5)
    server.setblocking(False)
    Voice(server)
    Gtk.main()
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
