#!/usr/bin/env python3
"""Shared helpers for the *_test.py scripts run by tests/test.py.

A test prints one "[ok] ..." or "[FAIL] ..." line per claim and exits nonzero
if any failed.  Paths come from the environment, with this machine's defaults:

    FFTA_ROM   the pinned USA ROM (else the copy in rom/)
    RECOMP     the emulator of the boot tests: ffta/core/mgba.py (the default
               when the mGBA core is in thirdparty/) or gba-recomp's recomp.exe
"""
import hashlib
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = os.path.join(ROOT, 'tests')
WORK = os.path.join(ROOT, 'build', 'test')
SHA1 = '4ac05441f4de70a4ec3dd932116346c61b8783d9'

sys.path.insert(0, ROOT)

from ffta.core import mgba
from ffta.core.mgba import command
from ffta.core.rompath import MISSING, default_rom

ROM = default_rom()
RECOMP = os.environ.get('RECOMP') or (
    mgba.RUNNER if os.path.isfile(mgba.CORE) else
    shutil.which('recomp') or 'E:/BGA/out/windows/recomp.exe')

failed = []


def check(label, ok, detail=''):
    if not ok:
        failed.append(label)
    print('[%s] %s%s' % ('ok' if ok else 'FAIL', label,
                         '' if ok or not detail else ': %s' % detail))
    return ok


def finish():
    sys.exit(1 if failed else 0)


def rom():
    if not os.path.isfile(ROM):
        raise SystemExit('ROM not found at %s: %s' % (ROM, MISSING))
    with open(ROM, 'rb') as f:
        data = f.read()
    if hashlib.sha1(data).hexdigest() != SHA1:
        raise SystemExit('%s is not the pinned ROM (SHA-1 %s)' % (ROM, SHA1))
    return data


def work(*parts):
    path = os.path.join(WORK, *parts)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return path


def tool(script, *args, extract=None):
    """Run tests/x.py or a module (ffta.x.y); returns (exit code, output).

    With `extract`, ffta.workspace or a script that makes a workspace runs
    under cached.py: 'kept' copies an extraction already made of that ROM with
    this code, 'real' makes it and keeps it for those."""
    env = None
    if script.endswith('.py'):
        command = [os.path.join(TESTS, script)]
    else:
        command = ['-m', script]
    if extract:
        command = [os.path.join(TESTS, 'cached.py'), command[-1]]
        env = dict(os.environ, EXTRACT_REAL='1' if extract == 'real' else '')
    p = subprocess.run([sys.executable, *command, *args],
                       capture_output=True, text=True, encoding='utf-8', errors='replace',
                       cwd=ROOT, env=env)
    return p.returncode, p.stdout + p.stderr


def diff_offsets(a, b):
    """File offsets at which two equally long images differ."""
    out = []
    for base in range(0, len(a), 0x10000):
        x, y = a[base:base + 0x10000], b[base:base + 0x10000]
        if x != y:
            out += [base + i for i in range(len(x)) if x[i] != y[i]]
    return out


def new_game_save():
    """A fresh-game save made from the ROM (about 20 s, then cached)."""
    path = work('newgame.sav')
    if not os.path.exists(path):
        code, out = tool('ffta.savefile', 'newgame', ROM, path,
                         '--recomp', RECOMP)
        if code or not os.path.exists(path):
            raise SystemExit('savefile.py newgame failed:\n' + out)
    return path


# GBA KEYINPUT masks (active low) for key scripts
KEY_A, KEY_START, KEY_L, KEY_NONE = 0x3FE, 0x3F7, 0x1FF, 0x3FF
# title screen -> Continue -> slot 1 -> world map
LOAD_SLOT_1 = [(4000, KEY_START)] + [
    (f, KEY_A) for f in
    (4300, 4600, 4900, 5200, 5600, 5900, 6200, 6500)]


def screens(images, keys, frames, save):
    """Boot each {name: rom path} with the same keys, in parallel.

    Returns {name: (frame hash, ppm bytes)}; a PNG of each frame is left in
    build/test/shots/ for a human to look at.
    """
    from ffta.core.ppm2png import convert

    def one(item):
        name, image = item
        stem = work('shots', name)
        with open(stem + '.keys', 'w', newline='\n') as f:
            f.write('gba-input v1\n')
            for at, mask in LOAD_SLOT_1 + keys:
                f.write('%d %03x\n%d %03x\n' % (at, mask, at + 6, KEY_NONE))
        shutil.copy(save, stem + '.sav')     # the game may write to it
        p = subprocess.run(
            [*command(RECOMP), 'frames', image, '--frames', str(frames), '--input',
             stem + '.keys', '--sav', stem + '.sav', '--out', stem + '.ppm'],
            capture_output=True, text=True, timeout=900)
        if 'hash:' not in p.stdout:
            raise SystemExit('%s did not boot:\n%s' % (name,
                                                       p.stdout + p.stderr))
        convert(stem + '.ppm')
        with open(stem + '.ppm', 'rb') as f:
            return name, (p.stdout.split('hash:')[1].split()[0], f.read())

    with ThreadPoolExecutor(max_workers=min(4, len(images))) as pool:
        return dict(pool.map(one, images.items()))


def exported(image, *name):
    """A folder of the sheets savefile.py reads, exported from `image`."""
    from ffta import export_assets
    folder = os.path.dirname(work(*name, 'x'))
    for step in ('data tables', 'names', 'learn lists', 'battle tables',
                 'engine data', 'editor data',
                 'clan rules'):
        export_assets.export(image, folder, only=step)
    return folder
