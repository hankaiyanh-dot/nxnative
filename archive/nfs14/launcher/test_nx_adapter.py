"""The NX bridge must exec the saved-settings App without changing the owned PID."""
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent


class NXAdapterContract(unittest.TestCase):
    def test_saved_launch_replaces_bridge_process(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app = root / 'fixture.app'
            executable = app / 'Contents/MacOS/nxnative-settings'
            executable.parent.mkdir(parents=True)
            (app / 'Contents/Info.plist').write_bytes(plistlib.dumps({'CFBundleIdentifier':'local.nfs.aa2.20261104'}))
            executable.write_text('#!/usr/bin/python3\nimport os,sys,json\nprint(json.dumps({"pid":os.getpid(),"args":sys.argv[1:]}))\n')
            executable.chmod(0o755)
            proc = subprocess.Popen([sys.executable, '-c', 'import nx_adapter; nx_adapter.main(__import__("pathlib").Path(__import__("sys").argv[1]))', str(app)], cwd=HERE, stdout=subprocess.PIPE, text=True)
            output, _ = proc.communicate(timeout=5)
            self.assertEqual(proc.returncode, 0)
            self.assertEqual(json.loads(output.splitlines()[-1]), {'pid': proc.pid, 'args':['--launch-saved']})

    def test_different_app_cannot_be_used(self):
        import nx_adapter
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / 'wrong.app'
            (app / 'Contents').mkdir(parents=True)
            (app / 'Contents/Info.plist').write_bytes(plistlib.dumps({'CFBundleIdentifier':'local.nfs.texture2.20261104'}))
            with self.assertRaises(RuntimeError): nx_adapter.main(app)


if __name__ == '__main__': unittest.main()
