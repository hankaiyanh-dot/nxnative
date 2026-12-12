"""NX Play entry: replace the bridge with the AA2 App's saved-settings entry."""
import os
from pathlib import Path
import plistlib
import sys

APP = Path('/EXAMPLE/Applications/NFS Anti-Aliasing Lab.app')
IDENTIFIER = 'local.nfs.aa2.20261104'


def main(app=APP):
    info = plistlib.loads((app / 'Contents/Info.plist').read_bytes())
    if info.get('CFBundleIdentifier') != IDENTIFIER:
        raise RuntimeError('抗锯齿实验 App 标识不符，请恢复本次实验 App。')
    executable = app / 'Contents/MacOS/nxnative-settings'
    if not executable.is_file() or not os.access(executable, os.X_OK):
        raise RuntimeError('未找到抗锯齿实验 App。请先安装完整的 NFS Anti-Aliasing Lab.app。')
    print('NX Play：使用抗锯齿实验 App 已保存的画质设置。', flush=True)
    os.execv(str(executable), [str(executable), '--launch-saved'])


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, plistlib.InvalidFileException) as error:
        print('抗锯齿实验入口未能启动：' + str(error), file=sys.stderr, flush=True)
        raise SystemExit(1)
