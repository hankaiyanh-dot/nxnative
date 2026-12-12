"""Install the separately built AA2 App and a new kept NX Play bridge entry."""
import datetime
import json
from pathlib import Path
import plistlib
import shlex
import shutil
import subprocess
import sys
import tempfile

import build_app
import player

HERE = Path(__file__).resolve().parent
INSTALLED = Path('/EXAMPLE/Applications/NFS Anti-Aliasing Lab.app')
ENTRY = Path('/EXAMPLE/NX Play 游戏库/极品飞车14：热力追踪重制版（抗锯齿2.0实验）')


def validate_app(app):
    app = Path(app)
    info = plistlib.loads((app / 'Contents/Info.plist').read_bytes())
    if info.get('CFBundleIdentifier') != build_app.IDENTIFIER:
        raise RuntimeError('Refusing an App with another bundle identifier')
    player.verify_frozen_components(pin=app / 'Contents/Resources/pinned-manifest.json')
    subprocess.run(['/usr/bin/codesign', '--verify', '--deep', '--strict', str(app)], check=True)
    description = json.loads(subprocess.run([str(app / 'Contents/MacOS/nxnative-settings'), '--check-settings'], capture_output=True, text=True, check=True).stdout)
    if description['save'] != str(player.W / 'play/save') or description['host'] != str(player.W / 'dmhost'):
        raise RuntimeError('App describes another experiment')
    return description


def install(app=build_app.APP):
    app = Path(app)
    description = validate_app(app)
    if ENTRY.exists():
        raise RuntimeError('Experimental NX Play entry already exists; preserve and inspect it before replacing')
    if INSTALLED.exists():
        raise RuntimeError('Experimental App already exists; preserve and inspect it before replacing')
    staged_app = INSTALLED.with_name('.NFS Anti-Aliasing Lab.install.app')
    if staged_app.exists():
        raise RuntimeError('A prior staged App exists; inspect it before retrying')
    shutil.copytree(app, staged_app)
    subprocess.run(['/usr/bin/codesign', '--verify', '--deep', '--strict', str(staged_app)], check=True)
    staged_app.rename(INSTALLED)
    stage = Path(tempfile.mkdtemp(prefix='.aa2-entry-', dir=ENTRY.parent))
    try:
        build = stage / '010029B0118E8000_build'
        (build / 'tools').mkdir(parents=True)
        (build / 'run').mkdir()
        shutil.copy2(HERE / 'nx_adapter.py', build / 'bridge.py')
        (build / 'tools/dmhost').symlink_to(player.W / 'dmhost')
        (build / 'keep').touch()
        target = ENTRY / build.name
        launcher = '#!/bin/bash\ncd ' + shlex.quote(str(target / 'run')) + ' && exec /usr/bin/python3 -I -B ' + shlex.quote(str(target / 'bridge.py')) + '\n'
        (build / 'start_mac.sh').write_text(launcher)
        (build / 'start_mac.sh').chmod(0o755)
        # Newer than start_mac.sh: NX Play keeps this no-controls description.
        # The App's own persisted choices are the only settings for this bridge.
        (build / 'nxplay-settings.json').write_text(json.dumps({'schema':1,'game':'010029B0118E8000','settings':[]}) + '\n')
        (stage / '使用说明.txt').write_text('画质设置：打开 /EXAMPLE/Applications/NFS Anti-Aliasing Lab.app，保存后下次启动生效。\nNX Play 的本条目直接使用该 App 已保存的选择。\n存档：' + str(player.W / 'play/save') + '\n日志：' + str(player.W / 'play') + '\n请保留 Keep This Build；需要回退时使用原画质增强条目。\n')
        stage.rename(ENTRY)
    finally:
        if stage.exists(): shutil.rmtree(stage)
    print(json.dumps({'app':str(INSTALLED),'entry':str(ENTRY),'settings_source':'App saved choices','save':description['save']},ensure_ascii=False,indent=2))


def refresh_app(app=build_app.APP):
    """Replace only this experiment's App; preserve its prior candidate as a backup."""
    app = Path(app)
    description = validate_app(app)
    info = plistlib.loads((INSTALLED / 'Contents/Info.plist').read_bytes())
    if info.get('CFBundleIdentifier') != build_app.IDENTIFIER:
        raise RuntimeError('Refusing to refresh another installed App')
    if (player.W / 'play/active.json').exists():
        raise RuntimeError('Exit the experiment before refreshing its App')
    staged = INSTALLED.with_name('.NFS Anti-Aliasing Lab.refresh.app')
    if staged.exists():
        raise RuntimeError('A staged refresh already exists; preserve and inspect it')
    backup = HERE / ('installed-aa2-before-refresh-' + datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f') + '.app')
    shutil.copytree(app, staged)
    subprocess.run(['/usr/bin/codesign', '--verify', '--deep', '--strict', str(staged)], check=True)
    INSTALLED.rename(backup)
    try:
        staged.rename(INSTALLED)
    except OSError:
        backup.rename(INSTALLED)
        raise
    subprocess.run(['/usr/bin/codesign', '--verify', '--deep', '--strict', str(INSTALLED)], check=True)
    print(json.dumps({'app':str(INSTALLED),'previous_candidate':str(backup),
                      'existing_entry':str(ENTRY),'description':description},ensure_ascii=False,indent=2))


if __name__ == '__main__':
    if sys.argv[1:] == ['--refresh-app']:
        refresh_app()
    else:
        install(Path(sys.argv[1]) if len(sys.argv) == 2 else build_app.APP)

