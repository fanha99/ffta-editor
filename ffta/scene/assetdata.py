"""The scene player's data that no other exporter writes, into an assets
folder.

    python -m ffta.scene.assetdata OUTDIR [--rom ROM]       (OUTDIR: assets)

`export(rom, folder)` writes folder/engine/, to be looked at (players read the
ROM or a workspace):

    opcodes.tsv, events.tsv         instruction lengths; which script and
                                    message bank an event has
    messages.tsv                    what dialogue.txt has no line for
    names.tsv, clan_names.tsv       names a message or the banner puts in
    job_colours.tsv                 the palettes a job is drawn in
    sprite_palettes.tsv             the palettes of the unit sprites
    sprites.json                    the OAM objects of every sprite picture
                                    and the first tile of each
    portraits.json                  where a portrait sits; portrait palettes
    skies.tsv, paths.tsv, sines.tsv
    palettes.tsv, tiles/*.png       the dialogue box and the mission banner
"""
import json
import os
import struct
import sys

from ffta.core.rompath import take_rom
from ffta.field import mapdata
from ffta.gfx import sprites
from ffta.gfx import spritewrite
from ffta.scene import cutscenes as cs
from ffta.scene import romdata
from ffta.strings import dialogue, dlgarc
from ffta.strings.messages import entry_slots

ENGINE = 'engine'
EVENTS = 234                    # entries of the event directory
NOTICE_SLOTS = (1, 2)           # slots of the text table the notices use
TILE_PALETTES = {'window': 'box', 'pointer': 'arrow', 'banner': 'banner0',
                 'icon6': 'icon', 'icon15': 'icon'}


def _write(path, header, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(''.join('\t'.join(map(str, r)) + '\n'
                        for r in [header, *rows]))


def _json(path, value):
    with open(path, 'w', newline='\n') as f:
        json.dump(value, f, separators=(',', ':'))


def _words(values):
    return ' '.join('%04X' % v for v in values)


def _events(data, out):
    base = cs.archive_base(data.rom)
    header = {}             # address -> the script of scripts.txt that has it
    for s in cs.raw_scripts(data.rom):
        header.setdefault(s['addr'], '%d:%d' % (s['group'], s['script']))
    rows = []
    for event in range(1, EVENTS):
        try:
            group, script, bank = data.entry(event)
            address = data.script_address(event)
        except (ValueError, IndexError):
            continue
        empty = address in cs.groups(data.rom, base)
        rows.append((event, group, script, bank,
                     '-' if empty else header[address]))
    _write(os.path.join(out, 'events.tsv'),
           ('event', 'group', 'script', 'bank', 'source'), rows)


def _messages(data, out):
    rom = data.rom
    dumped = {(e['archive'], e['bank'], e['index']): e['addr']
              for e in dialogue.editable(rom) if not e.get('empty')}
    story = dlgarc.archive_base(rom)
    banks = [('story', i, story + at) for i, at in
             enumerate(dlgarc.bank_offsets(rom, story))]
    banks += [('table', slot, data._u32(romdata.TEXT_TABLE + 4 * slot))
              for slot in NOTICE_SLOTS]
    rows = []
    for kind, bank, base in banks:
        lines = {addr: key[2] for key, addr in dumped.items()
                 if key[:2] == (kind, bank)}
        for index, offset in entry_slots(rom, base):
            if (kind, bank, index) in dumped:
                continue
            if base + offset in lines:          # slots that share a message
                rows.append((kind, bank, index, 'same', lines[base + offset]))
                continue
            try:
                found = data.message(kind, bank, index)
            except Exception:                   # not a message
                continue
            rows.append((kind, bank, index, 'bytes', found.hex()))
    _write(os.path.join(out, 'messages.tsv'),
           ('kind', 'bank', 'index', 'as', 'value'), rows)


def _names(data, out):
    rows = []
    for number in range(256):
        try:
            found = data.name(number)
        except (ValueError, IndexError, struct.error):
            continue
        if len(found) <= 64:
            rows.append((number, found.hex()))
    _write(os.path.join(out, 'names.tsv'), ('number', 'bytes'), rows)
    rows = []
    offers = {data.rom[romdata.OFFERS - romdata.B + i * romdata.OFFER]: i
              for i in range(256)}
    for name_index, offer in sorted(offers.items()):
        try:
            rows.append((name_index, data.offer_name(offer).hex()))
        except struct.error:
            continue
    rows.append(('mission', data.mission_name().hex()))
    _write(os.path.join(out, 'clan_names.tsv'), ('name_index', 'bytes'), rows)


def _sprites(data, out):
    pictures = {}
    for number in range(data.set_count()):
        folder = []
        every = [(a, frames) for a, frames in enumerate(data.actions(number))
                 if frames is not None]
        for k in (0, 1):
            every += [(a + sprites.LAYER * (k + 1), data.layers(number, a)[k])
                      for a, _ in every[:] if a < sprites.LAYER
                      and len(data.layers(number, a)) > k]
        for action, frames in every:
            listed = []
            for command, duration, dx, dy, flip_x, flip_y, picture in frames:
                entry = [command, duration]
                if picture is not None:
                    name = spritewrite._name(
                        picture[0] + data._bases()['tiles'],
                        picture[1] + data._bases()['oam'])
                    if name not in pictures:
                        # x, y, w, h and the first tile, which tells which
                        # pictures share pixels
                        tiles = data.object_tiles(picture)
                        pictures[name] = [[*p[:4], t] for p, t in zip(
                            data.pieces(number, picture), tiles)]
                    # frames.tsv names the picture of a SHOW frame only
                    if command != spritewrite.SHOW:
                        entry.append([name,
                                      min(p[0] for p in pictures[name]),
                                      min(p[1] for p in pictures[name])])
                listed.append(entry)
            folder.append((action, listed))
        pictures.setdefault('sets', []).append(
            {'actions': len(data.actions(number)), 'present': folder})
    _json(os.path.join(out, 'sprites.json'), pictures)


def _sprite_colours(data, out):
    own = 0
    for ident in range(128):
        own = max(own, data.special(ident)[2])
    rows = [('shared', i, _words(data.sprite_palette(False, i)))
            for i in range(3)]
    rows += [('own', i, _words(data.sprite_palette(True, i)))
             for i in range(own)]
    _write(os.path.join(out, 'sprite_palettes.tsv'),
           ('table', 'index', 'colours'), rows)


def _job_colours(data, out):
    rows = []
    number = 0
    while data.job(number) is not None:
        job = data.job(number)
        rows.append((number, job['bank'], job['portrait_palette']))
        number += 1
    _write(os.path.join(out, 'job_colours.tsv'),
           ('id', 'bank', 'portrait_palette'), rows)


def _portraits(data, out):
    places = []
    number = 0
    while True:
        try:
            _, left, top = data.portrait(number)
        except (ValueError, IndexError, struct.error):
            break
        places.append([left, top])
        number += 1
    colours = []
    while True:
        try:
            found = data.portrait_colours(len(colours))
        except (ValueError, IndexError, struct.error):
            break
        if found is None:
            break
        colours.append(found)
    _json(os.path.join(out, 'portraits.json'),
          {'places': places, 'colours': colours})


def _pictures(data, out):
    _write(os.path.join(out, 'skies.tsv'), ('sky', 'lines'),
           [(n, _words(data.sky(n))) for n in range(mapdata.SKIES)])
    first = data._u32(romdata.PATHS) // 4
    _write(os.path.join(out, 'paths.tsv'), ('path', 'tiles'),
           [(n, ' '.join('%d,%d' % t for t in data.path(n)))
            for n in range(first)])
    _write(os.path.join(out, 'sines.tsv'), ('sine',),
           [(v,) for v in data.sines()])
    _write(os.path.join(out, 'palettes.tsv'), ('name', 'colours'),
           [(name, _words(data.palette(name))) for name in romdata.PALETTES])
    counts = {}
    os.makedirs(os.path.join(out, 'tiles'), exist_ok=True)
    for name, palette in TILE_PALETTES.items():
        tiles = data.tiles(name)
        counts[name] = len(tiles) // 32
        mapdata._write_tiles(
            os.path.join(out, 'tiles', name + '.png'), tiles,
            struct.pack('<16H', *data.palette(palette)))
    _json(os.path.join(out, 'tiles', 'count.json'), counts)


def export(rom, outdir, only=None):
    """Write outdir/engine/; `only` names some of its steps, () none but the
    opcodes."""
    data = romdata.RomData(rom)
    out = os.path.join(outdir, ENGINE)
    os.makedirs(out, exist_ok=True)
    _write(os.path.join(out, 'opcodes.tsv'), ('opcode', 'length'),
           list(enumerate(data.lens)))
    for step in (_events, _messages, _names, _sprites, _sprite_colours,
                 _job_colours, _portraits, _pictures):
        if only is None or step in only:
            step(data, out)


def main(argv):
    rom_path, argv = take_rom(argv)
    if len(argv) != 1:
        print(__doc__)
        return 2
    with open(rom_path, 'rb') as f:
        rom = f.read()
    export(rom, argv[0])
    print('-> %s' % os.path.join(argv[0], ENGINE))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
