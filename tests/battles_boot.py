#!/usr/bin/env python3
"""Boot-test battle record edits: the same button script on the original and on each edit.

    python tests/battles_boot.py <rom> [--recomp PATH] [--sav build/blank.sav]
        [--frames 3720,9000] [--only original,entry1enc] [--shared-only]

Builds each test ROM with battles.apply under build/test/battles_boot/ and leaves
<name>_<frame>.png beside it.  `original` is the control.

The button script gets past the name entry screen and into the opening
battle: A/Start taps up to frame 5700, then Start, Left, A (answer "Yes" to
"Confirm action. OK?", whose default is No), then A every 60 frames.  The
battle is on screen by frame 16000.
"""
import argparse
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ffta.battle import battles as R
from ffta.core.mgba import command
from ffta.core.build import B, DEFS, DEF_REC, ENC_REC, ENCOUNTERS, RomBuilder
from ffta.core.ppm2png import convert

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'build', 'test', 'battles_boot')

# name -> (table, record, column, new value)
EDITS = {
    'original': None,
    # control: a value written back unchanged
    'null': ('entries.tsv', 1, 'encounter', '30'),
    # the opening's 12-byte entry names encounter 31 instead of 30
    'entry1enc': ('entries.tsv', 1, 'encounter', '31'),
    # the opening battle's objective: 5 (as "defeat all") -> survive
    'obj30': ('encounters.tsv', 30, 'objective', '2'),
    # where the judge stands in the opening battle
    'judge30': ('encounters.tsv', 30, 'judge_spot', '8,7'),
}


def lend_units(rom):
    """Entry 1 names encounter 31, which is given encounter 30's unit list.

    The opening script drives units by the ids in encounter 30, so this is
    `entry1enc` with those units present.
    """
    b = RomBuilder(rom)
    for field, size in ((0x00, 2), (0x04, 4)):          # unit_count, units
        src = ENCOUNTERS + 30 * ENC_REC + field - B
        b.write(ENCOUNTERS + 31 * ENC_REC + field, rom[src:src + size])
    b.set_u16(DEFS + 1 * DEF_REC + 2, 31)
    return b.result()


BUILDERS = {'entry1units': lend_units}


def build(rom, name):
    path = os.path.join(OUT, name + '.gba')
    edit = EDITS.get(name)
    new = rom
    if name in BUILDERS:
        new = BUILDERS[name](rom)
    elif edit:
        table, index, column, value = edit
        src = os.path.join(OUT, name + '_tsv')
        os.makedirs(src, exist_ok=True)
        with open(os.path.join(src, table), 'w', encoding='utf-8',
                  newline='\n') as f:
            f.write('index\t%s\n%d\t%s\n' % (column, index, value))
        new = R.apply(rom, src)
    with open(path, 'wb') as f:
        f.write(new)
    print('%-10s %s' % (name, ['0x%08X: %02X -> %02X' % (0x08000000 + i,
                                                         rom[i], new[i])
                               for i in range(len(rom)) if rom[i] != new[i]]))
    return path


def keys_file(frames):
    path = os.path.join(OUT, 'taps_%d.keys' % frames)
    with open(path, 'w', newline='\n') as f:
        f.write('gba-input v1\n')
        taps = [(at, 8 if n % 5 == 4 else 1)        # Start or A
                for n, at in enumerate(range(100, 5700, 40))]
        taps += [(6000, 8), (6100, 0x20), (6200, 1)]     # Start, Left, A
        taps += [(at, 1) for at in range(6400, 16000, 60)]
        for at, key in taps:
            if at < frames:
                f.write('%d %03x\n%d 3ff\n' % (at, 0x3FF & ~key, at + 6))
    return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('rom')
    ap.add_argument('--recomp', default=os.environ.get('RECOMP', 'recomp'))
    ap.add_argument('--sav', default=os.path.join(ROOT, 'build', 'blank.sav'))
    ap.add_argument('--frames', default='7000,9000,12000,16000')
    ap.add_argument('--only', default=','.join([*EDITS, *BUILDERS]))
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    rom = open(a.rom, 'rb').read()
    frames = [int(x) for x in a.frames.split(',')]
    names = a.only.split(',')
    roms = {n: build(rom, n) for n in names}
    marks = sorted(frames)
    script = keys_file(marks[-1])

    def shot(name):                             # one run, a shot per mark
        base = os.path.join(OUT, name)
        out = base + '.ppm'
        shots = {n: '%s_%d.ppm' % (base, n) for n in marks}
        for path in shots.values():
            if os.path.exists(path):
                os.remove(path)
        sav = base + '.sav'
        with open(a.sav, 'rb') as src, open(sav, 'wb') as dst:
            dst.write(src.read())
        extra = (['--dump-at', ','.join(map(str, marks[:-1]))]
                 if marks[:-1] else [])
        run = subprocess.run(
            [*command(a.recomp), 'frames', roms[name], '--frames', str(marks[-1]),
             '--input', script, '--sav', sav, '--out', out, *extra],
            capture_output=True, text=True, timeout=1800)
        if run.returncode or not os.path.exists(out):
            raise SystemExit('recomp failed: %s' % (run.stdout + run.stderr))
        os.replace(out, shots[marks[-1]])
        for line in run.stdout.splitlines():
            if line.startswith('frames:'):
                n = int(line.split()[1])
                convert(shots[n])
                print('%-10s %6d  %s' % (name, n,
                                         line.split('hash: ')[1][:16]),
                      flush=True)

    with ThreadPoolExecutor(max(4, os.cpu_count() // 2)) as pool:
        list(pool.map(shot, names))


if __name__ == '__main__':
    main()
