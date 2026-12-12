"""AA2 launch boundary tests, with real signal/lock fixtures and no game launch."""
import contextlib
import fcntl
import io
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest

import player

HERE = Path(__file__).resolve().parent


class AA2Contract(unittest.TestCase):
    def test_modes_are_exclusive_in_host_environment(self):
        for mode in ('off', 'ssaa', 'fxaa', 'smaa'):
            args = player.parser().parse_args(['--aa', mode])
            selected = player.settings_from_args(args)
            env = player.host_settings(selected)
            self.assertEqual(env['DM_PRESENT_AA'], mode)
            self.assertNotIn('DM_PRESENT_SSAA', env)
            self.assertEqual(env['DM_UPSCALE'], '2')
            self.assertEqual(env['DM_ANISO'], '8')
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            player.parser().parse_args(['--aa', 'fxaa,smaa'])

    def test_description_uses_aa2_save_and_is_read_only(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(player.main(['--aa', 'smaa', '--describe']), 0)
        result = json.loads(output.getvalue())
        self.assertEqual(result['settings']['DM_PRESENT_AA'], 'smaa')
        self.assertTrue(result['save'].endswith('/aa2-20261104/play/save'))
        self.assertTrue(result['host'].endswith('/aa2-20261104/dmhost'))
        self.assertTrue(result['seed'].endswith('/texture2-20261104/play/save'))
        self.assertEqual(result['legacy_ssaa'], '0')
        self.assertFalse(result['launches_game'])

    def test_stale_legacy_and_other_settings_do_not_escape(self):
        env = player.clean_environment({'DM_PRESENT_AA': 'fxaa', 'DM_PRESENT_SSAA': '1', 'DM_SAVE': '/old', 'NXPLAY_SETTINGS': 'DM_UPSCALE', 'PATH': '/usr/bin'})
        self.assertEqual(env, {'PATH': '/usr/bin'})

    def test_stop_reaches_owned_child_and_releases_lock_for_pid_and_group(self):
        for group in (False, True):
            with self.subTest(group=group), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                child = root / 'child.py'
                child.write_text("import signal,time,sys\nfrom pathlib import Path\ndef stop(n,f):\n Path(sys.argv[1]).write_text(str(n))\n sys.exit(0)\nsignal.signal(signal.SIGTERM,stop)\nPath(sys.argv[2]).write_text(str(__import__('os').getpid()))\nwhile True: time.sleep(.01)\n")
                driver = root / 'driver.py'
                driver.write_text("import sys,fcntl\nfrom pathlib import Path\nsys.path.insert(0,sys.argv[1])\nimport player\nr=Path(sys.argv[2])\nwith (r/'lock').open('a') as lock:\n fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)\n with (r/'log').open('w') as log:\n  code=player.supervise([sys.executable,str(r/'child.py'),str(r/'signal'),str(r/'ready')],r,dict(__import__('os').environ),log,lock,r/'active.json',{'settings':{'DM_PRESENT_AA':'fxaa'}})\n sys.exit(code)\n")
                proc = subprocess.Popen([sys.executable, str(driver), str(HERE), str(root)], start_new_session=True)
                try:
                    deadline = time.monotonic() + 5
                    while time.monotonic() < deadline and not (root / 'ready').exists() and proc.poll() is None:
                        time.sleep(.01)
                    self.assertTrue((root / 'ready').exists(), 'child must start before Stop')
                    if group: os.killpg(proc.pid, signal.SIGINT)
                    else: proc.send_signal(signal.SIGINT)
                    self.assertEqual(proc.wait(timeout=5), 0)
                    self.assertEqual((root / 'signal').read_text(), '15')
                    self.assertFalse((root / 'active.json').exists())
                    with (root / 'lock').open('a') as check:
                        fcntl.flock(check, fcntl.LOCK_EX | fcntl.LOCK_NB)
                finally:
                    if proc.poll() is None:
                        proc.kill(); proc.wait()
                    if (root / 'ready').exists():
                        try: os.kill(int((root / 'ready').read_text()), signal.SIGKILL)
                        except ProcessLookupError: pass


if __name__ == '__main__': unittest.main()
