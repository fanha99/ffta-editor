#!/usr/bin/env python3
"""Insert an instruction in the middle of the opening script and boot it.

usage: labels_test.py [--boot]

The round trips and refusals of the label pass are in script_roundtrip.py;
this checks the game agrees.  Each image comes with the control that gives it
power: the same insertion with numeric jumps, and the same archive with its
groups 2 bytes off alignment, which is what a rebuild without padding does to
the groups after an odd-sized one.
"""
import struct
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import testlib as t

sys.path.insert(0, t.ROOT)

from ffta.scene import cutscenes as cs                                       # noqa: E402
from ffta.scene import scriptasm as sa                                       # noqa: E402
from ffta.core.build import RomBuilder                                 # noqa: E402
from ffta.core.mgba import command

OPENING = 0x089A5E6C
FRAMES = (3600, 9000)


def insert(body, lens, at, line, labels=True):
    """The opening's text block with `line` before the item at offset `at`."""
    lines = sa.dumps(body, lens, labels=labels).splitlines()
    i = next(i for i, s in enumerate(lines) if s.startswith('%04X:' % at))
    lines.insert(i, line)
    return '[script 1:0 addr=0x%08X len=%d]\n%s\n' % (OPENING, len(body),
                                                     '\n'.join(lines))


def misaligned(rom, raw, body):
    """The rebuilt archive with every group base at 2 mod 4."""
    b = RomBuilder(rom)
    groups = [[] for _ in range(max(r['group'] for r in raw))]
    for r in raw:
        groups[r['group'] - 1].append(body if r['addr'] == OPENING
                                      else r['bytes'])
    def table(parts, gap=b''):
        offs, blob = [], b''
        for p in parts:
            offs.append(4 * len(parts) + len(gap) + len(blob))
            blob += p
        return struct.pack('<%dI' % len(offs), *offs) + gap + blob
    bodies = [table(g) for g in groups]
    bodies = [x + b'\xFF' * (-len(x) % 4) for x in bodies]
    archive = table(bodies, gap=b'\xFF\xFF')
    b.repoint(0x081223C0, b.alloc(archive, align=4), expect=cs.ARCHIVE)
    return b.result()


def boot(path, frames):
    p = subprocess.run([*command(t.RECOMP), 'frames', path, '--frames', str(frames),
                        '--demo'], capture_output=True, text=True, timeout=900)
    if 'hash:' not in p.stdout:
        return 'no frame'
    return p.stdout.split('hash:')[1].split()[0]


def main():
    rom = t.rom()
    lens = sa.lengths(rom)
    raw = cs.raw_scripts(rom)
    body = next(r['bytes'] for r in raw if r['addr'] == OPENING)
    # where the second child script starts: three child starts and the jump
    # over them all pass this point
    jumps = sa.jump_targets(body, lens)
    at = sorted(jumps.items())[1][1]
    images = {'original': rom}
    for name, line in (('wait0', 'wait 0'), ('wait255', 'wait 255')):
        images[name] = sa.apply(rom, insert(body, lens, at, line),
                                wipe=True)[0]
    images['numbers'] = sa.apply(
        rom, insert(body, lens, at, 'wait 0', labels=False), wipe=True,
        force=True)[0]
    grown = sa.loads('\n'.join(insert(body, lens, at, 'wait 0')
                               .splitlines()[1:]), lens)
    images['misaligned'] = misaligned(rom, raw, grown)

    t.check('the insertion is two bytes at +0x%04X, in the middle' % at,
            len(grown) == len(body) + 2 and 0 < at < len(body))
    t.check('labels give other bytes than numbers',
            images['wait0'] != images['numbers'])
    bases = lambda img: {g % 4 for g in cs.groups(img, cs.archive_base(img))}
    t.check('groups aligned after the rebuild', bases(images['wait0']) == {0})
    t.check('control: the misaligned image has them at 2 mod 4',
            bases(images['misaligned']) == {2})

    if '--boot' in sys.argv:
        paths = {}
        for name, img in images.items():
            paths[name] = t.work('shots', 'labels_%s.gba' % name)
            with open(paths[name], 'wb') as f:
                f.write(img)
        jobs = [(n, f) for n in images for f in FRAMES]
        with ThreadPoolExecutor(max_workers=8) as pool:
            got = dict(zip(jobs, pool.map(
                lambda j: boot(paths[j[0]], j[1]), jobs)))
        for job in jobs:
            print('     %-9s %5d  %s' % (job + (got[job],)))
        same = lambda n: [got[n, f] == got['original', f] for f in FRAMES]
        t.check('booted: wait 0 with labels matches the original',
                all(same('wait0')))
        t.check('booted: wait 255 is seen, so the inserted line runs',
                not all(same('wait255')))
        t.check('booted control: numeric jumps break it', not all(same('numbers')))
        t.check('booted control: misaligned groups break it',
                not all(same('misaligned')))
    t.finish()


if __name__ == '__main__':
    main()
