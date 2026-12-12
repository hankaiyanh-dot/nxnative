"""Meaningful isolation and launch-contract checks; never starts a host."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import player


class PlayerContract(unittest.TestCase):
    def test_defaults_match_visible_controls(self):
        config = json.loads(Path(__file__).with_name('launcher.json').read_text())
        controls = {setting['env']: setting for setting in config['settings']}
        args = player.parser().parse_args([])
        self.assertEqual(player.settings_from_args(args), player.DEFAULTS)
        self.assertEqual({key: control['default'] for key, control in controls.items()}, player.DEFAULTS)
        for key, control in controls.items():
            if control['kind'] == 'choice':
                self.assertEqual(tuple(option[0] for option in control['options']), player.CHOICES[key])

    def test_invalid_and_nonfinite_values_cannot_launch(self):
        for flag, value in [('--aniso', '3'), ('--lod', 'nan'), ('--lod', '0.625'), ('--scale', '2;echo'), ('--aa', 'true')]:
            with self.subTest(flag=flag, value=value), self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                player.parser().parse_args([flag, value])
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            player.parser().parse_args(['--env', 'DM_SAVE=/original'])
        self.assertEqual(player.settings_from_args(player.parser().parse_args(['--lod', '-0.375']))['DM_TEXTURE_LOD_BIAS'], '-0.375')

    def test_environment_does_not_inherit_other_launcher_settings(self):
        inherited = {'DM_SAVE': '/original', 'DM_REPLAY': '1', 'DM_ANISO': '16', 'DYLD_INSERT_LIBRARIES': 'x', 'MTL_HUD_ENABLED': '1', 'PATH': '/usr/bin', 'LANG': 'zh_CN.UTF-8'}
        self.assertEqual(player.clean_environment(inherited), {'PATH': '/usr/bin', 'LANG': 'zh_CN.UTF-8'})

    def test_save_copy_is_independent_and_only_seeds_once(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, dest = root / 'source', root / 'run/save'
            source.mkdir()
            (source / 'progress').write_bytes(b'accepted-save')
            before = player.sha256(source / 'progress')
            player.initialize_save(source, dest)
            (dest / 'progress').write_bytes(b'experimental-progress')
            player.initialize_save(source, dest)
            self.assertEqual((dest / 'progress').read_bytes(), b'experimental-progress')
            self.assertEqual(player.sha256(source / 'progress'), before)
            self.assertFalse(list(dest.parent.glob('.save-seed-*')))

    def test_failed_save_copy_is_atomic(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, dest = root / 'source', root / 'run/save'
            source.mkdir()
            (source / 'progress').write_bytes(b'original')
            with patch.object(player.shutil, 'copytree', side_effect=OSError('disk full')):
                with self.assertRaises(OSError):
                    player.initialize_save(source, dest)
            self.assertFalse(dest.exists())
            self.assertFalse(list(dest.parent.glob('.save-seed-*')))
            self.assertEqual((source / 'progress').read_bytes(), b'original')

    def test_save_symlinks_are_refused(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, dest = root / 'source', root / 'save'
            source.mkdir()
            (source / 'data').write_text('original')
            dest.symlink_to(source, target_is_directory=True)
            with self.assertRaises(RuntimeError):
                player.initialize_save(source, dest)
            dest.unlink()
            (source / 'linked').symlink_to(source / 'data')
            with self.assertRaises(RuntimeError):
                player.initialize_save(source, dest)
            self.assertFalse(dest.exists())

    def test_hash_pinning_checks_host_module_sidecars_and_paths(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            work, modules = root / 'texture2', root / 'modules'
            work.mkdir(); modules.mkdir()
            (work / 'dmhost').write_bytes(b'host')
            (modules / 'main.patched.bin').write_bytes(b'module')
            (modules / 'main.fixups.tsv').write_bytes(b'fixups')
            pin = root / 'pin.json'
            manifest = {'schema': 1, 'host': {'path': 'dmhost', 'sha256': player.sha256(work / 'dmhost')}, 'modules': {'directory': '../modules', 'files': {p.name: player.sha256(p) for p in modules.iterdir()}}}
            pin.write_text(json.dumps(manifest))
            self.assertEqual(player.verify_frozen_components(pin, work, modules), work / 'dmhost')
            (modules / 'main.fixups.tsv').write_bytes(b'changed')
            with self.assertRaises(RuntimeError):
                player.verify_frozen_components(pin, work, modules)
            (modules / 'main.fixups.tsv').write_bytes(b'fixups')
            manifest['host']['path'] = '../another-host'
            pin.write_text(json.dumps(manifest))
            with self.assertRaises(RuntimeError):
                player.verify_frozen_components(pin, work, modules)

    def test_description_cannot_launch_or_seed_save(self):
        with patch.object(player, 'verify_frozen_components', side_effect=AssertionError('must be read only')):
            with patch.object(player.subprocess, 'Popen', side_effect=AssertionError('must not launch')):
                self.assertEqual(player.main(['--describe']), 0)


if __name__ == '__main__':
    unittest.main()
