#!/usr/bin/env python3
"""Boot-test world map edits, and read the world map state back out of the game.

    python tests/worldmap_data_boot.py <rom> <recomp.exe> [case ...]

Cases: days, facility, clans (default: all).  Everything is written under
build/D3/boot/; <rom> is never modified.

It needs a save that loads onto the world map, so it first has the game write
a new-game one (`savefile.py newgame`).  To read RAM back it uses the same
hook: on L+R+Select the game saves slot 0 and draws the flash on screen, so a
run can end with the day counter, the party's slot and the five wandering-clan
records as the game itself holds them.
"""
import os
import struct
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools'))

import savefile
from ppm2png import convert

OUT = 'build/test/worldmap_boot'
TOOLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools')

A, B_, SELECT, START = 0x001, 0x002, 0x004, 0x008
RIGHT, LEFT, UP, DOWN, R, L = 0x010, 0x020, 0x040, 0x080, 0x100, 0x200
DUMP = L | R | SELECT

# Start at the title, Load, slot 1, and on to the world map with its notices
LOAD = [(4000, START)] + [(f, A) for f in range(4300, 6600, 300)]
# from a world_save: cursor one path down, go there, then A to the end
TRAVEL_KEYS = (LOAD + [(f, DOWN) for f in range(6900, 7060, 20)] + [(7300, A)]
               + [(f, A) for f in range(8700, 9200, 120)])

DAY, MONTH, SLOT_NOW, STEP = 0x2FBB, 0x2FBA, 0x1F69, 0x2190
CLANS = 0x2E34


def keys_file(path, presses):
    with open(path, 'w', newline='\n') as f:
        f.write('gba-input v1\n')
        for frame, key in presses:
            f.write('%d %03x\n%d 3ff\n' % (frame, 0x3FF & ~key, frame + 6))


class Game:
    def __init__(self, recomp, outdir):
        self.recomp, self.out = recomp, outdir
        os.makedirs(outdir, exist_ok=True)

    def path(self, name):
        return os.path.join(self.out, name)

    def frames(self, name, rom, sav, presses, marks):
        """One run to the last of `marks`, leaving name_F.ppm and .png for
        each; returns {F: ppm bytes}."""
        marks = sorted(marks)
        files = {f: self.path('%s_%d.ppm' % (name, f)) for f in marks}
        for path in files.values():
            if os.path.exists(path):
                os.remove(path)
        extra = (['--dump-at', ','.join(map(str, marks[:-1]))]
                 if marks[:-1] else [])
        self.frame(name, rom, sav, presses, marks[-1], extra)
        os.replace(self.path(name + '.ppm'), files[marks[-1]])
        os.replace(self.path(name + '.png'), files[marks[-1]][:-3] + 'png')
        out = {}
        for f, path in files.items():
            if f != marks[-1]:
                convert(path)
            with open(path, 'rb') as shot:
                out[f] = shot.read()
        return out

    def frame(self, name, rom, sav, presses, frames, extra=()):
        """Run `frames` frames and leave name.ppm and name.png."""
        keys_file(self.path(name + '.keys'), presses)
        with open(self.path(name + '.run.sav'), 'wb') as f:
            f.write(sav)
        ppm = self.path(name + '.ppm')
        if os.path.exists(ppm):
            os.remove(ppm)
        run = subprocess.run(
            [self.recomp, 'frames', rom, '--frames', str(frames), '--input',
             self.path(name + '.keys'), '--sav', self.path(name + '.run.sav'),
             '--out', ppm, *extra], capture_output=True, text=True,
            timeout=900)
        if not os.path.exists(ppm):
            raise SystemExit('recomp failed: %s' % (run.stdout + run.stderr))
        convert(ppm)
        with open(ppm, 'rb') as f:
            return f.read()

    def peek(self, name, rom, sav, presses, at):
        """The save data the game holds at frame `at` (None if it did not
        save: the hook only runs from the main loop)."""
        with open(rom, 'rb') as f:
            hooked = savefile.dumper(f.read())
        gba = self.path(name + '.hook.gba')
        with open(gba, 'wb') as f:
            f.write(hooked)
        shot = self.frame(name + '.peek', gba, sav,
                          list(presses) + [(at, DUMP)], at + 400)
        found = savefile.newest(savefile.decode_frame(shot))
        best = found.get(0)
        return bytes(best.data) if best and not best.error else None

    def new_save(self, rom):
        path = self.path('newgame.sav')
        if not os.path.exists(path):
            subprocess.run(
                [sys.executable, os.path.join(TOOLS, 'savefile.py'),
                 'newgame', rom, path, '--recomp', self.recomp], check=True,
                capture_output=True)
        with open(path, 'rb') as f:
            return f.read()


def poke(sav, offset, data):
    """Slot 0 of a save with bytes replaced and the checksum redone."""
    copy = savefile.newest(sav)[0]
    d = copy.data
    d[offset:offset + len(data)] = data
    return savefile.rebuild(sav, copy, d)


def world_save(sav):
    """A new-game save moved on to an open world map: day 1 of month 1, Cyril
    in slot 18 with the party on it, Sprohm in 19, Giza Plains in 20."""
    for loc, slot in ((2, 18), (3, 19), (8, 20)):
        record = 0x2CC0 + 12 * (loc - 1)
        sav = poke(sav, record + 1, [1])            # placed
        sav = poke(sav, record + 3, [slot])
    for offset, value in ((SLOT_NOW, 18), (0x2E54, 18), (MONTH, 1), (DAY, 1)):
        sav = poke(sav, offset, [value])
    return sav


def clan_records(data):
    """The five 6-byte wandering-clan records."""
    out = []
    for i in range(5):
        b = data[CLANS + 6 * i:CLANS + 6 * i + 6]
        if b[0] & 7:
            out.append({'id': b[0] & 7,
                        'behaviour': (b[0] >> 6) | (b[1] & 3) << 2,
                        'goal_slot': b[1] >> 2 & 31,
                        'slot': b[2] & 31,
                        'announce': b[2] >> 5 & 1,
                        'leaving': b[2] >> 6 & 1,
                        'home_ref': b[2] >> 7 | (b[3] & 127) << 1,
                        'days_left': b[5] >> 1,
                        'hidden': b[1] >> 7})
    return out


def apply_edit(rom, outdir, name, edits):
    """Write TSVs holding only `edits` and apply them.  edits: {file: text}."""
    d = os.path.join(outdir, name + '.tsv.d')
    os.makedirs(d, exist_ok=True)
    for table, text in edits.items():
        with open(os.path.join(d, table + '.tsv'), 'w', newline='\n') as f:
            f.write(text)
    out = os.path.join(outdir, name + '.gba')
    subprocess.run([sys.executable, os.path.join(TOOLS, 'worldmap.py'), rom,
                    'apply', d, out], check=True)
    return out


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    rom, recomp = argv[0], argv[1]
    cases = argv[2:] or ['days', 'facility', 'clans']
    game = Game(recomp, OUT)
    sav = world_save(game.new_save(rom))
    import worldmap_data_cases as cases_module
    # the cases write differently named files, so they can boot side by side
    with ThreadPoolExecutor(max_workers=3) as pool:
        failed = sum(pool.map(
            lambda n: getattr(cases_module, 'case_' + n)(game, rom, sav),
            cases))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.modules.setdefault('worldmap_data_boot', sys.modules[__name__])
    sys.exit(main(sys.argv[1:]))
