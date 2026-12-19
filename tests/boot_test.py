#!/usr/bin/env python3
"""Boot every modded image headlessly and compare it against the original.

This is the check the rest of the project cannot make.  `selftest.py` shows
the structures are internally consistent; only running the ROM shows the game
accepts them.  gba-recomp's CLI can do that without a window:

    recomp frames <rom> --frames N --out f.ppm

prints a frame hash plus boot diagnostics (DISPCNT, PC, mode, unhandled SWI
count) and writes the final frame.  That is enough to tell apart "booted and
drew the same thing", "booted and drew something different", and "died".

What a matching hash does and does not mean
-------------------------------------------
Encounter 20 is not reached during the opening, so an edit to it *should* be
invisible here: a matching hash means the ROM still boots, not that the edit
works.  The variant that matters is `full`, which moves the cutscene archive
and repoints the one literal that finds it.  The opening is driven by that
archive, so if the repoint were wrong the opening is where it would show.

A differing hash is not automatically a failure either - `full` deliberately
edits a script.  Read it with the diagnostics: a sane PC, zero unhandled SWIs
and a non-flat frame mean the game is running, whatever it is drawing.

Run:  python tests/boot_test.py "path/to/rom.gba" MODDIR [--frames N ...]
      python tests/boot_test.py ... --demo          deterministic Start/A taps
      python tests/boot_test.py ... --sav FILE      boot from a save
      python tests/boot_test.py ... --recomp "path/to/recomp.exe"

Pass --frames once per checkpoint: --frames 3600 --frames 9000.

For the `text` variant the verdict inverts: the edit changes dialogue, so a
hash equal to the original's means the changed text never reached the screen
and the run proves nothing.  Read DIFFERS as the pass there.
"""
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from research.make_mod import ORDER
from ffta.core.mgba import command
from ffta.core.ppm2png import convert

DEFAULT_FRAMES = [120, 600, 1200, 2400]
LINE = re.compile(
    r'frames:\s*(\d+)\s+hash:\s*(\w+)\s+dispcnt:\s*(\w+)\s+pc:\s*(\w+)\s+'
    r'mode:\s*(\w+)\s+unhandled_swis:\s*(\d+)')


def find_recomp(explicit=None):
    """--recomp, then $RECOMP, then whatever is on PATH."""
    if explicit:
        return explicit
    env = os.environ.get('RECOMP')
    if env:
        return env
    found = shutil.which('recomp')
    if found:
        return found
    raise SystemExit(
        'recomp not found. Get the gba-recomp CLI toolkit, then either put it\n'
        'on PATH, set $RECOMP to it, or pass --recomp /path/to/recomp.')


def run(recomp, rom, frames, ppm=None, demo=False, sav=None):
    cmd = [*command(recomp), 'frames', rom, '--frames', str(frames)]
    if ppm:
        cmd += ['--out', ppm]
    if demo:
        cmd += ['--demo']
    if sav:
        cmd += ['--sav', sav]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    m = LINE.search(out.stdout)
    if not m:
        return {'ok': False, 'raw': (out.stdout + out.stderr).strip()[:400]}
    return {'ok': True, 'frames': int(m.group(1)), 'hash': m.group(2),
            'dispcnt': m.group(3), 'pc': m.group(4), 'mode': m.group(5),
            'swis': int(m.group(6))}


def main(argv):
    rom = argv[1]
    moddir = argv[2]
    rest = argv[3:]
    recomp = None
    frames = []
    demo = False
    sav = None
    i = 0
    while i < len(rest):
        if rest[i] == '--recomp':
            recomp = rest[i + 1]; i += 2
        elif rest[i] == '--frames':
            frames.append(int(rest[i + 1])); i += 2
        elif rest[i] == '--sav':
            sav = rest[i + 1]; i += 2
        elif rest[i] == '--demo':
            demo = True; i += 1
        else:
            raise SystemExit('unknown argument %r' % rest[i])
    recomp = find_recomp(recomp)
    frames = frames or DEFAULT_FRAMES
    shots = os.path.join(moddir, 'shots')
    os.makedirs(shots, exist_ok=True)

    # ORDER comes from make_mod so this list cannot fall behind the builder;
    # it silently skipped `textnull` and `text` when it was written out here.
    images = [('original', rom)]
    for name in ORDER:
        p = os.path.join(moddir, name + '.gba')
        if os.path.exists(p):
            images.append((name, p))

    print('recomp: %s' % recomp)
    print('%d image(s), frame counts %s%s%s\n'
          % (len(images), frames, '  demo input' if demo else '',
             ('  save ' + os.path.basename(sav)) if sav else ''))

    base = {}
    bad = []
    for name, path in images:
        print('%-9s %s' % (name, os.path.basename(path)))
        for n in frames:
            ppm = os.path.join(shots, '%s_%d.ppm' % (name, n))
            r = run(recomp, path, n, ppm, demo=demo, sav=sav)
            if not r['ok']:
                print('    %5d  NO OUTPUT: %s' % (n, r['raw']))
                bad.append('%s@%d' % (name, n))
                continue
            png, st = convert(ppm)
            if name == 'original':
                base[n] = r
                verdict = 'baseline'
            else:
                same = r['hash'] == base[n]['hash']
                verdict = 'same as original' if same else 'DIFFERS from original'
            flags = []
            if r['swis']:
                flags.append('%d unhandled SWI' % r['swis'])
            if st['flat']:
                flags.append('FLAT FRAME')
            if r['mode'] != base.get(n, r)['mode']:
                flags.append('cpu mode %s' % r['mode'])
            print('    %5d  hash %s  dispcnt %s  pc %s  colours %3d  %s%s'
                  % (n, r['hash'], r['dispcnt'], r['pc'],
                     st['distinct_colours'], verdict,
                     ('  [' + ', '.join(flags) + ']') if flags else ''))
            if flags:
                bad.append('%s@%d' % (name, n))
        print()

    print('=' * 72)
    if bad:
        print('Suspect: %s' % ', '.join(sorted(set(bad))))
        print('A FLAT FRAME or an unhandled SWI means the image did not boot.')
        return 1
    print('Every image booted: no unhandled SWIs, no flat frames.')
    print('Frames are in %s (PPM + PNG).' % shots)
    return 0


if __name__ == '__main__':
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv))
