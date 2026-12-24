#!/usr/bin/env python3
"""A new battle mission, from the pub to the victory.

    python tests/newbattle_test.py [--boot]

--boot plays one (a few minutes): load a world map save, accept the mission in
Cyril's pub, start it from the town menu, knock out its one Goblin, and read the
done flag and the money from the game's RAM.  The same buttons on the original
ROM are the control.  The save gives the clan attack 999 so that one blow wins.
"""
import struct
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import testlib as t

from ffta.battle import actors
from ffta.battle import newbattle
from ffta.scene import newscene
from ffta import savefile
from ffta.scene import scriptasm
from ffta.battle import endings
from ffta import campaign
from ffta.ui import scenedata
from ffta.strings import textcodec as tc
import worldmap_data_boot as wm
from ffta.core.build import B, DEFS, DEF_REC, ENC_REC, ENCOUNTERS, RomBuilder
from ffta.core.ffta_lzss import decompress
from ffta.gamedata.missions import MISSION, NAMES, STRIDE
from ffta.strings.text import decode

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


# as FFTA Editor writes one: a copy of mission 41 stating its whole field, the
# unit a copy of one of encounter 298 with another job
WINDOW = {'name': 'From the window', 'description': 'A lone Goblin.',
          'template': 41, 'location': 2, 'mission': {'gil': 2000, 'fee': 200},
          'encounter': {'template': 298, 'map': 42, 'deploy': [[11, 6]],
                        'deploy_limit': 1, 'units': [
                            {'copy': [298, 0], 'job': 44, 'level': 1,
                             'x': 10, 'y': 6, 'facing': 3}]}}


# the scene FFTA Editor writes: two characters placed, one walking, two lines
SCENE_KEYS = [(14600, wm.A), (15100, wm.A)]     # one for each line
SCENE_LENGTH = 1100         # what it delays the battle by


def with_scene(rom):
    """The window's battle behind a scene made as the Scenes page makes one."""
    folder = t.work('newbattle', 'scene')
    original = t.exported(rom, 'newbattle', 'original')
    ws = type('WS', (), {'rom': rom, 'original': original,
                         'at': lambda self, rel: os.path.join(folder, rel)})()
    scenes = scenedata.Scenes(ws)
    key, text = scenes.new_file('Opening', 2, 'Hello!')
    scenes.write(key, text)
    new = scenedata.new_step
    steps = scenes.steps(key)[:-1] + [
        dict(new('place', 2), x=8, y=9),
        dict(new('place', 8), x=12, y=4, facing=2),
        new('camera', 2), new('say', 2, 'Marche here.'),
        dict(new('walk', 8), x=10, y=8, facing=1),
        dict(new('look', 2), other=8),
        new('say', 8, 'And Montblanc, kupo!')]
    scenes.write(key, scenes.with_steps(key, steps))
    return campaign.build(rom, {
        'scenes': [os.path.join(scenes.folder, key)],
        'new_battles': {'battles': [dict(WINDOW, event='Opening')]}},
        folder)[0].result()


def scene_keys():
    # the press at 18000, spent before the first turn's menu without a scene,
    # would open the move grid here
    return ([k for k in keys() if k[0] <= 13800] + SCENE_KEYS
            + [(f + SCENE_LENGTH, k) for f, k in keys()
               if 13800 < f <= 22600 and f != 18000])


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


def survive_static(rom):
    one = SPEC['battles'][1]
    spec = {'battles': [dict(one, name='A', survive={'turns': 3}),
                        dict(one, name='B', location=4,
                             survive={'turns': 2, 'unit': 2}),
                        dict(one, name='C', location=5,
                             survive={'turns': 3})]}
    b = RomBuilder(rom)
    newscene.add(b, ['end'], ['x'])
    made = newbattle.add(b, spec)
    out = b.result()
    events = [out[DEFS - B + m['entry'] * DEF_REC + 1] for m in made]
    t.check('equal survive rules share an event, different ones do not',
            events[0] == events[2] != events[1], events)
    table = struct.unpack_from('<I', out, 0x08009A20 - B)[0] - B
    shipped = 0x08A19970 - B
    t.check('every shipped event is kept, after a new scene too',
            out[table:table + 4 * 234] == rom[shipped:shipped + 4 * 234])
    moved = struct.unpack_from('<I', out, endings.ARCHIVE_LITERAL - B)[0]
    new, old = endings.read_triggers(out, moved), endings.read_triggers(rom)
    changed = [(bank, i) for bank in range(8) for i in range(len(old[bank]))
               if new[bank][i] != old[bank][i]]
    t.check('only the two groups taken have new triggers',
            sorted({i for _, i in changed}) == list(endings.GROUPS[:2]),
            changed)
    victory = events[0] + endings.WON
    t.check('3 turns in all: the victory scene as the 4th starts',
            new[3][endings.GROUPS[0]]
            == bytes([0x0B, 4, 1, 0, 0, 5, victory, 0, 0]))
    intro = [endings._cutscenes(b)[1][g - 1][-endings.SCRIPTS]
             for g in endings.GROUPS[:2]]
    dumps = ['\n'.join(scriptasm.dumps(s, scriptasm.lengths(rom)))
             if isinstance(scriptasm.dumps(s, scriptasm.lengths(rom)), list)
             else scriptasm.dumps(s, scriptasm.lengths(rom)) for s in intro]
    t.check('only a rule for Marche puts Marche on the map, for good',
            'place 2 11/6' not in dumps[0]
            and 'set_unit_bit 2 47 1' not in dumps[0]
            and 'place 2 11/6' in dumps[1]
            and 'set_unit_bit 2 47 1' in dumps[1])
    for label, rule in (('no turn count', {}), ('0 turns', {'turns': 0}),
                        ('an unknown survive key', {'turns': 1, 'x': 1})):
        try:
            newbattle.build(rom, {'battles': [dict(one, survive=rule)]})
            t.check('refused: ' + label, False)
        except ValueError:
            t.check('refused: ' + label, True)


def survive_keys():
    """To the battle, then Wait for every turn."""
    out = [k for k in keys() if k[0] <= 18000]
    for turn in range(5):
        f = 18800 + 1500 * turn
        out += [(f, wm.DOWN), (f + 60, wm.DOWN), (f + 140, wm.A),
                (f + 300, wm.A)]
    return out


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


FIGHT = 18700                   # the first press of the one attack in keys()


def won(game, name, path, sav, presses, at, fight, done):
    """peek() a play-through that should win.  The attack hits half the time,
    and the roll differs between emulators: after a miss, press everything from
    `fight` on a little later and play again."""
    for delay in (0, 40, 1, 13, 22, 7, 61, 80):
        late = [(f + delay if f >= fight else f, k) for f, k in presses]
        data = game.peek(name, path, sav, late, at)
        if data is None or done(data):
            break
    return data


# two goblins; the first, which the play-through attacks, has an id of its own
NAMED = 40
TWO = [dict(GOBLIN, id=NAMED), dict(GOBLIN, x=3, y=3)]


def pair(**ending):
    one = dict(SPEC['battles'][0], **ending)
    one['encounter'] = dict(one['encounter'], units=TWO)
    return one


def ending_static(rom):
    spec = {'battles': [pair(defeat=NAMED, protect=8)]}
    out = newbattle.build(rom, spec)[0].result()
    moved = struct.unpack_from('<I', out, endings.ARCHIVE_LITERAL - B)[0]
    new = endings.read_triggers(out, moved)
    group = endings.GROUPS[0]
    lost = endings.guard(bytes([endings.STANDING, 8]), endings.LOST)
    # the event number follows the test: compare up to it
    won = endings.guard(bytes([endings.STANDING, NAMED]), 0)[:-3]
    t.check('after an action: the loss is tested first, then the win',
            new[5][group].startswith(lost + won))
    low = newbattle.build(rom, {'battles': [
        pair(defeat={'unit': NAMED, 'hp': 50})]})[0].result()
    moved = struct.unpack_from('<I', low, endings.ARCHIVE_LITERAL - B)[0]
    t.check('defeat by HP tests the threshold',
            endings.read_triggers(low, moved)[5][group].startswith(
                bytes([endings.HP_AT_LEAST, NAMED, 50])))
    for label, ending in (
            ('a unit to defeat that is not there', {'defeat': 41}),
            ('protecting Marche', {'protect': 2}),
            ('one unit both ways', {'defeat': NAMED, 'protect': NAMED}),
            ('an HP threshold under 10', {'defeat': {'unit': NAMED, 'hp': 9}})):
        try:
            newbattle.build(rom, {'battles': [pair(**ending)]})
            t.check('refused: ' + label, False)
        except ValueError:
            t.check('refused: ' + label, True)


def unit_static(rom):
    def found(*units):
        one = dict(SPEC['battles'][0])
        one['encounter'] = dict(one['encounter'], units=[
            dict(GOBLIN, id=u, facing=f, x=10 - 2 * k)
            for k, (u, f) in enumerate(units)])
        out = newbattle.build(rom, {'battles': [one]})[0].result()
        return [(p[3][0], p[4]) for p in actors.unit_problems(rom, out)]

    t.check('the shipped ROM has no such unit to warn of',
            not actors.unit_problems(rom, rom))
    t.check('a judge as the only enemy is reported, beside another not',
            found((20, 0)) == [(20, 'judge')] and not found((20, 0), (1, 0)))
    t.check('front-only sets are invisible from behind, not from the front',
            found((30, 1), (83, 2)) == [(30, 'unseen'), (83, 'unseen')]
            and not found((30, 0), (83, 3)))
    t.check('full sets, the box and a generic unit are not reported',
            not found((13, 1), (40, 2), (82, 1), (1, 1)))
    t.check('an id with no record is reported', found((100, 0))
            == [(100, 'unseen')])


def boot(rom):
    # one battle only, so the pub offers one mission and the buttons find it
    new = newbattle.build(rom, {'battles': SPEC['battles'][:1]})[0].result()
    game = wm.Game(t.RECOMP, t.work('newbattle', 'x')[:-2])
    with open(t.new_game_save(), 'rb') as f:
        sav = wm.world_save(f.read())
    for i in range(6):
        sav = wm.poke(sav, savefile.UNIT + i * savefile.UNIT_STRIDE + 0x20,
                      ATTACK.to_bytes(2, 'little'))

    timed = newbattle.build(rom, {'battles': [
        dict(SPEC['battles'][0], survive={'turns': 3})]})[0].result()
    tough = sav
    for i in range(6):
        for off in (0x18, 0x1A, 0x22, 0x26):    # HP, its maximum, defences
            tough = wm.poke(tough, savefile.UNIT + i * savefile.UNIT_STRIDE
                            + off, (999).to_bytes(2, 'little'))

    flag = savefile.MISSION_DONE_FLAG + FIRST

    def done(d):
        return d[savefile.FLAGS + flag // 8] >> (flag % 8) & 1

    def play(item):
        name, image, save, presses, at, *fight = item
        path = game.path(name + '.gba')
        with open(path, 'wb') as f:
            f.write(image)
        if fight:               # this one should win
            return name, won(game, name, path, save, presses, at, fight[0],
                             done)
        return name, game.peek(name, path, save, presses, at)

    marche = newbattle.build(rom, {'battles': [
        dict(SPEC['battles'][0], survive={'turns': 2, 'unit': 2})]})[0].result()
    # Marche is already placed: close the notice, START, then Wait every turn
    alone = [k for k in keys() if k[0] <= 13800]
    alone += [(19550, wm.A), (20000, wm.START), (20400, wm.A)]
    for turn in range(5):
        f = 21500 + 1500 * turn
        alone += [(f, wm.DOWN), (f + 60, wm.DOWN), (f + 140, wm.A),
                  (f + 300, wm.A)]

    def ending(**rule):
        return newbattle.build(rom, {'battles': [pair(**rule)]})[0].result()

    with ThreadPoolExecutor(4) as pool:
        ram = dict(pool.map(play, (
            ('original', rom, sav, keys(), 24000),
            ('new', new, sav, keys(), 24000, FIGHT),
            ('window', newbattle.build(rom, {'battles': [WINDOW]})[0].result(),
             sav, keys(), 24000, FIGHT),
            ('scene', with_scene(rom), sav, scene_keys(),
             24000 + SCENE_LENGTH, FIGHT + SCENE_LENGTH),
            ('survive', timed, tough, survive_keys(), 26300),
            ('marche', marche, tough, alone, 31000),
            ('pair', ending(), tough, keys(), 24000),
            ('defeat', ending(defeat=NAMED), tough, keys(), 24000, FIGHT),
            ('protect', ending(protect=NAMED), tough, keys(), 24000))))
    if not t.check('both runs end where the game can save',
                   all(d is not None for d in ram.values())):
        return
    money = struct.unpack_from('<I', ram['new'], savefile.MONEY)[0]
    t.check('the new mission is marked done after the battle', done(ram['new']))
    t.check('fee paid and reward received', money == 5000 - FEE + 2000, money)
    t.check('a battle as the editor writes it is won too',
            done(ram['window']))
    t.check('and so is one that opens with a scene', done(ram['scene']))
    t.check('a survive battle is won by waiting', done(ram['survive']))
    t.check('Marche is placed and two of those turns win', done(ram['marche']))
    t.check('defeating the named unit wins, the other still standing',
            done(ram['defeat']) and not done(ram['pair']))
    t.check('a fallen unit to protect does not win',
            not done(ram['protect']))
    t.check('control: the original ROM has no such mission to finish',
            not done(ram['original']))


if __name__ == '__main__':
    rom = t.rom()
    static(rom)
    survive_static(rom)
    ending_static(rom)
    unit_static(rom)
    if '--boot' in sys.argv:
        boot(rom)
    t.finish()
