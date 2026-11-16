#!/usr/bin/env python3
"""Read-only target observations, not hardware certification.

Run with the installed checkout's venv/bin/python. No interpreter substitution,
installs, model downloads, GUI changes, or recording. Import readiness does not
establish inference quality, GPU acceleration, or desktop usability. Exit 1 if a
required probe is unavailable/failed, 2 for invalid input. JSON goes to stdout or
--output. Example: venv/bin/python tools/validate_target.py --require gui
"""
from __future__ import annotations

import argparse
import importlib.machinery
import json
import math
import os
from pathlib import Path
import platform
import selectors
import shutil
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
LIMIT = 8192
NAMES = ('cpu', 'memory', 'boot', 'gpu_nvidia', 'gpu_amd', 'gpu_gl', 'gui',
         'mcp', 'hybrid', 'ollama', 'native', 'speech')


def run_probe(argv, timeout, *, cwd=ROOT):
    """Drain both pipes with bounded retained evidence and kill descendants on timeout."""
    start = time.monotonic()
    result = dict(argv=list(map(str, argv)), timeout_seconds=timeout,
                  status='failed', stdout='', stderr='', returncode=None,
                  stdout_truncated=False, stderr_truncated=False)
    buffers = {'stdout': bytearray(), 'stderr': bytearray()}
    try:
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', HF_HUB_OFFLINE='1',
                   TRANSFORMERS_OFFLINE='1', SIMPLEMODE_RETRIEVAL='lexical')
        proc = subprocess.Popen(result['argv'], cwd=cwd, env=env,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, start_new_session=True)
    except FileNotFoundError as exc:
        result.update(status='unavailable', reason=str(exc))
    except OSError as exc:
        result['reason'] = str(exc)
    else:
        with selectors.DefaultSelector() as selector:
            for name in buffers:
                selector.register(getattr(proc, name), selectors.EVENT_READ, name)
            timed_out = False
            try:
                while selector.get_map() or proc.poll() is None:
                    remaining = timeout - (time.monotonic() - start)
                    if remaining <= 0:
                        timed_out = True
                        break
                    for key, _ in selector.select(min(remaining, .1)):
                        chunk = os.read(key.fileobj.fileno(), 65536)
                        if not chunk:
                            selector.unregister(key.fileobj)
                            continue
                        name = key.data
                        room = LIMIT - len(buffers[name])
                        buffers[name].extend(chunk[:room])
                        if len(chunk) > room:
                            result[name + '_truncated'] = True
            finally:
                if timed_out or proc.poll() is None:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                proc.wait()
                proc.stdout.close()
                proc.stderr.close()
            result['returncode'] = proc.returncode
            result['status'] = ('failed' if timed_out else
                                'ok' if proc.returncode == 0 else
                                'unavailable' if proc.returncode == 3 else 'failed')
            if timed_out:
                result['reason'] = 'timeout'
    for name, data in buffers.items():
        result[name] = data.decode('utf-8', errors='replace')
    result['elapsed_seconds'] = round(time.monotonic() - start, 6)
    return result


def python_probe(code, timeout):
    return run_probe([sys.executable, '-B', '-c', code], timeout)


def import_probe(modules, timeout):
    return python_probe(
        'import importlib,sys\n'
        f'for name in {modules!r}:\n'
        ' try:\n'
        '  module=importlib.import_module(name)\n'
        '  print(name, getattr(module,"__file__",None), flush=True)\n'
        ' except ModuleNotFoundError as exc:\n'
        '  print(str(exc),file=sys.stderr);sys.exit(3)\n', timeout)


def word_errors(reference, hypothesis):
    """Casefolded whitespace tokens, punctuation retained; minimum edit alignment.

    Return separate S/D/I counts; repeated words require sequence alignment.
    Empty references are invalid because WER has no defined denominator.
    """
    ref, hyp = reference.casefold().split(), hypothesis.casefold().split()
    if not ref:
        raise ValueError('reference must contain at least one word')
    # Each cell stores (distance, substitutions, deletions, insertions).
    previous = [(j, 0, 0, j) for j in range(len(hyp) + 1)]
    for i, word in enumerate(ref, 1):
        current = [(i, 0, i, 0)]
        for j, other in enumerate(hyp, 1):
            if word == other:
                current.append(previous[j - 1])
            else:
                d, s, delete, insert = previous[j - 1]
                substitution = (d + 1, s + 1, delete, insert)
                d, s, delete, insert = previous[j]
                deletion = (d + 1, s, delete + 1, insert)
                d, s, delete, insert = current[j - 1]
                insertion = (d + 1, s, delete, insert + 1)
                current.append(min((substitution, deletion, insertion), key=lambda x: x[0]))
        previous = current
    errors, substitutions, deletions, insertions = previous[-1]
    return dict(wer=errors / len(ref), errors=errors, substitutions=substitutions,
                deletions=deletions, insertions=insertions, reference_words=len(ref),
                normalization='casefold and whitespace split; punctuation retained')


def speech_probe(args):
    if args.audio is None:
        return dict(status='unavailable', reason='not measured: explicit audio, model and reference required')
    # The subprocess calls the existing adapter, intercepting its runner solely to
    # retain bounded exact backend argv/raw evidence. No alternate speech engine.
    code = '''import json,sys,time,wave
from pathlib import Path
sys.path.insert(0, str(Path.cwd() / 'tools'))
import dictation
import validate_target as v
audio,model,reference,language,timeout=sys.argv[1:]
timeout=float(timeout)
try:
 with wave.open(audio,'rb') as wav:
  duration=wav.getnframes()/wav.getframerate()
 if duration <= 0: raise ValueError('empty audio')
 ref=Path(reference).read_text(encoding='utf-8')
 v.word_errors(ref,'')
 evidence=[]
 def runner(argv, timeout=120):
  result=v.run_probe(argv,timeout)
  evidence.append(result)
  if result['status']!='ok': raise dictation.DictationError(result.get('reason',result['stderr']))
  return result
 dictation.run=runner
 start=time.monotonic()
 try:
  transcript=dictation.transcribe(Path(audio),Path(model),language,timeout)
 except Exception:
  print(json.dumps({'backend_evidence':evidence}),flush=True)
  raise
 elapsed=time.monotonic()-start
 print(json.dumps(dict(v.word_errors(ref,transcript), audio_seconds=duration,
   transcription_seconds=elapsed,rtf=elapsed/duration,backend_evidence=evidence)),flush=True)
except Exception as exc:
 print(str(exc),file=sys.stderr);sys.exit(1)
'''
    result = run_probe([sys.executable, '-B', '-c', code, str(args.audio.resolve()),
                        str(args.model.resolve()), str(args.reference.resolve()),
                        args.language, str(args.speech_timeout)], args.speech_timeout + 5)
    if result['status'] == 'ok':
        try:
            result['measurement'] = json.loads(result['stdout'])
        except ValueError:
            result.update(status='failed', reason='invalid or truncated speech measurement')
    return result


def collect(args):
    probes = {}
    probes['cpu'] = python_probe(
        "import json,os,platform;from pathlib import Path;"
        "print(json.dumps(dict(machine=platform.machine(),platform=platform.platform(),"
        "logical_cpus=os.cpu_count())));"
        "print(Path('/proc/cpuinfo').read_text()[:6000])", args.timeout)
    probes['memory'] = python_probe(
        "from pathlib import Path;print(Path('/proc/meminfo').read_text())", args.timeout)
    for name, argv in (
        ('boot', ['systemd-analyze', 'time']),
        ('gpu_nvidia', ['nvidia-smi', '--query-gpu=name,driver_version,memory.total,memory.used,utilization.gpu', '--format=csv']),
        ('gpu_amd', ['rocm-smi', '--showproductname', '--showmeminfo', 'vram']),
        ('gpu_gl', ['glxinfo', '-B']),
    ):
        executable = shutil.which(argv[0])
        if executable:
            probes[name] = run_probe([executable, *argv[1:]], args.timeout)
            if name == 'boot' and probes[name]['status'] == 'failed' and any(
                token in probes[name]['stderr'].lower() for token in
                ('not been booted', 'bootup is not yet finished', 'failed to connect', 'not supported')):
                probes[name].update(status='unavailable', reason='boot timing unavailable in this session')
        else:
            probes[name] = dict(status='unavailable', reason='executable not installed',
                                argv=argv, timeout_seconds=args.timeout)
    probes['gui'] = python_probe('''import sys
try:
 import gi
 gi.require_version('Gtk','4.0')
 gi.require_version('Gdk','4.0')
 from gi.repository import Gdk,Gtk
except (ImportError,ValueError) as exc:
 print(str(exc),file=sys.stderr);sys.exit(3)
Gtk.init()
display=Gdk.Display.get_default()
if display is None:
 print('Cannot connect to GUI display',file=sys.stderr);sys.exit(3)
print(display.get_name())
display.close()
''', args.timeout)
    probes['mcp'] = import_probe(['mcp', 'assistant.mcp_server'], args.timeout)
    probes['hybrid'] = import_probe(['assistant.hybrid_rag', 'haystack',
        'haystack.document_stores.in_memory', 'haystack.components.retrievers.in_memory',
        'fastembed', 'onnxruntime'], args.timeout)
    probes['native'] = import_probe(['assistant.smos_rag_native'], args.timeout)
    probes['native']['extension_files'] = [str(p) for p in (ROOT / 'assistant').glob('smos_rag_native*')
        if any(p.name.endswith(suffix) for suffix in importlib.machinery.EXTENSION_SUFFIXES)]
    probes['ollama'] = python_probe('''import socket,sys
try:
 with socket.create_connection(('127.0.0.1',11434),timeout=2) as sock:
  sock.settimeout(2)
  sock.sendall(b'GET /api/version HTTP/1.0\\r\\nHost: localhost\\r\\n\\r\\n')
  data=bytearray()
  while len(data)<8192:
   chunk=sock.recv(min(4096,8192-len(data)))
   if not chunk: break
   data.extend(chunk)
  print(data.decode('utf-8',errors='replace'))
  import json
  headers,body=bytes(data).split(b'\\r\\n\\r\\n',1)
  if b' 200 ' not in headers.splitlines()[0] or not json.loads(body).get('version'):
   raise ValueError('Unexpected Ollama version response')
except (ConnectionRefusedError,FileNotFoundError,PermissionError) as exc:
 print(str(exc),file=sys.stderr);sys.exit(3)
''', args.timeout)
    for name in ('cpu', 'memory'):
        if probes[name]['status'] == 'ok':
            raw = probes[name]['stdout']
            if name == 'cpu':
                probes[name]['measurement'] = json.loads(raw.splitlines()[0])
            else:
                probes[name]['measurement'] = {
                    line.split(':', 1)[0] + '_bytes': int(line.split()[1]) * 1024
                    for line in raw.splitlines() if line.startswith(('MemTotal:', 'MemAvailable:', 'SwapTotal:', 'SwapFree:'))}
    probes['speech'] = speech_probe(args)
    missing = [name for name in args.require if probes[name]['status'] != 'ok']
    return dict(schema_version=1, observed_at=datetime.now(timezone.utc).isoformat(),
                interpreter=sys.executable, python_version=platform.python_version(),
                prefix=sys.prefix, checkout=str(ROOT), required=args.require,
                missing_required=missing, ready=not missing, probes=probes,
                limitations=['Import success is not end-to-end feature validation.',
                    'GPU tool output does not establish model acceleration.',
                    'GUI connection does not establish interactive usability.',
                    'Speech is measured only with explicit local files; no recording.'])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--require', action='append', choices=NAMES, default=None)
    parser.add_argument('--timeout', type=float, default=10)
    parser.add_argument('--speech-timeout', type=float, default=120)
    for name in ('audio', 'model', 'reference'):
        parser.add_argument('--' + name, type=Path)
    parser.add_argument('--language', default='auto')
    args = parser.parse_args(argv)
    for value in (args.timeout, args.speech_timeout):
        if not math.isfinite(value) or value <= 0:
            parser.error('timeouts must be finite and positive')
    if any((args.audio, args.model, args.reference)) and not all((args.audio, args.model, args.reference)):
        parser.error('speech evaluation requires --audio, --model and --reference together')
    args.require = args.require if args.require is not None else ['cpu', 'memory', 'gui', 'mcp', 'hybrid', 'ollama', 'native']
    report = collect(args)
    payload = json.dumps(report, indent=2, allow_nan=False) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload, encoding='utf-8')
    else:
        print(payload, end='')
    return 0 if report['ready'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
