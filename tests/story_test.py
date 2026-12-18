#!/usr/bin/env python3
"""Claims about recruitment, clan skills, bank 61 and renamed opcodes.

    python tests/story_test.py [--boot]

Formats: docs/formats/game-data.md, text.md, scripts.md.  --boot shows that
`auto_advance` turns dialogue pages with no button pressed.
"""
import struct
import sys

import testlib as t
import messages
import scriptasm

rom = t.rom()
B = 0x08000000


def u32(a):
    return struct.unpack_from('<I', rom, a - B)[0]


# ---- the script opcode `recruit` picks one mission per character
MISSIONS, MISSION = 0x0855AE4C, 0x46
pools = {m: rom[MISSIONS - B + m * MISSION + 0x35]
         for m in (0x179, 0x17B, 0x17C, 0x17E, 0x190)}
t.check('the five recruit missions draw from the five character pools',
        pools == {0x179: 150, 0x17B: 152, 0x17C: 154, 0x17E: 158,
                  0x190: 156}, pools)

BY = scriptasm.BY_NAME

text = scriptasm.dump_archive(rom)
who = sorted({int(line.split()[2]) for line in text.splitlines()
              if line.split()[1:2] == ['recruit']})
t.check('scripts call recruit for the five characters only',
        who == [4, 9, 10, 12, 94], who)

# ---- clan level: skill levels gained and shop discount, 10 bytes a level
LEVELS = 0x08527E62 - B
rows = [rom[LEVELS + n * 10:LEVELS + n * 10 + 10] for n in range(100)]
discount = [r[8] for r in rows]
t.check('the shop discount only grows with clan level, 0..50 percent',
        discount == sorted(discount) and discount[0] == 0
        and discount[-1] == 50 and all(r[9] == 0 for r in rows))

# ---- clan skill unlocks, 12 bytes: index, item, count, 8 required levels
UNLOCKS = 0x08528256 - B
rows = [rom[UNLOCKS + n * 12:UNLOCKS + n * 12 + 12] for n in range(64)]
t.check('64 unlock rows, numbered 0..63',
        [r[0] for r in rows] == list(range(64)))
t.check('every required skill level is at most 99',
        all(v <= 99 for r in rows for v in r[4:]))

# ---- bank 61: 24 lines per battle entry
STORY, ENTRIES = 0x089C1484, 0x08563A70 - B
sub = STORY + u32(STORY + 4 * 61)
have = set()
for k in range(26):
    bank = messages.read_bank(rom, STORY + u32(sub + 4 * k))[1]
    for j in range(10):
        if any(m.get('text', '') not in ('', '@a@c', '@a@c@0')
               for m in bank[24 * j:24 * j + 24]):
            have.add(10 * k + j + 1)
EVENTS = 0x08A19970 - B
uses = {i for i in range(1, 256)
        if rom[EVENTS + 4 * rom[ENTRIES + 12 * i + 1] + 2] == 61}
t.check('each block of bank 61 belongs to a battle entry that uses the bank',
        have and have <= uses and len(uses - have) == 2,
        (len(have), len(uses), sorted(have - uses)[:5]))

# ---- renamed opcodes keep their old names
t.check('old opcode names still assemble',
        all(BY[o] == BY[n] for o, n in (('ui_62', 'picture'),
                                        ('unit_result', 'recruit'),
                                        ('set_state_a4', 'auto_advance'))))

if '--boot' in sys.argv:
    import subprocess

    def image(ops):
        doc = scriptasm.dump_archive(rom)
        head, rest = doc.split('[script 1:0 ', 1)
        body, tail = rest.split('[script 1:1 ', 1)
        assert '01C9: wait 34\n' in body
        body = body.replace('01C9: wait 34\n', '01C9: wait 34\n' + ops, 1)
        out = scriptasm.apply(rom, head + '[script 1:0 ' + body
                              + '[script 1:1 ' + tail)
        return out[0] if isinstance(out, tuple) else out

    keys = t.work('story', 'stop.keys')     # taps to get in, then nothing
    with open(keys, 'w', newline='\n') as f:
        f.write('gba-input v1\n')
        for n, at in enumerate(range(100, 1550, 40)):
            mask = 0x3FF & ~(8 if n % 5 == 4 else 1)
            f.write('%d %03x\n%d 3ff\n' % (at, mask, at + 6))
    save = t.work('story', 'blank.sav')
    seen = {}
    for name, ops in (('plain', ''),
                      ('auto', 'set_flag 594 1\nauto_advance 90\n')):
        with open(t.work('story', name + '.gba'), 'wb') as f:
            f.write(image(ops) if ops else rom)
        with open(save, 'wb') as f:
            f.write(b'\xFF' * 0x10000)
        p = subprocess.run(
            [t.RECOMP, 'frames', t.work('story', name + '.gba'),
             '--frames', '4200', '--dump-at', '3400', '--input', keys,
             '--sav', save, '--out', t.work('story', name + '.ppm')],
            capture_output=True, text=True, timeout=900)
        for line in p.stdout.splitlines():
            if line.startswith('frames:'):
                seen[name, int(line.split()[1])] = line.split('hash:')[1].split()[:1]
    print(seen)
    t.check('with no input the dialogue stands still',
            seen['plain', 3400] == seen['plain', 4200] != [])
    t.check('auto_advance moves it on',
            seen['auto', 3400] != seen['plain', 3400])
t.finish()
