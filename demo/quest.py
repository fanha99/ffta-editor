#!/usr/bin/env python3
"""A test quest that writes back everything the tools can write.

    python demo/quest.py <out.ips | out.bps | out.gba> [work folder]

The quest, both halves from the pub in any town:

  "Bip va Na"   accept, then choose it in the town menu: on a new map, drawn
                from the demo's own pictures, two new characters talk; the
                reward is a mission item, "Kep Toc Na".
  "Tra Kep Toc" a dispatch mission listed once the first is done; it takes the
                item and pays "Dao BipNa", a knife that teaches a new spell,
                "Sao Bang BN".  Juggler (moogle) now has no job requirement:
                make Montblanc one and equip the knife.

The scene plays a tune of its own, and the spell is a meteor turned blue.  The
other write tools each make one small change, listed in extras(); those are
read back from the image, not looked at in the game.  The work folder (default
build/quest) gets the PNGs, MIDI and spreadsheets used.
"""
import csv
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..'))

from ffta.core.rompath import take_rom
from ffta.battle import ai
import art
from ffta.sound import audio
from ffta.strings import dialogue
from ffta.battle import laws
import make
from ffta.field import mapdata
from ffta.battle import newbattle
from ffta.scene import newscene
from ffta.field import picmap
from ffta.gfx import portraits as P
from ffta.gfx import screens_export
from ffta.gfx import screens_import
from ffta.gfx import spritewrite
from ffta.gfx.spells import assets as spells
from ffta.gfx import sprites as sp
from ffta.gamedata import stats
from ffta.strings import textcodec as tc
from ffta.gamedata import worldmap
from ffta.core.arcfmt import OffsetArchive
from ffta.core.build import B, RomBuilder
from ffta.core.literals import pointers_to
from ffta.sound.midisong import add_song
from ffta.gfx.screens_gba import read_indexed, write_indexed
from ffta.strings.text import pointer_table

UI_NAMES, UNIT_NAMES = 0x085567F0, 0x08526680
NAME_TABLE = 0x085516D0
RACE_LISTS, MOOGLE = 0x0851BA84, 5
GRANTS, GRANT_STRIDE = 0x08520080, 0x14
ABILITIES, ABILITY_STRIDE = 0x0855187C, 0x1C

# what is taken: all unused by the shipped game
ABILITY = 37                    # a dummy action
GRANT = 214                     # a grant record no item names
ENTRY = 51                      # Juggler's empty learn-list entry
MISSION_ITEM = 11               # "Friend Pin", which no mission gives
# and what is changed
KNIFE = 81                      # Zorlin Shape, sold nowhere, no mission's prize
JUGGLER = 40
FIRE, FIRAGA_ENTRY = 23, 25
SPELL_ANIMATION = 305           # Meteorite's
SPELL_PALETTE = '0x088EBA98'    # which only it uses
SONG, SONG_VOICES = 1, 24       # an empty slot; the scene's usual music

A, B_DONE = 407, 408            # the two missions' records
ITEM_CODE = 375 + MISSION_ITEM
DONE_FLAG = 0x2FF + A

# name, sprite set, portrait, design, face
CAST = (('Bip', 112, 86, art.BIP, art.bip_face),
        ('Na', 117, 102, art.NA, art.na_face))
BIP, NA = 95, 96                # special unit ids add_specials() gives
JOB = 2                         # an ordinary human job

# speaker, text ("@n" breaks the line)
TALK = (
    (BIP, 'Ban den roi! Minh la@nBip, con day la Na.'),
    (NA, 'Na lam mat cai kep@ntoc o quan ruou...'),
    (BIP, 'No day roi! Nam ngay@ntrong bui hoa.'),
    (NA, 'Ban mang no ve quan@nruou giup minh nhe.'),
    (BIP, 'Ho se tra cong cho@nban. Mot mon do hay!'),
)

SCENE = ['setmap {MAP}', 'maptype 1', 'load_units',
         'place %d 6/9 0 0/2 0' % BIP, 'place %d 10/7 2 0/2 0' % NA,
         'camera 136 284 1 0', 'bgm {BGM}', 'volume 100 1 1',
         'brightness 19 60 100', 'wait 60',
         'walk_by %d 2 0 0 0 256' % BIP, 'wait 30',
         '{TALK}', 'wait 30',
         # the two leave: an actor still there counts as a unit sent in
         'remove_actor %d' % BIP, 'remove_actor %d' % NA,
         # the battle: there is no 'give' instruction, the item is its reward
         *newscene.BATTLE, 'end']


def name(b, table, index, text):
    b.set_u32(table + 4 * index, b.alloc(tc.loads(text + '@0')))


def add_ui_names(b, texts):
    """Append strings to the 'ui' name table: it moves, and every literal that
    holds its address follows.  Returns the new ids."""
    count = len(pointer_table(b.src, UI_NAMES))
    table = bytearray(b.buf[UI_NAMES - B:UI_NAMES - B + 4 * count])
    for text in texts:
        table += struct.pack('<I', b.alloc(tc.loads(text + '@0')))
    moved = b.alloc(bytes(table))
    for literal, _, _ in pointers_to(b.src, UI_NAMES, UI_NAMES + 4)[0]:
        b.repoint(literal, moved, expect=UI_NAMES)
    return list(range(count, count + len(texts)))


def face_picture(rom, folder, who, face, draw):
    """(palette of the game, colour numbers) of a character's new portrait."""
    _, (w, h) = P.pixels(rom, face)
    palette_index, colours = make.character_palette(rom, face)
    rows = [[0 if v is None else 1 + make.nearest(colours, art.FACE[v])
             for v in line] for line in draw(w, h)]
    shown = read_indexed(make.picture(folder, who.lower() + '_face', rows,
                                      [(0, 0, 0)] + colours))[0]
    return palette_index, shown


def characters(b, rom, folder):
    """Two new special units with their own sprites and portraits."""
    unit_pal = sp.palette(rom, sp.bases(rom)['palettes'], 0)
    frames = OffsetArchive(rom, P.PORTRAITS)
    taken = {rom[0x085273D8 - B + i * 14] for i in range(2, 0x5F)}
    spare = [i for i in range(make.NAMES - 1, 2, -1) if i not in taken]
    faces, records = {}, []
    for n, (who, sprite_set, face, design, draw) in enumerate(CAST):
        four = [read_indexed(make.picture(folder, '%s%d' % (who.lower(), k),
                                          rows, unit_pal))[0]
                for k, rows in enumerate(art.sprites(design))]
        spritewrite.new_set(b, sprite_set, make.DONOR, four)

        where = P.pixels(rom, face)[0]
        palette_index, shown = face_picture(rom, folder, who, face, draw)
        tiles = bytearray(len(P.portrait_tiles(rom, frames, face)[0]))
        for x, y, off in where:
            if shown[y][x]:
                tiles[off] = 0x60 + shown[y][x]
        faces[face] = bytes(tiles)

        name(b, NAME_TABLE, spare[n], who)
        records.append(dict(
            name_id=spare[n], job=JOB, start_job=JOB, second_job=0,
            sprite=sprite_set, water_sprite=sprite_set, palette_bank=0,
            custom_palette=0, enemy_palette_bank=0, enemy_custom_palette=0,
            portrait=face, portrait_palette=palette_index,
            portrait_palette_enemy=palette_index))
    b.rebuild_portraits(faces)
    assert stats.add_specials(b, records) == [BIP, NA]


def weapon(b):
    """A knife teaching a new spell to Jugglers, and the item handed in."""
    spell_name, = add_ui_names(b, ['Sao Bang BN'])

    fire = ABILITIES + FIRE * ABILITY_STRIDE - B
    spell = ABILITIES + ABILITY * ABILITY_STRIDE
    b.write(spell, bytes(b.buf[fire:fire + ABILITY_STRIDE]))
    b.set_u16(spell, spell_name)
    stats.edit(b, 'abilities', ABILITY, power=55, mp=8, range=4, area=5,
               area_vertical=3, animation=SPELL_ANIMATION)

    moogle = b.u32(RACE_LISTS + 4 * MOOGLE)
    human = b.u32(RACE_LISTS + 4)
    text_like = b.u16(human + 8 * FIRAGA_ENTRY + 2)     # description id
    b.write(moogle + 8 * ENTRY,
            struct.pack('<HHHBB', spell_name, text_like, ABILITY, 1, 10))

    record = bytearray(GRANT_STRIDE)
    record[:4] = 1, 0, JUGGLER, ENTRY
    b.write(GRANTS + GRANT * GRANT_STRIDE, bytes(record))
    stats.edit(b, 'items', KNIFE, grant=GRANT, attack=45, magic=12,
               element=1)
    name(b, UNIT_NAMES, KNIFE + 123, 'Dao BipNa')
    name(b, UNIT_NAMES, 0x1F2 + MISSION_ITEM, 'Kep Toc Na')
    stats.edit(b, 'jobs', JUGGLER, requirement=0)


def cell(folder, sheet, row, column, value):
    """Change one cell of a dumped spreadsheet: the data row `row`, from 0."""
    path = os.path.join(folder, sheet + '.tsv')
    with open(path, encoding='utf-8-sig', newline='') as f:
        rows = list(csv.reader(f, delimiter='\t', quoting=csv.QUOTE_NONE))
    if column not in rows[0]:               # spells' optional "hue"
        rows[0].append(column)
    at = rows[0].index(column)
    changed = rows[1 + row]
    changed += [''] * (at + 1 - len(changed))
    changed[at] = str(value)
    with open(path, 'w', encoding='utf-8', newline='') as f:
        f.writelines('\t'.join(r) + '\n' for r in rows)


def tune(path):
    """A short rising figure as a format 0 MIDI file."""
    track = bytearray(b'\x00\xc0\x00')
    for note in (60, 64, 67, 72, 67, 64, 62, 65, 69, 74, 69, 65):
        track += bytes([0, 0x90, note, 90, 24, 0x80, note, 0])
    track += b'\x00\xff\x2f\x00'
    with open(path, 'wb') as f:
        f.write(b'MThd' + struct.pack('>IHHH', 6, 0, 1, 24) +
                b'MTrk' + struct.pack('>I', len(track)) + bytes(track))


def title_mark(b, rom, folder):
    """Fill one 8x8 tile of the title picture with its brightest colour."""
    store = screens_export.Store(rom)
    pic = next(p for p in screens_export.pictures(rom)
               if p.name == 'title/picture')
    rows = [list(r) for r in screens_export.render_picture(store, pic)]
    colours = screens_export.colours(rom, pic.pal)
    for y in range(8, len(rows) - 8, 8):
        used = {rows[y + j][8 + i] for i in range(8) for j in range(8)}
        if len(used) > 1:
            break
    best = max(used - {0}, key=lambda c: sum(colours[c]))
    for j in range(8):
        rows[y + j][8:16] = [best] * 8
    write_indexed(os.path.join(folder, pic.name + '.png'), rows, colours, [0])
    _, changed = screens_import.apply(rom, folder, builder=b)
    assert changed == [pic.name]


def extras(b, rom, folder):
    """One edit through each remaining write tool.  Returns the story lines to
    rewrite, which go into the archive the scene moves."""
    sheets = os.path.join(folder, 'sheets')

    # recruit pools, clan levels and gifts
    out = os.path.join(sheets, 'stats')
    stats.dump(rom, out)
    cell(out, 'recruits', 1, 'weight', 55)
    cell(out, 'clan_levels', 1, 'discount', 5)
    cell(out, 'clan_gifts', 0, 'count', 2)
    stats.apply(b, out)

    # laws: the first day of the second law calendar
    out = os.path.join(sheets, 'laws')
    laws.dump(rom, out)
    cell(out, 'law_sets', 1, 'day1', 20)
    laws.apply(b, out)

    # world map: Sprohm gets a card keeper
    out = os.path.join(sheets, 'worldmap')
    worldmap.dump_tables(rom, out)
    cell(out, 'facilities', 1, 'card keeper', 1)
    worldmap.apply_tables(b, out)

    # AI: one dice roll
    out = os.path.join(sheets, 'ai')
    ai.dump(rom, out)
    cell(out, 'ai_gates', 0, 'chance', 12)
    ai.apply(b, out)

    # spell colours: the meteor turns blue
    out = os.path.join(sheets, 'spells')
    spells.dump(rom, out)
    with open(os.path.join(out, 'palettes.tsv'), encoding='utf-8-sig') as f:
        row = [line.split('\t')[0] for line in f][1:].index(SPELL_PALETTE)
    cell(out, 'palettes', row, 'hue', 200)
    spells.apply(b, out)

    # menu pictures
    title_mark(b, rom, os.path.join(folder, 'screens'))

    # music
    midi = os.path.join(folder, 'tune.mid')
    tune(midi)
    add_song(b, midi, SONG, voices=SONG_VOICES)

    # a line of the opening, "Then let's get this snowball fight started!"
    path = os.path.join(folder, 'dialogue.txt')
    with open(path, 'w', encoding='utf-8') as f:
        f.write('[story 1:14 flags=30 comp=0]\n'
                'Nem tuyet thoi nao!@nDa san sang chua?@a@c@0\n')
    plan = dialogue.plan(rom, path, 'always')
    assert plan['arc'] and not plan['refused']
    return plan['arc']


def battles(map_id, event):
    """The newbattle.py spec of the two missions."""
    offer = dict(rank=1, month=0, days_listed=0, days_limit=0, fee=200,
                 recruit_pool=0, reward_item2=0, reward_card1=255,
                 reward_card2=255, wait_after_win=0, wait_after_loss=0)
    return {
        'battles': [{
            'name': 'Bip va Na', 'id': A, 'event': event,
            'description': 'Hai nguoi la dang doi@no khu vuon sau pho.',
            'mission': dict(offer, reward_item1=ITEM_CODE, gil=0),
            'encounter': {'template': 298, 'map': map_id,
                          'deploy': [[11, 6]], 'units': [
                              {'copy': [32, 1], 'level': 1, 'x': 10, 'y': 6}]},
        }],
        'dispatches': [{
            'name': 'Tra Kep Toc', 'id': B_DONE,
            'description': 'Mang Kep Toc Na ve@nquan ruou de nhan thuong.',
            'mission': dict(offer, reward_item1=KNIFE, gil=1000,
                            cond1_flag=DONE_FLAG, cond1_value=1,
                            need_item1=MISSION_ITEM, need_item2=0,
                            need_skill=0, need_job=0, fail_job=0, fail_item=0,
                            done_mode=1, done_amount=1, dispatch_score=1,
                            flags=0x10),
        }]}


def missions(b, map_id, event):
    return newbattle.add(b, battles(map_id, event))


def build(rom, folder):
    art_dir = os.path.join(folder, 'art')
    os.makedirs(art_dir, exist_ok=True)
    b = RomBuilder(rom)

    path = make.picture(art_dir, 'map', art.garden(),
                        [(0, 0, 0)] + art.GARDEN[1:])
    data = picmap.map_data(picmap.read_png(path), art.AREA)
    map_id, = mapdata.add_maps(b, [data])

    # edits in place come before what moves a table
    lines_edited = extras(b, rom, folder)
    characters(b, rom, art_dir)
    weapon(b)

    says = ['message {%d} %d 0' % (n, who) for n, (who, _) in enumerate(TALK)]
    lines = []
    for line in SCENE:
        lines += says if line == '{TALK}' else [
            line.replace('{MAP}', str(map_id)).replace('{BGM}', str(SONG))]
    event = newscene.add(b, lines, [text for _, text in TALK],
                         edits=lines_edited)

    missions(b, map_id, event)
    return b


def main(argv):
    rom_path, argv = take_rom(argv)
    if len(argv) not in (1, 2):
        print(__doc__)
        return 2
    out = argv[0]
    folder = argv[1] if len(argv) > 1 else os.path.join('build', 'quest')
    ext = out.lower().rsplit('.', 1)[-1]
    if ext not in ('ips', 'bps', 'gba'):
        raise SystemExit('the output must be .ips, .bps or .gba')
    if os.path.exists(out) and os.path.samefile(out, rom_path):
        raise SystemExit('refusing to write over the ROM')
    with open(rom_path, 'rb') as f:
        rom = f.read()
    b = build(rom, folder)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, 'wb') as f:
        f.write(b.result() if ext == 'gba' else b.patch(ext))
    print('%s written' % out)
    print(b.summary())
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
