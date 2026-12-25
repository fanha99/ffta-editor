#!/usr/bin/env python3
"""Build FFTA Editor as one program, for the system this runs on.

    pip install -r requirements-ui.txt pyinstaller
    python release/make_exe.py

On Windows writes build/exe/FFTA Editor.exe and build/exe/FFTA-Editor.zip, on
Linux build/exe/FFTA Editor and build/exe/FFTA-Editor-linux-x86_64.tar.gz: the
program and release/README.txt.  No game data goes in.  When the ROM is found (rom/ or
FFTA_ROM) the built program is then run once on it, without a window.
"""
import os
import platform
import subprocess
import sys
import tarfile
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, 'build', 'exe')
WORK = os.path.join(ROOT, 'build', 'pyinstaller')
NAME = 'FFTA Editor'
sys.path.insert(0, ROOT)

from ffta.core.rompath import default_rom   # noqa: E402


def nobody(info):
    """Leave the builder's account out of the archive."""
    info.uid = info.gid = 0
    info.uname = info.gname = ''
    return info


def pack(program):
    """The archive to hand out: a zip on Windows, else a tar.gz, which keeps
    the program executable."""
    files = [(program, os.path.basename(program)),
             (os.path.join(HERE, 'README.txt'), 'README.txt')]
    if os.name == 'nt':
        archive = os.path.join(OUT, 'FFTA-Editor.zip')
        with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as z:
            for path, name in files:
                z.write(path, name)
    else:
        archive = os.path.join(OUT, 'FFTA-Editor-linux-%s.tar.gz'
                               % platform.machine())
        with tarfile.open(archive, 'w:gz') as z:
            for path, name in files:
                z.add(path, name, filter=nobody)
    return archive


def main():
    if os.name != 'nt' and not sys.platform.startswith('linux'):
        raise SystemExit('run this on Windows or Linux: PyInstaller builds for '
                         'the system it runs on')
    try:
        import PyInstaller      # noqa: F401
        import PySide6          # noqa: F401
    except ModuleNotFoundError as e:
        raise SystemExit('%s is missing: pip install -r requirements-ui.txt '
                         'pyinstaller' % e.name)
    subprocess.run(
        [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean',
         '--log-level', 'WARN', '--distpath', OUT, '--workpath', WORK,
         os.path.join(HERE, 'editor.spec')],
        cwd=ROOT, check=True)
    exe = os.path.join(OUT, NAME + ('.exe' if os.name == 'nt' else ''))

    rom = os.path.abspath(default_rom())
    if os.path.isfile(rom):
        with tempfile.TemporaryDirectory() as temp:
            report = os.path.join(temp, 'report.txt')
            code = subprocess.run([exe, '--self-check', rom, report],
                                  timeout=600).returncode
            said = 'no report'
            if os.path.exists(report):
                with open(report, encoding='utf-8') as f:
                    said = f.read()
        if code or said != 'ok':
            raise SystemExit('the built program fails (%d):\n%s' % (code, said))
        print('self check: ok')
    else:
        print('self check: skipped, no ROM')

    for path in (exe, pack(exe)):
        print('%s (%.1f MB)' % (path, os.path.getsize(path) / 1e6))


if __name__ == '__main__':
    main()
