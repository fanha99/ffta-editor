#!/usr/bin/env python3
"""Build FFTA Editor as one Windows program.

    pip install -r requirements-ui.txt pyinstaller
    python release/make_exe.py

Writes build/exe/FFTA Editor.exe and build/exe/FFTA-Editor.zip (the program and
release/README.txt).  No game data goes in.  When the ROM is found (rom/ or
FFTA_ROM) the built program is then run once on it, without a window.
"""
import os
import subprocess
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, 'build', 'exe')
WORK = os.path.join(ROOT, 'build', 'pyinstaller')
NAME = 'FFTA Editor'
sys.path.insert(0, ROOT)

from ffta.core.rompath import default_rom   # noqa: E402


def main():
    if os.name != 'nt':
        raise SystemExit('run this on Windows: PyInstaller builds for the '
                         'system it runs on')
    try:
        import PyInstaller      # noqa: F401
        import PySide6          # noqa: F401
    except ModuleNotFoundError as e:
        raise SystemExit('%s is missing: pip install -r requirements-ui.txt '
                         'pyinstaller' % e.name)
    subprocess.run(
        [sys.executable, '-m', 'PyInstaller', '--onefile', '--windowed',
         '--noconfirm', '--clean', '--log-level', 'WARN', '--name', NAME,
         '--paths', ROOT, '--distpath', OUT, '--workpath', WORK,
         '--specpath', WORK, os.path.join(HERE, 'entry.py')],
        cwd=ROOT, check=True)
    exe = os.path.join(OUT, NAME + '.exe')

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

    archive = os.path.join(OUT, 'FFTA-Editor.zip')
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as z:
        z.write(exe, NAME + '.exe')
        z.write(os.path.join(HERE, 'README.txt'), 'README.txt')
    for path in (exe, archive):
        print('%s (%.1f MB)' % (path, os.path.getsize(path) / 1e6))


if __name__ == '__main__':
    main()
