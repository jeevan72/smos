#!/usr/bin/env python3
"""Offline dictation adapters; never install software or download models.

Upstreams: https://github.com/mkiol/dsnote
https://github.com/ggml-org/whisper.cpp
https://github.com/ideasman42/nerd-dictation

Usage from the repository root:
  python3 tools/dictation.py doctor
  python3 tools/dictation.py launch
  python3 tools/dictation.py transcribe recording.wav --model /path/to/ggml-base.bin
  python3 tools/dictation.py begin  # X11; stays attached for backend diagnostics
  python3 tools/dictation.py end    # run in another terminal to stop

Speech Note launch prefers native dsnote, then an already installed Flatpak.
Configure its microphone and model in its GUI and copy recognized text there.
File transcription prints only the transcript; it never types into another app.
Live nerd-dictation uses its existing upstream configuration and Vosk model.
Runtime failures are surfaced instead of switching engines during recording,
which could lose speech or duplicate typed text. No backend/model is installed.
Upstream command-line interfaces are documented at the URLs above; actual
recognition still requires a configured backend and model.
Run `python3 tools/dictation.py --help` for options.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import wave


class DictationError(RuntimeError):
    pass


def run(command: list[str], timeout: float = 120) -> subprocess.CompletedProcess:
    try:
        result = subprocess.run(command, capture_output=True, text=True,
                                errors="replace", timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise DictationError("Dictation timed out. Check the microphone/model and retry; "
                             "for long recordings increase --timeout.") from exc
    except OSError as exc:
        raise DictationError(f"Cannot start {command[0]}: {exc}. Check its executable permissions.") from exc
    if result.returncode:
        detail = (result.stderr or result.stdout).strip()[-2000:]
        raise DictationError(f"{Path(command[0]).name} failed ({result.returncode}): "
                             f"{detail or 'no diagnostic output'}. Check its model and audio settings.")
    return result


def speech_note_command() -> list[str]:
    native = shutil.which("dsnote")
    if native:
        return [native]
    flatpak = shutil.which("flatpak")
    if flatpak:
        try:
            run([flatpak, "info", "net.mkiol.SpeechNote"], 10)
        except DictationError:
            pass
        else:
            return [flatpak, "run", "net.mkiol.SpeechNote"]
    raise DictationError("Speech Note is unavailable. Open an existing Speech Note installation "
                         "or use transcribe with whisper-cli and a local model. "
                         "See https://github.com/mkiol/dsnote")


def launch() -> None:
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        raise DictationError("No graphical desktop is available. Run launch from your desktop "
                             "session, or use transcribe with a local WAV file and model.")
    command = speech_note_command()
    try:
        # A GUI is long-lived: do not block the caller or capture unbounded output.
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, start_new_session=True)
        try:
            code = process.wait(timeout=.3)
        except subprocess.TimeoutExpired:
            return  # The GUI remains running; no UI-thread wait is required.
        if code:
            raise DictationError(f"Speech Note exited during startup (code {code}). "
                                 "Check its desktop permissions and launch it from a terminal for diagnostics.")
    except OSError as exc:
        raise DictationError(f"Could not launch Speech Note: {exc}. Try opening it from the app menu.") from exc


def nerd(action: str, timeout: float) -> None:
    executable = shutil.which("nerd-dictation")
    if not executable:
        raise DictationError("nerd-dictation is unavailable. Use launch for Speech Note or "
                             "transcribe for a local WAV file. See https://github.com/ideasman42/nerd-dictation")
    if action == "begin" and (os.environ.get("XDG_SESSION_TYPE") == "wayland"
                               or os.environ.get("WAYLAND_DISPLAY")):
        raise DictationError("The default nerd-dictation typing adapter requires X11. "
                             "On Wayland use launch and copy text from Speech Note.")
    if action == "begin" and not os.environ.get("DISPLAY"):
        raise DictationError("No X11 display is available. Run begin in your desktop session "
                             "or use transcribe for a WAV file.")
    # begin runs until end is requested upstream; do not apply a transcription timeout.
    if action == "begin":
        try:
            result = subprocess.run([executable, "begin"], check=False)
            if result.returncode:
                raise DictationError(f"nerd-dictation failed ({result.returncode}). "
                                     "Check its microphone, Vosk model, and typing configuration; "
                                     "see the diagnostic output above.")
        except OSError as exc:
            raise DictationError(f"Cannot start nerd-dictation: {exc}") from exc
    else:
        run([executable, "end"], timeout)


def transcribe(audio: Path, model: Path, language: str, timeout: float) -> str:
    model = model.expanduser()
    audio = audio.expanduser()
    try:
        usable_model = model.is_file() and model.stat().st_size > 0
    except OSError as exc:
        raise DictationError(f"Cannot access model {model}: {exc}. Check file permissions.") from exc
    if not usable_model:
        raise DictationError(f"Local model is missing or empty: {model}. Supply --model with an "
                             "existing whisper.cpp GGML model; no model is downloaded automatically.")
    try:
        with wave.open(str(audio), "rb") as wav:
            if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getcomptype()) != (1, 2, 16000, "NONE"):
                raise DictationError("Audio must be mono 16-bit PCM WAV at 16000 Hz. "
                                     "Export your recording with those settings and retry.")
            if wav.getnframes() == 0:
                raise DictationError("The WAV recording is empty. Record speech and retry.")
    except (OSError, wave.Error, EOFError) as exc:
        raise DictationError(f"Cannot read WAV recording {audio}: {exc}. Supply a readable PCM WAV file.") from exc
    executable = shutil.which("whisper-cli") or shutil.which("whisper-cpp")
    if not executable:
        raise DictationError("whisper-cli (or whisper-cpp) is not on PATH. Point PATH at an existing "
                             "whisper.cpp build. See https://github.com/ggml-org/whisper.cpp")
    with tempfile.TemporaryDirectory(prefix="smos-dictation-") as directory:
        output = Path(directory) / "transcript"
        run([executable, "-m", str(model.resolve()), "-f", str(audio.resolve()),
             "-l", language, "-otxt", "-of", str(output)], timeout)
        try:
            transcript = output.with_suffix(".txt").read_text(encoding="utf-8").strip()
        except (OSError, UnicodeError) as exc:
            raise DictationError("whisper.cpp produced no readable transcript. Check that the "
                                 "executable supports -otxt and -of.") from exc
        if not transcript:
            raise DictationError("No speech was recognized. Check microphone level and recording language.")
        return transcript


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("doctor", "launch", "begin", "end", "transcribe"))
    parser.add_argument("audio", nargs="?", type=Path)
    parser.add_argument("--model", type=Path, default=os.environ.get("SMOS_WHISPER_MODEL"))
    parser.add_argument("--language", default="auto")
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--json", action="store_true", help="Machine-readable doctor results")
    args = parser.parse_args(argv)
    if not 0 < args.timeout < float("inf"):
        parser.error("--timeout must be finite and greater than zero")
    try:
        if args.action == "doctor":
            binaries = {name: shutil.which(name) for name in ("dsnote", "flatpak", "whisper-cli", "whisper-cpp", "nerd-dictation")}
            gui = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
            note = None
            note_error = None
            try:
                note = speech_note_command()
            except DictationError as exc:
                note_error = str(exc)
            model = args.model.expanduser() if args.model else None
            try:
                model_ready = bool(model and model.is_file() and model.stat().st_size)
            except OSError:
                model_ready = False
            x11 = bool(os.environ.get("DISPLAY")) and not (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("XDG_SESSION_TYPE", "").casefold() == "wayland")
            report = {"binaries": binaries, "speech_note": note, "speech_note_error": note_error,
                      "model": str(model) if model else None, "model_ready": model_ready,
                      "gui_launch_ready": bool(gui and note),
                      "file_transcription_ready": bool(model_ready and (binaries["whisper-cli"] or binaries["whisper-cpp"])),
                      "live_adapter_available": bool(x11 and binaries["nerd-dictation"]),
                      "limits": "Availability only; microphone, Vosk configuration and model compatibility require a real test."}
            report["ready"] = any(report[key] for key in ("gui_launch_ready", "file_transcription_ready", "live_adapter_available"))
            if args.json:
                print(json.dumps(report, indent=2))
            else:
                for name, executable in binaries.items():
                    print(f"{name}: {executable or 'not found'}")
                print("Speech Note: " + (" ".join(note) if note else str(note_error)))
                print("Model: " + str(model or 'set --model or SMOS_WHISPER_MODEL'))
                print("Readiness: " + ("adapter available; run a real recognition test" if report["ready"] else "no usable dictation adapter"))
                if not note:
                    print("Setup: install Speech Note from your Software app or run `flatpak install flathub net.mkiol.SpeechNote`, then select a microphone and download a local model in Speech Note.")
            return 0 if report["ready"] else 1
        elif args.action == "launch":
            launch()
        elif args.action in ("begin", "end"):
            nerd(args.action, args.timeout)
        else:
            if args.audio is None or args.model is None:
                parser.error("transcribe requires an audio path and --model (or SMOS_WHISPER_MODEL)")
            print(transcribe(args.audio, args.model, args.language, args.timeout))
    except DictationError as exc:
        print(f"Dictation: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
