import contextlib
import importlib.util
import io
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import threading
import unittest

spec = importlib.util.spec_from_file_location('agent_ready', Path(__file__).resolve().parents[1] / 'tools/agent_ready.py')
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)


class AgentTests(unittest.TestCase):
    def test_native_and_compatible_endpoints(self):
        configs = a.fragments('http://127.0.0.1:11434', 'test:8b', Path('/tmp/mcp with spaces'))
        self.assertEqual(configs['openclaw']['models']['providers']['ollama']['api'], 'ollama')
        self.assertEqual(configs['hermes']['model']['base_url'], 'http://127.0.0.1:11434/v1')
        self.assertEqual(configs['mcp']['mcpServers']['simplemode-os']['command'], '/tmp/mcp with spaces')

    def test_reject_nonlocal_or_wrong_path(self):
        for url in ('https://ollama.com', 'http://192.168.1.1:11434', 'http://localhost:11434/v1', 'http://user@localhost', 'http://localhost:bad'):
            with self.assertRaises(a.argparse.ArgumentTypeError):
                a.local_endpoint(url)

    def test_live_http_metadata(self):
        class Handler(BaseHTTPRequestHandler):
            tools = True
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"models":[{"name":"test:8b"}]}')
            def do_POST(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({'capabilities': ['tools'] if self.tools else ['completion']}).encode())
            def log_message(self, *args):
                pass
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f'http://127.0.0.1:{server.server_port}'
            self.assertTrue(a.doctor(base, 'test:8b')['ready'])
            self.assertIn('missing', a.doctor(base, 'absent')['error'])
            Handler.tools = False
            self.assertFalse(a.doctor(base, 'test:8b')['ready'])
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
        self.assertFalse(a.doctor(base, 'test:8b')['ready'])

    def test_installer_launcher(self):
        import os
        import subprocess
        import tempfile
        root = Path(__file__).resolve().parents[1]
        installer = (root / 'install.sh').read_text()
        start = installer.index('    cat > "${SMOS_BIN_DIR}/simplemode-agents" <<EOF')
        block = installer[start:installer.index('\nEOF', start) + 4]
        with tempfile.TemporaryDirectory(prefix='agent launch ') as tmp:
            env = dict(os.environ, SMOS_BIN_DIR=tmp, SMOS_INSTALL_ROOT=str(root))
            subprocess.run(['sh', '-c', block], env=env, check=True)
            result = subprocess.run(['sh', str(Path(tmp) / 'simplemode-agents'), '--model', 'test:8b', 'config', 'hermes'], capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(result.stdout)['model']['default'], 'test:8b')

    def test_config_does_not_require_running_model(self):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(a.main(['--model', 'test:8b', 'config', 'hermes']), 0)
        self.assertEqual(json.loads(output.getvalue())['model']['provider'], 'custom')


if __name__ == '__main__':
    unittest.main()
