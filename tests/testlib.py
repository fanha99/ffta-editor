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
import struct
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


# the serialized state of mGBA: registers, CPSR, the two words fetched ahead
REGS, PREFETCH = 0x20, 0x2F8
IWRAM, EWRAM = 0x19000, 0x21000
SYSTEM_THUMB_NO_IRQ = 0xFF
LOOP = 0x0203F000                   # "b .", where a called routine returns to
STACK = 0x03007E00


class Machine:
    """The game a few seconds after power on, its save block cleared, to
    call single routines in."""

    def __init__(self, path, rom):
        self.rom = rom
        self.core = mgba.Core(mgba.CORE, path)
        for _ in range(300):
            self.core.lib.retro_run()
        self.base = bytearray(self.core.state())
        self.base[EWRAM:EWRAM + 0x3400] = bytes(0x3400)
        self.base[self.at(LOOP):self.at(LOOP) + 2] = b'\xfe\xe7'
        self.fresh()

    def fresh(self):
        self.now = bytearray(self.base)

    def at(self, address):
        if address >> 24 == 2:
            return EWRAM + (address & 0x3FFFF)
        return IWRAM + (address & 0x7FFF)

    def put(self, address, data):
        at = self.at(address)
        self.now[at:at + len(data)] = data

    def get(self, address, size):
        at = self.at(address)
        return bytes(self.now[at:at + size])

    def read(self, address, size=1):
        at = self.at(address)
        return int.from_bytes(self.now[at:at + size], 'little')

    def write(self, address, value, size=1):
        at = self.at(address)
        self.now[at:at + size] = value.to_bytes(size, 'little')

    def call(self, routine, *args):
        state = bytearray(self.now)
        regs = list(args) + [0] * (4 - len(args))
        struct.pack_into('<4I', state, REGS, *regs)
        struct.pack_into('<3I', state, REGS + 13 * 4, STACK, LOOP | 1,
                         routine + 2)
        struct.pack_into('<I', state, REGS + 64, SYSTEM_THUMB_NO_IRQ)
        offset = routine - 0x08000000
        struct.pack_into('<2I', state, PREFETCH, *struct.unpack_from(
            '<2H', self.rom, offset))
        self.core.load_state(bytes(state))
        for _ in range(60):                 # a listing takes more than one
            self.core.lib.retro_run()
            self.now = bytearray(self.core.state())
            result, pc = (struct.unpack_from('<I', self.now, REGS + 4 * n)[0]
                          for n in (0, 15))
            if LOOP <= pc <= LOOP + 4:
                break
        else:
            raise SystemExit('routine %08X did not return (pc %08X)'
                             % (routine, pc))
        return result


def differs(pairs):
    """The first (case, game, port) whose two sides differ, and how many."""
    bad = [p for p in pairs if p[1] != p[2]]
    return not bad and bool(pairs), '%d of %d: %s' % (len(bad), len(pairs),
                                                      bad[:1])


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


def tool(script, *args):
    """Run tests/x.py or a module (ffta.x.y); returns (exit code, output)."""
    if script.endswith('.py'):
        command = [os.path.join(TESTS, script)]
    else:
        command = ['-m', script]
    p = subprocess.run([sys.executable, *command, *args],
                       capture_output=True, text=True, encoding='utf-8', errors='replace',
                       cwd=ROOT)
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
