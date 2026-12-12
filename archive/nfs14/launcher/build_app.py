"""Build the separate local AA2 app without changing the accepted settings app."""
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys

import player

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[2]
APP = PROJECT / 'outputs/NFS Anti-Aliasing Lab.app'
IDENTIFIER = 'local.nfs.aa2.20261104'


def build(manifest):
    player.verify_frozen_components(pin=manifest)
    binary = HERE / 'nxnative-settings'
    command = ['/usr/bin/xcrun', 'swiftc', '-parse-as-library', '-O', '-target', 'arm64-apple-macos15.0',
               '-module-cache-path', str(HERE / 'module-cache'),
               *[str(HERE / name) for name in ('main.swift', 'Launcher.swift', 'LauncherRow.swift', 'LauncherSettings.swift', 'SavedLaunch.swift')],
               '-o', str(binary)]
    subprocess.run(command, check=True)
    stage = HERE / 'NFS Anti-Aliasing Lab.build.app'
    if stage.exists():
        shutil.rmtree(stage)
    macos, resources = stage / 'Contents/MacOS', stage / 'Contents/Resources'
    macos.mkdir(parents=True)
    (resources / 'dm').mkdir(parents=True)
    shutil.copy2(binary, macos / 'nxnative-settings')
    shutil.copy2(HERE / 'player.py', resources / 'player.py')
    shutil.copy2(HERE / 'launcher.json', resources / 'dm/launcher.json')
    shutil.copy2(HERE / 'LICENSE-nxnative.txt', resources / 'LICENSE-nxnative.txt')
    shutil.copy2(manifest, resources / 'pinned-manifest.json')
    notices = resources / 'Licenses'
    notices.mkdir()
    for name in ('LICENSE.MacNativeGames', 'LICENSE.d2r_gfx', 'LICENSE.smaa.txt'):
        shutil.copy2(HERE.parent / 'research' / name, notices / name)
    shutil.copy2(HERE / 'source-provenance.json', resources / 'source-provenance.json')
    shutil.copy2(HERE.parent / 'research/README.provenance.md', resources / 'AA-provenance.md')
    info = dict(CFBundleExecutable='nxnative-settings', CFBundleIdentifier=IDENTIFIER,
                CFBundleName='NFS Anti-Aliasing Lab', CFBundlePackageType='APPL',
                CFBundleShortVersionString='0.4.0', CFBundleVersion='1',
                LSMinimumSystemVersion='15.0', CFBundleDevelopmentRegion='zh_CN',
                CFBundleLocalizations=['zh_Hans'], NSHighResolutionCapable=True,
                LSArchitecturePriority=['arm64'])
    (stage / 'Contents/Info.plist').write_bytes(plistlib.dumps(info))
    subprocess.run(['/usr/bin/codesign', '--force', '--sign', '-', str(stage)], check=True)
    subprocess.run(['/usr/bin/codesign', '--verify', '--deep', '--strict', str(stage)], check=True)
    if APP.exists():
        existing = plistlib.loads((APP / 'Contents/Info.plist').read_bytes())
        if existing.get('CFBundleIdentifier') != IDENTIFIER:
            raise RuntimeError('Refusing to replace an app with a different identifier')
        previous = HERE / 'previous-experimental-build.app'
        if previous.exists():
            shutil.rmtree(previous)
        APP.rename(previous)
    stage.rename(APP)
    check = subprocess.run([str(APP / 'Contents/MacOS/nxnative-settings'), '--check-settings'],
                           check=True, text=True, capture_output=True)
    (HERE / 'app-description.json').write_text(check.stdout)
    subprocess.run(['/usr/bin/codesign', '--verify', '--deep', '--strict', str(APP)], check=True)
    print(json.dumps({'app': str(APP), 'bundle_identifier': IDENTIFIER,
                      'host_sha256': json.loads(manifest.read_text())['host']['sha256'],
                      'description': json.loads(check.stdout)}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    build(Path(sys.argv[1]) if len(sys.argv) == 2 else player.W / 'manifest.json')
