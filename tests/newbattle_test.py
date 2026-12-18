#!/usr/bin/env python3
"""A new battle mission, from the pub to the victory.

    python tests/newbattle_test.py [--boot]

--boot plays one (a few minutes): load a world map save, accept the mission in
Cyril's pub, start it from the town menu, knock out its one Goblin, and read the
done flag and the money from the game's RAM.  The same buttons on the original
ROM are the control.  The save gives the clan attack 999 so that one blow wins.
"""
import struct
import sys
from concurrent.futures import ThreadPoolExecutor

import testlib as t

import newbattle
import savefile
import textcodec as tc
import worldmap_data_boot as wm
from build import B, DEFS, DEF_REC, ENC_REC, ENCOUNTERS, RomBuilder
from ffta_lzss import decompress
from missions import MISSION, NAMES, STRIDE
from text import decode

GOBLIN = {'copy': [32, 1], 'level': 1, 'x': 10, 'y': 6}
SPEC = {'battles': [
    {'name': 'Night Raid',
     'description': 'A lone Goblin is loose@nin the streets of Cyril.',
     'location': 2, 'mission': {'gil': 2000, 'fee': 200},
     'encounter': {'template': 298, 'deploy': [[11, 6]], 'units': [GOBLIN]}},
    {'name': 'Second', 'location': 3},
]}
FIRST = 407                             # the mission the boot test plays
FEE = 300                               # 200 as written; Cyril charges half more
ATTACK = 999


def text_of(rom, ident):
    """Mission `ident`'s description, through the literal the game uses."""
    table = struct.unpack_from('<I', rom, newbattle.DESC_LITERAL - B)[0]
    o = table - B
    at = o + struct.unpack_from('<H', rom,
                                o + 2 * (ident - newbattle.DESC_FIRST))[0]
    header = struct.unpack_from('<H', rom, at)[0]
    body = decompress(rom, at + 2)[0] if header & 2 else rom[at + 2:at + 6]
    return tc.dumps(body)


def static(rom):
    b, made = newbattle.build(rom, SPEC)
    out = b.result()
    t.check('two battles take missions 407, 408, entries 171, 172 and '
            'encounters 443, 444',
            [(m['mission'], m['entry'], m['encounter']) for m in made]
            == [(407, 171, 443), (408, 172, 444)], made)

    def old_units(i, image):
        base = image.enc_base
        rec = bytes(image.buf[base - B + i * ENC_REC:][:ENC_REC])
        return image.get_units(i), rec[:4] + rec[8:]

    before = RomBuilder(rom)
    t.check('every shipped encounter reads the same from the moved table',
            all(old_units(i, b) == old_units(i, before)
                for i in range(1, 443)))
    goblin = b.get_units(443)
    t.check('the new encounter holds the unit asked for',
            len(goblin) == 1 and (goblin[0][3], goblin[0][5], goblin[0][6])
            == (1, 10, 6))
    name = struct.unpack_from('<I', out, NAMES - B + 4 * FIRST)[0]
    t.check('the name is written', decode(out, name) == 'Night Raid')
    t.check('the description is written',
            text_of(out, FIRST).startswith('A lone Goblin'))
    moved = struct.unpack_from('<I', out, newbattle.DESC_LITERAL - B)[0] - B
    size = newbattle.DESC_END - newbattle.DESC
    copy = bytearray(out[moved:moved + size])
    slots = 2 * (FIRST - newbattle.DESC_FIRST)
    was = rom[newbattle.DESC - B:newbattle.DESC_END - B]
    copy[slots:slots + 4] = was[slots:slots + 4]
    t.check('the moved description table keeps every shipped message',
            bytes(copy) == was)
    changed = t.diff_offsets(rom[:0x800000], out[:0x800000])
    allowed = [(MISSION + 407 * STRIDE, 2 * STRIDE),
               (DEFS + 171 * DEF_REC, 2 * DEF_REC), (NAMES + 4 * 407, 8)]
    stray = [o for o in changed if o >= 0x500000
             and not any(a - B <= o < a - B + n for a, n in allowed)]
    t.check('no other data record is touched', not stray,
            [hex(o) for o in stray[:5]])
    t.check('the original encounter table is left where it was',
            out[ENCOUNTERS - B:ENCOUNTERS - B + 443 * ENC_REC]
            == rom[ENCOUNTERS - B:ENCOUNTERS - B + 443 * ENC_REC])

    def refused(label, **change):
        spec = {'battles': [dict(SPEC['battles'][1], **change)]}
        try:
            newbattle.build(rom, spec)
        except ValueError:
            return t.check('refused: ' + label, True)
        return t.check('refused: ' + label, False)

    refused('a mission record in use', id=41)
    refused('a battle entry in use', entry=1)
    refused('a template that is not a battle', template=1)
    refused('an unknown key', locatoin=2)
    refused('a location out of range', location=31)
    refused('no name', name='')
    refused('setting the mission type', mission={'type': 1})


def keys():
    """Frame and button for the whole play-through."""
    a, down, start, left = wm.A, wm.DOWN, wm.START, wm.LEFT
    out = list(wm.LOAD)
    out += [(7300, a), (7700, a), (8300, down), (8360, a)]      # pub, missions
    out += [(f, a) for f in range(8800, 12401, 400)]            # accept
    out += [(12800, down), (12860, down), (12920, a)]           # leave
    out += [(13300, a), (13600, down), (13660, down), (13720, down), (13800, a)]
    out += [(f, a) for f in (14300, 14700, 15100, 15500, 16300)]  # deploy
    out += [(16900, start), (17350, a), (18000, a)]             # begin
    out += [(18700, down), (18800, a), (19100, a),              # action, fight
            (19600, left), (19750, a), (20100, a), (20600, a)]
    out += [(f, a) for f in range(21400, 23401, 400)]           # rewards
    return out


def boot(rom):
    # one battle only, so the pub offers one mission and the buttons find it
    new = newbattle.build(rom, {'battles': SPEC['battles'][:1]})[0].result()
    game = wm.Game(t.RECOMP, t.work('newbattle', 'x')[:-2])
    with open(t.new_game_save(), 'rb') as f:
        sav = wm.world_save(f.read())
    for i in range(6):
        sav = wm.poke(sav, savefile.UNIT + i * savefile.UNIT_STRIDE + 0x20,
                      ATTACK.to_bytes(2, 'little'))

    def play(item):
        name, image = item
        path = game.path(name + '.gba')
        with open(path, 'wb') as f:
            f.write(image)
        return name, game.peek(name, path, sav, keys(), 24000)

    with ThreadPoolExecutor(2) as pool:
        ram = dict(pool.map(play, (('original', rom), ('new', new))))
    if not t.check('both runs end where the game can save',
                   all(d is not None for d in ram.values())):
        return
    flag = savefile.MISSION_DONE_FLAG + FIRST

    def done(d):
        return d[savefile.FLAGS + flag // 8] >> (flag % 8) & 1

    money = struct.unpack_from('<I', ram['new'], savefile.MONEY)[0]
    t.check('the new mission is marked done after the battle', done(ram['new']))
    t.check('fee paid and reward received', money == 5000 - FEE + 2000, money)
    t.check('control: the original ROM has no such mission to finish',
            not done(ram['original']))


if __name__ == '__main__':
    rom = t.rom()
    static(rom)
    if '--boot' in sys.argv:
        boot(rom)
    t.finish()
