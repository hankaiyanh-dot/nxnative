"""Isolated AA2 experiment player; never writes the accepted game or its saves."""
import argparse
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import traceback

sys.dont_write_bytecode = True

W = Path('/EXAMPLE/移植/开发卷/games/NFS-Hot-Pursuit-Remastered/010029B0118E8000-work/aa2-20261104')
G = W.parent.parent
REPO = G.parent.parent / 'nxnative-integrated'
BUILD = W.parent / 'graphics-20261101/full-build/010029B0118E8000_build'
MODULES = W.parent / 'integrated-20261102/rewrite-validation/disabled'
SEED = W.parent / 'texture2-20261104/play/save'
PIN = Path(__file__).resolve().parent / 'pinned-manifest.json'
DEFAULTS = {'DM_UPSCALE': '2', 'DM_PRESENT_AA': 'ssaa', 'DM_METAL_HUD': '0',
            'DM_ANISO': '8', 'DM_TRILINEAR': '0', 'DM_TEXTURE_LOD_BIAS': '0'}
CHOICES = {'DM_UPSCALE': ('1', '1.5', '2'), 'DM_PRESENT_AA': ('off', 'ssaa', 'fxaa', 'smaa'),
           'DM_METAL_HUD': ('0', '1'), 'DM_ANISO': ('0', '2', '4', '8', '16'),
           'DM_TRILINEAR': ('0', '1'),
           'DM_TEXTURE_LOD_BIAS': ('-0.5', '-0.375', '-0.25', '-0.125', '0', '0.125', '0.25', '0.375', '0.5')}
FLAGS = {'DM_UPSCALE': '--scale', 'DM_PRESENT_AA': '--aa', 'DM_METAL_HUD': '--hud',
         'DM_ANISO': '--aniso', 'DM_TRILINEAR': '--trilinear', 'DM_TEXTURE_LOD_BIAS': '--lod'}


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def verify_frozen_components(pin=PIN, work=W, modules=MODULES):
    """Trust only the manifest bundled when this app was built, including sidecars."""
    if not work.is_dir():
        raise RuntimeError('开发卷尚未挂载。请先打开 /EXAMPLE/移植/打开开发环境.command，再重试。本 App 不会下载或重建游戏。')
    try:
        data = json.loads(pin.read_text())
        if data['schema'] != 1:
            raise ValueError('schema')
        host_info = data['host']
        module_info = data['modules']
        host = work / host_info['path']
        directory = work / module_info['directory']
        if host_info['path'] != 'dmhost' or host.resolve() != (work / 'dmhost').resolve():
            raise ValueError('host path')
        if directory.resolve() != modules.resolve():
            raise ValueError('module path')
        files = module_info['files']
        actual = {path.name for path in modules.iterdir() if path.is_file()}
        if not files or set(files) != actual or 'main.patched.bin' not in files:
            raise ValueError('module file set')
        required = [(host, host_info['sha256'])]
        for name, expected in files.items():
            if name != Path(name).name or name in ('.', '..'):
                raise ValueError('module filename')
            required.append((modules / name, expected))
        for path, expected in required:
            if not isinstance(expected, str) or len(expected) != 64 or any(c not in '0123456789abcdef' for c in expected):
                raise ValueError('sha256')
            if not path.is_file() or sha256(path) != expected:
                raise ValueError(str(path))
        return host
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise RuntimeError('实验主机或原版游戏模块与锁定版本不一致，已取消启动。请恢复本次实验的 App 和主机；原增强版入口仍可使用。\n校验信息：' + str(error)) from error


def initialize_save(source, destination):
    """Copy once under the player's lock, with atomic rename and no shared save links."""
    source, destination = Path(source), Path(destination)
    if destination.is_symlink():
        raise RuntimeError('实验存档路径不能是链接：' + str(destination))
    if destination.exists():
        if not destination.is_dir():
            raise RuntimeError('实验存档路径不是独立文件夹，已取消启动：' + str(destination))
        return
    if not source.is_dir() or source.is_symlink() or any(path.is_symlink() for path in source.rglob('*')):
        raise RuntimeError('未找到可安全复制的本地起始存档：' + str(source))
    if source.resolve() == destination.resolve() or source.resolve() in destination.resolve().parents:
        raise RuntimeError('实验存档必须与起始存档分开。')
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix='.save-seed-', dir=destination.parent))
    try:
        shutil.copytree(source, staging, dirs_exist_ok=True)
        staging.rename(destination)
    finally:
        if staging.exists():
            shutil.rmtree(staging)


def parser():
    result = argparse.ArgumentParser(description=__doc__)
    for key, flag in FLAGS.items():
        result.add_argument(flag, choices=CHOICES[key], default=DEFAULTS[key])
    result.add_argument('--describe', action='store_true')
    return result


def settings_from_args(args):
    settings = {key: getattr(args, flag[2:].replace('-', '_')) for key, flag in FLAGS.items()}
    for key, value in settings.items():
        if value not in CHOICES[key]:
            raise ValueError('不支持的设置：' + key)
    return settings


def clean_environment(environment):
    return {key: value for key, value in environment.items()
            if not key.startswith(('DM_', 'DYLD_')) and key not in ('MTL_HUD_ENABLED', 'NXPLAY_SETTINGS')}


def host_settings(settings):
    """Only the exclusive selector reaches the host; legacy SSAA is diagnostic only."""
    return dict(settings)


def supervise(command, cwd, environment, output, lock, state, metadata):
    """Keep the frontend PID while forwarding Stop as SIGTERM to the owned host.

    The host has its own process group, so frontend SIGINT/group-stop cannot
    interrupt it before this supervisor can request the host's normal shutdown.
    The child also inherits the lock: a forcibly killed supervisor cannot allow
    another launcher to open the same save while the old host is still alive.
    """
    child = None
    stop_requested = False
    previous = {}
    staging = state.with_suffix('.tmp')

    def request_stop(number, frame):
        nonlocal stop_requested
        stop_requested = True
        if child is not None and child.poll() is None:
            try:
                child.terminate()
            except ProcessLookupError:
                pass

    try:
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            previous[sig] = signal.signal(sig, request_stop)
        child = subprocess.Popen(command, cwd=cwd, env=environment, stdout=output,
                                 stderr=subprocess.STDOUT, pass_fds=(lock.fileno(),),
                                 start_new_session=True)
        if stop_requested:
            request_stop(signal.SIGTERM, None)
        staging.write_text(json.dumps(dict(metadata, pid=child.pid, supervisor_pid=os.getpid())))
        staging.replace(state)
        returncode = child.wait()
    finally:
        if child is not None and child.poll() is None:
            child.terminate()
            child.wait()
        state.unlink(missing_ok=True)
        staging.unlink(missing_ok=True)
        for sig, handler in previous.items():
            signal.signal(sig, handler)
    return returncode if returncode >= 0 else 128 - returncode


def existing_game():
    # A broken optional probe must not prevent the independent-save launcher from working.
    try:
        result = subprocess.run(['/usr/bin/pgrep', '-x', 'dmhost'], capture_output=True, text=True, timeout=2)
        if result.returncode == 0:
            return True
        if result.returncode != 1:
            print('进程检查不可用；继续使用实验专属文件锁与独立存档。', flush=True)
    except (OSError, subprocess.TimeoutExpired):
        print('进程检查不可用；继续使用实验专属文件锁与独立存档。', flush=True)
    return False


def notify_failure(message):
    launcher = Path(__file__).resolve().parent.parent / 'MacOS/nxnative-settings'
    if launcher.is_file():
        subprocess.run([str(launcher), '--launch-error', message], check=False)


def main(argv=None):
    args = parser().parse_args(argv)
    settings = settings_from_args(args)
    run = W / 'play'
    if args.describe:
        print(json.dumps({'settings': settings, 'sampler': 'runtime selective AF floor / trilinear / relative LOD',
                          'save': str(run / 'save'), 'host': str(W / 'dmhost'), 'modules': str(MODULES),
                          'manifest': str(PIN), 'seed': str(SEED), 'legacy_ssaa': '1' if settings['DM_PRESENT_AA'] == 'ssaa' else '0',
                          'applies': 'next launch', 'launches_game': False, 'existing_game_modified': False}, ensure_ascii=False))
        return 0
    host = verify_frozen_components()
    if existing_game():
        raise RuntimeError('已有游戏主机正在运行。请先正常退出游戏，再启动抗锯齿实验版。')
    if run.is_symlink():
        raise RuntimeError('实验运行目录不能是链接，已取消启动：' + str(run))
    run.mkdir(parents=True, exist_ok=True)
    state = run / 'active.json'
    with (run / 'player.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError('抗锯齿实验版已经运行，请先关闭游戏。') from error
        for path in (BUILD / 'extract/v196608/RomFS.img', BUILD / 'shader/cache', REPO / 'dm/tools/romfs.py'):
            if not path.exists():
                raise FileNotFoundError('缺少本地游戏组件：' + str(path))
        sys.path.insert(0, str(REPO / 'dm/tools'))
        import romfs
        save = run / 'save'
        seed = SEED
        initialize_save(seed, save)
        temp = run / 'temp'
        if temp.is_symlink():
            raise RuntimeError('实验临时目录不能是链接，已取消启动。')
        temp.mkdir(exist_ok=True)
        env = clean_environment(os.environ)
        env.update(DM_ROOT=str(BUILD), DM_ROMFS=str(romfs.source(BUILD / 'extract/v196608')),
                   DM_SAVE=str(save), DM_TEMP=str(temp), DM_MSL_DIR=str(BUILD / 'shader/cache'),
                   DM_FONT_DIR=str(BUILD / 'font'),
                   DM_NVN_SHMAP=str(REPO / 'dm/games/010029B0118E8000/shader_map.tsv'),
                   DM_WINDOW='1', DM_AUDIO='1', DM_LANG='en-US', DM_KBD_PLAYER='own', DM_PAD_MERGE='1',
                   DM_FPS_TARGET='60', DM_RENDER_SCALE='1', DM_LINK_VTICK='1', DM_PRESENT_LINK='1',
                   DM_PRESENT_HZ='60', DM_FULLSCREEN='0', DM_PRESENT_UPSCALE='0')
        env.update(host_settings(settings))
        if (BUILD / 'pso/mac').is_dir():
            env['DM_PSO_BUNDLE'] = str(BUILD / 'pso/mac')
        if (BUILD / 'aoc').is_dir():
            env['DM_AOC_DIR'] = str(BUILD / 'aoc')
        log = run / (datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f') + '.log')
        print('启动 NFS14 抗锯齿实验版。日志：' + str(log), flush=True)
        print('设置：' + json.dumps(settings, ensure_ascii=False), flush=True)
        print('存档独立保存：' + str(save), flush=True)
        with log.open('w') as output:
            output.write('aa2 launcher settings: ' + json.dumps(settings, ensure_ascii=False) + '\n')
            output.flush()
            returncode = supervise([str(host), str(MODULES)], run, env, output, lock, state,
                                   {'settings': settings, 'log': str(log), 'save': str(save)})
        print('游戏已退出，代码 ' + str(returncode) + '。日志：' + str(log), flush=True)
        return returncode if returncode >= 0 else 128 - returncode


if __name__ == '__main__':
    try:
        code = main()
    except Exception as exc:
        traceback.print_exc()
        if '--describe' not in sys.argv:
            notify_failure(str(exc))
        raise SystemExit(1)
    if code and '--describe' not in sys.argv:
        notify_failure('游戏已停止，退出代码 ' + str(code) + '。可查看实验目录 play 中的最新日志；原增强版未更改。')
    raise SystemExit(code)
