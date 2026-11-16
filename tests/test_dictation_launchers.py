"""Exercise actual installer functions/heredocs in temporary trees, never run installs."""
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
INSTALL = (ROOT / 'install.sh').read_text()
ISO = (ROOT / 'chroot-setup.sh').read_text()


def function(name):
    match = re.search(r'^' + name + r'\(\) \{\n.*?^\}', INSTALL, re.M | re.S)
    if not match:
        raise AssertionError(f'Missing installer function {name}')
    return match.group()


class DictationLauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='dictation launchers ')
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / 'install with spaces'
        self.bin = self.base / 'bin with spaces'
        self.bin.mkdir()
        (self.root / 'venv/bin').mkdir(parents=True)
        (self.root / 'tools').mkdir()
        shutil.copy(ROOT / 'tools/dictation.py', self.root / 'tools/dictation.py')
        python = self.root / 'venv/bin/python'
        python.symlink_to(shutil.which('python3'))
        self.env = dict(os.environ, SMOS_INSTALL_ROOT=str(self.root), SMOS_BIN_DIR=str(self.bin),
                        SMOS_DESKTOP_DIR=str(self.base / 'desktop'),
                        USER_BACKUP_DIR=str(self.base / 'backup'))
        self.env.pop('DISPLAY', None)
        self.env.pop('WAYLAND_DISPLAY', None)

    def shell(self, source):
        return subprocess.run(['sh', '-eu', '-c', source], env=self.env,
                              text=True, capture_output=True, check=True)

    def check_launcher(self, launcher):
        subprocess.run(['sh', '-n', str(launcher)], check=True)
        result = subprocess.run([str(launcher), '--help'], env=self.env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('transcribe', result.stdout)
        # No arguments selects launch; in this fixture it must fail actionably, not show usage.
        result = subprocess.run([str(launcher)], env=self.env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn('No graphical desktop', result.stderr)
        # Verify arbitrary arguments, including paths with spaces, survive shell quoting.
        probe = self.root / 'tools/dictation.py'
        probe.write_text('import json,sys\nprint(json.dumps(sys.argv[1:]))\n')
        import json
        args = ['transcribe', 'audio with spaces.wav', '--model', 'model with spaces.bin']
        result = subprocess.run([str(launcher), *args], env=self.env, capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(result.stdout), args)

    def test_user_generated_launcher(self):
        self.shell('ui_info() { :; }; ui_step() { :; };\n' + function('generate_launchers') + '\ngenerate_launchers')
        launcher = self.bin / 'simplemode-dictation'
        self.assertTrue(os.access(launcher, os.X_OK))
        self.check_launcher(launcher)

    def test_iso_launcher_and_copy(self):
        # Execute the exact ISO copy instruction with temporary source/destination.
        line = next(line for line in ISO.splitlines() if line.startswith('install -Dm644 ') and '/tools/dictation.py' in line)
        self.env.update(PROJECT_DIR=str(ROOT), SIMPLEMODE_DIR=str(self.root))
        (self.root / 'tools/dictation.py').unlink()
        self.shell(line)
        self.assertEqual((self.root / 'tools/dictation.py').read_bytes(), (ROOT / 'tools/dictation.py').read_bytes())
        match = re.search(r"cat > /usr/local/bin/simplemode-dictation <<'DICTEOF'\n(.*?)\nDICTEOF", ISO, re.S)
        self.assertIsNotNone(match)
        # Rebase only the fixed ISO root so the generated program can run unprivileged.
        launcher = self.bin / 'simplemode-dictation'
        launcher.write_text(match[1].replace('/opt/simplemode', shlex.quote(str(self.root))) + '\n')
        launcher.chmod(0o755)
        self.check_launcher(launcher)

    def test_backup_restore_existing_and_absent(self):
        launcher = self.bin / 'simplemode-dictation'
        for exists in (True, False):
            with self.subTest(exists=exists):
                shutil.rmtree(self.base / 'backup', ignore_errors=True)
                launcher.unlink(missing_ok=True)
                if exists:
                    launcher.write_text('original launcher\n')
                    launcher.chmod(0o751)
                # Run actual state functions, delegating only our launcher to the real helpers.
                source = '\n'.join(function(n) for n in ('backup_user_file', 'restore_user_file'))
                source = source.replace('backup_user_file() {', 'backup_one() {').replace('restore_user_file() {', 'restore_one() {')
                source += '''
backup_user_file() { if [ "$1" = simplemode-dictation ]; then backup_one "$@"; fi; }
restore_user_file() { if [ "$1" = simplemode-dictation ]; then restore_one "$@"; fi; }
ui_info() { :; }
fail() { exit 1; }
'''
                source += '\n' + function('backup_user_state') + '\n' + function('restore_user_state')
                source += '\nbackup_user_state\nprintf replacement > "$SMOS_BIN_DIR/simplemode-dictation"\nrestore_user_state\n'
                self.shell(source)
                if exists:
                    self.assertEqual(launcher.read_text(), 'original launcher\n')
                    self.assertEqual(launcher.stat().st_mode & 0o777, 0o751)
                else:
                    self.assertFalse(launcher.exists())


if __name__ == '__main__':
    unittest.main()
