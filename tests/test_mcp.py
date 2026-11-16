"""MCP startup errors and real newline-delimited JSON-RPC over stdio.

Run with python -m unittest discover -s tests -p test_mcp.py -v.
Protocol tests require the supported SDK; no mock protocol implementation.
"""
import importlib.util
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'assistant/mcp_server.py'
SDK_AVAILABLE = importlib.util.find_spec('mcp') is not None


class StartupTests(unittest.TestCase):
    def test_missing_sdk_is_actionable_and_stdout_is_clean(self):
        result = subprocess.run([sys.executable, '-S', str(SERVER)],
                                capture_output=True, text=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, '')
        self.assertIn('mcp>=2.0,<3', result.stderr)
        self.assertIn('-m pip install', result.stderr)
        self.assertNotIn('Traceback', result.stderr)

    def test_incompatible_sdk_is_actionable(self):
        code = (
            "import runpy; from unittest.mock import patch; "
            "p = patch('importlib.metadata.version', return_value='1.28.0'); "
            "p.start(); runpy.run_path(" + repr(str(SERVER)) + ", run_name='__main__')"
        )
        result = subprocess.run([sys.executable, '-S', '-c', code],
                                capture_output=True, text=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, '')
        self.assertIn('installed mcp 1.28.0', result.stderr)
        self.assertIn('-m pip install', result.stderr)
        self.assertNotIn('Traceback', result.stderr)

    @unittest.skipUnless(SDK_AVAILABLE, 'MCP SDK unavailable in this interpreter')
    def test_unrestricted_socket_uses_sdk_default_runner(self):
        from unittest.mock import Mock, patch
        sys.path.insert(0, str(ROOT))
        try:
            from assistant import mcp_server
        finally:
            sys.path.pop(0)
        reader, writer = Mock(), Mock()
        with patch('socket.socketpair', return_value=(reader, writer)), patch.object(
            mcp_server.server, 'run'
        ) as run:
            mcp_server.run_stdio()
        run.assert_called_once_with(transport='stdio')
        reader.close.assert_called_once()
        writer.close.assert_called_once()

    def test_launcher_missing_installation(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(['sh', str(ROOT / 'simplemode-mcp')],
                                    env={**os.environ, 'SIMPLEMODE_INSTALL_ROOT': directory,
                                         'SIMPLEMODE_MCP_PYTHON': ''},
                                    capture_output=True, text=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, '')
        self.assertIn('SIMPLEMODE_INSTALL_ROOT', result.stderr)
        self.assertIn('/venv/bin/python', result.stderr)


@unittest.skipUnless(SDK_AVAILABLE, 'MCP SDK unavailable in this interpreter')
class StdioTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        knowledge = root / 'knowledge'
        knowledge.mkdir()
        (knowledge / 'network.md').write_text('# WiFi\nConnect wifi using network settings.\n')
        (knowledge / 'index.json').write_text('{"guides": ["network.md"]}')
        (root / 'outside.md').write_text('PRIVATE OUTSIDE GUIDE')
        (knowledge / 'escape.md').symlink_to(root / 'outside.md')
        # Exercise the launcher using this test interpreter without changing the
        # checkout's existing venv or needing an installed copy of the application.
        (root / 'assistant').symlink_to(ROOT / 'assistant', target_is_directory=True)
        self.stderr = tempfile.TemporaryFile(mode='w+t')
        self.addCleanup(self.stderr.close)
        self.proc = subprocess.Popen(
            ['sh', str(ROOT / 'simplemode-mcp')], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=self.stderr, text=True,
            env={**os.environ, 'SIMPLEMODE_INSTALL_ROOT': str(root),
                 'SIMPLEMODE_MCP_PYTHON': sys.executable,
                 'SIMPLEMODE_KNOWLEDGE_DIR': str(knowledge),
                 'SIMPLEMODE_RETRIEVAL': 'lexical', 'XDG_CACHE_HOME': str(root / 'cache')})
        self.addCleanup(self.stop)
        self.lines = queue.Queue()
        def read():
            for line in self.proc.stdout:
                self.lines.put(line)
            self.lines.put(None)
        self.reader = threading.Thread(target=read, daemon=True)
        self.reader.start()
        self.ident = 0
        initialized = self.request('initialize', {
            'protocolVersion': '2025-11-25', 'capabilities': {},
            'clientInfo': {'name': 'simplemode-test', 'version': '1.0'}})
        self.assertEqual(initialized['serverInfo']['name'], 'simplemode-os')
        for capability in ('tools', 'resources', 'prompts'):
            self.assertIn(capability, initialized['capabilities'])
        self.send({'jsonrpc': '2.0', 'method': 'notifications/initialized'})

    def stop(self):
        self.proc.stdin.close()
        forced = False
        if self.proc.poll() is None:
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                forced = True
                self.proc.kill()
                self.proc.wait(timeout=5)
        self.reader.join(timeout=2)
        self.proc.stdout.close()
        self.assertFalse(forced, 'Server did not exit after stdin EOF')
        self.assertEqual(self.proc.returncode, 0)

    def send(self, message):
        self.proc.stdin.write(json.dumps(message) + '\n')
        self.proc.stdin.flush()

    def request(self, method, params=None, error=False):
        self.ident += 1
        ident = self.ident
        self.send({'jsonrpc': '2.0', 'id': ident, 'method': method,
                   'params': params or {}})
        for _ in range(30):
            try:
                line = self.lines.get(timeout=15)
            except queue.Empty:
                self.stderr.seek(0)
                self.fail(f'Timed out waiting for {method}: {self.stderr.read()}')
            if line is None:
                self.stderr.seek(0)
                self.fail(f'Server exited during {method}: {self.stderr.read()}')
            message = json.loads(line)  # Any stdout logging fails the test.
            self.assertEqual(message['jsonrpc'], '2.0')
            if message.get('id') == ident:
                self.assertIn('error' if error else 'result', message, message)
                return message.get('error' if error else 'result')
        self.fail('Too many notifications')

    def test_discovery_and_calls(self):
        tools = {t['name']: t for t in self.request('tools/list')['tools']}
        self.assertEqual(set(tools), {'search_help', 'get_system_diagnostics', 'investigate_issue'})
        self.assertEqual(tools['search_help']['inputSchema']['properties']['query']['type'], 'string')
        result = self.request('tools/call', {'name': 'search_help', 'arguments': {'query': 'wifi'}})
        self.assertFalse(result.get('isError', False))
        self.assertIn('network.md', json.dumps(result))
        result = self.request('tools/call', {'name': 'search_help', 'arguments': {'query': ''}})
        self.assertIn('Enter a question', json.dumps(result))
        result = self.request('tools/call', {'name': 'get_system_diagnostics', 'arguments': {'topic': 'invalid'}})
        self.assertIn('topic must be', json.dumps(result))
        result = self.request('tools/call', {'name': 'get_system_diagnostics', 'arguments': {'topic': 'performance'}})
        self.assertFalse(result.get('isError', False))
        self.assertIn('simplemode://knowledge/index', json.dumps(self.request('resources/list')))
        self.assertIn('simplemode://knowledge/{document}', json.dumps(self.request('resources/templates/list')))
        for uri, expected in [('simplemode://knowledge/index', 'guides'),
                              ('simplemode://knowledge/network.md', 'Connect wifi'),
                              ('simplemode://knowledge/escape.md', 'unavailable')]:
            result = self.request('resources/read', {'uri': uri})
            self.assertIn(expected, json.dumps(result))
            self.assertNotIn('PRIVATE OUTSIDE GUIDE', json.dumps(result))
        self.assertIn('troubleshoot_simplemode', json.dumps(self.request('prompts/list')))
        result = self.request('prompts/get', {'name': 'troubleshoot_simplemode', 'arguments': {'issue': 'wifi offline'}})
        self.assertIn('wifi offline', json.dumps(result))
        self.assertIn('read-only', json.dumps(result))

    def test_invalid_requests_do_not_break_session(self):
        error = self.request('nonexistent/method', error=True)
        self.assertEqual(error['code'], -32601)
        result = self.request('tools/call', {'name': 'search_help', 'arguments': {'query': 'wifi', 'limit': 'bad'}})
        self.assertTrue(result['isError'])
        self.assertIn('tools', self.request('tools/list'))


if __name__ == '__main__':
    unittest.main()
