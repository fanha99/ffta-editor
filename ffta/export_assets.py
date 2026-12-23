"""Everything that is exported from a ROM, one function for all who want it:
`export` writes a workspace (ffta/workspace.py) and the assets/ folder of
extract_all alike.  Every PNG is indexed, with its clear colour marked.
"""
import contextlib
import io
import os
import struct

from ffta.battle import actors, ai, battles, laws, unitsheet
from ffta import playdata
from ffta.core.arcfmt import BASE, A7Archive
from ffta.field import mapdata, render_maps, tilesets
from ffta.gamedata import clanrules, learn, names, stats, worldmap
from ffta.gfx import banks, icons, portraits, screens_export, sheets, sprites
from ffta.gfx import spritewrite
from ffta.gfx.screens_gba import write_indexed
from ffta.gfx.spells import assets as spells
from ffta.scene import assetdata, cutscenes, effectfiles, numbers, scriptasm
from ffta.sound import audio, midisong
from ffta.strings import dialogue, dlgarc, font
from ffta.strings.messages import entry_slots

FONT_ROW = 32                       # glyphs across the font sheet
FONT_COLOURS = [(255, 0, 255), (0, 0, 0), (110, 110, 110), (190, 190, 190)]

# the steps of `export`; each can run by itself
STEPS = ('data tables', 'names', 'learn lists', 'laws', 'world map',
         'battle tables', 'units', 'AI rules', 'spell colours', 'scene numbers',
         'scene effects',
         'dialogue', 'scripts', 'portraits', 'screens', 'maps',
         'unit sprites', 'music',
         'map pictures', 'sprite sheets', 'piece banks', 'item icons',
         'sound samples', 'font', 'engine data', 'editor data',
         'play data', 'clan rules')

# what is exported to be looked at or read: no build takes a change of it
_READ_ONLY = ('spells/animations.tsv', 'screens/preview/', 'screens/index.json',
              'screens/banks/', 'icons/', 'font/', 'audio/', 'engine/')


def read_only(rel):
    """Whether the '/'-separated file of an export is for reference only."""
    parts = rel.split('/')
    return (rel.startswith(_READ_ONLY)
            or parts[0] == 'maps' and parts[-1] in ('picture.png',
                                                    'ground.png', 'props.png')
            or parts[0] == 'sprites' and parts[-1] == 'sprite.json')


def font_sheet(rom, outdir):
    """glyphs.png, every glyph at its number, and widths.tsv."""
    rows = [bytearray(FONT_ROW * font.W)
            for _ in range(-(-font.COUNT // FONT_ROW) * font.H)]
    for i in range(font.COUNT):
        x = i % FONT_ROW * font.W
        for y, line in enumerate(font.glyph(rom, i)):
            rows[i // FONT_ROW * font.H + y][x:x + font.W] = bytes(line)
    colours = FONT_COLOURS + [(0, 0, 0)] * 12
    write_indexed(os.path.join(outdir, 'glyphs.png'), rows, colours,
                  transparent=[0])
    with open(os.path.join(outdir, 'widths.tsv'), 'w', newline='\n') as f:
        f.write('glyph\twidth\n' + ''.join(
            '0x%03X\t%d\n' % (i, font.width(rom, i))
            for i in range(font.COUNT)))


def samples(rom, outdir):
    """The sound samples as WAV; returns how many."""
    sample_at = {}
    roots = {s['header']['voicegroup']
             for s in audio.songs(rom) if s['header']}
    for group in audio.walk_groups(rom, sorted(roots)).values():
        for voice in group['voices']:
            if voice['type'] in audio.PCM:
                found = audio.sample(rom, voice['a'])
                if found:
                    sample_at.setdefault(voice['a'], found)
    for at, found in sorted(sample_at.items()):
        audio.wav(os.path.join(outdir, 'sample_%08X.wav' % at), rom, found)
    return len(sample_at)


SMALL = 0x083B5A5C          # 'A7' archive: the menu pictures, 4x5 tiles
SMALL_SIZE = 4, 5
SIGNS = 52                  # from here on they are signs, not people
SOLDIER = 2                 # the one job whose menu picture is entry 0


def _tsv(path, header, rows):
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(''.join('\t'.join(map(str, r)) + '\n'
                        for r in [header, *rows]))


def menu_pictures(rom, outdir):
    """NNN.png, the small picture of the menus of sprite set NNN."""
    bases = sprites.bases(rom)
    table = sprites.u32(rom, spritewrite.ICON_PTRS[0]) - BASE
    small = A7Archive(rom, SMALL)
    soldier = portraits.job_records(rom)[SOLDIER]['sprite']
    colours = sprites.palette(rom, bases['palettes'], 0)
    wide, high = SMALL_SIZE
    for number in range(len(sprites.sprite_sets(rom, bases))):
        entry = rom[table + 2 * number]
        # entry 0 is the soldier's, and what a set without a picture names
        if entry >= min(SIGNS, small.count) or entry == 0 and number != soldier:
            continue
        data = small.decode(entry)
        if len(data) != wide * high * 32:
            continue
        rows = [bytearray(wide * 8) for _ in range(high * 8)]
        for k in range(wide * high):
            for p in range(64):
                byte = data[k * 32 + p // 2]
                rows[k // wide * 8 + p // 8][k % wide * 8 + p % 8] = \
                    byte >> 4 if p & 1 else byte & 15
        write_indexed(os.path.join(outdir, '%03d.png' % number), rows, colours,
                      transparent=[0])


def editor_data(rom, outdir):
    """Write outdir/engine/editor/: what the editor's window shows that no
    other file of an export says (ffta/ui/)."""
    out = os.path.join(outdir, assetdata.ENGINE, 'editor')
    os.makedirs(os.path.join(out, 'menu'), exist_ok=True)

    def tsv(name, header, rows):
        _tsv(os.path.join(out, name + '.tsv'), header, rows)

    # the name string of a record, which a copy of it starts with
    rows = []
    for table in ('jobs', 'abilities', 'items'):
        base, stride, count = stats.TABLES[table][:3]
        rows += [(table, i, struct.unpack_from(
            '<H', rom, base - stats.B + i * stride)[0]) for i in range(count)]
    tsv('name_ids', ('table', 'id', 'name_id'), rows)

    cells = ('sprite', 'sprite_palette', 'portrait', 'palette_a', 'palette_b')
    tsv('job_looks', ('id',) + cells,
        [[r['job']] + [r[c] for c in cells]
         for r in portraits.job_records(rom)])
    menu_pictures(rom, os.path.join(out, 'menu'))

    unitsheet.dump(rom, os.path.join(out, 'units.tsv'))
    tsv('scene_overrides', ('encounter', 'actors', 'maps'),
        [(e, ' '.join(map(str, sorted(ids))), ' '.join(map(str, sorted(maps))))
         for e, (ids, maps) in actors.scene_overrides(rom).items()])
    tsv('statuses', ('status',), [(n,) for n in sorted(ai.readers(rom))])

    # the command sets a law can name, and the string of each
    sets = max(rom[laws.JOB - laws.B + laws.JOB_STRIDE * j + 0x10]
               for j in range(laws.JOB_COUNT))
    tsv('law_commands', ('command', 'name_id'),
        [(p, laws.u16(rom, laws.COMMAND + 4 * p)[0]) for p in range(sets + 1)])

    tsv('tilesets', ('set', 'palette', 'maps'),
        [(n, k, ' '.join(map(str, maps)))
         for n, found in enumerate(tilesets.shipped(rom), 1)
         for k, maps in enumerate(found)])

    # the events, with the block of scripts.txt each one runs
    header = {}
    for s in cutscenes.raw_scripts(rom):
        header.setdefault(s['addr'], '%d:%d' % (s['group'], s['script']))
    archive = cutscenes.archive_base(rom)
    address = {(g, k): a for g, k, a in cutscenes.slots(rom, archive)}
    groups = cutscenes.groups(rom, archive)
    counts = [struct.unpack_from('<I', rom, g - cutscenes.B)[0] // 4
              for g in groups]
    tsv('events', ('event', 'group', 'bank', 'block'),
        [(e['event'], e['group'], e['bank'],
          header.get(address[e['group'], e['script']], '-'))
         for e in cutscenes.events(rom, n_groups=len(groups), counts=counts)])

    # story banks: several numbers may be one bank (`top`), and several
    # numbers of a bank one message (`first`)
    base = dlgarc.archive_base(rom)
    tops = dlgarc.bank_offsets(rom, base)
    rows, same = [], []
    for bank, top in enumerate(tops):
        count = dialogue.slot_count(rom, bank)
        rows.append((bank, top, '-' if count is None else count))
        first = {}
        for index, offset in entry_slots(rom, base + top):
            if first.setdefault(offset, index) != index:
                same.append((bank, index, first[offset]))
    tsv('banks', ('bank', 'top', 'messages'), rows)
    tsv('message_keys', ('bank', 'index', 'first'), same)


def export(rom, out, failed=None, only=None):
    """Write every asset of `rom` under `out`; {step: how many it wrote} for
    the steps that count.  With a list as `failed`, a step that cannot read
    the image is noted there as (label, why) instead of stopping the rest.
    `only` names one step of STEPS."""
    def sub(*parts):
        path = os.path.join(out, *parts)
        os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
        return path

    def folder(*parts):
        path = sub(*parts)
        os.makedirs(path, exist_ok=True)
        return path

    def scripts():
        with open(sub('scripts.txt'), 'w', encoding='utf-8',
                  newline='\n') as f:
            f.write(scriptasm.dump_archive(rom))

    def maps():
        for i in range(1, mapdata.COUNT + 1):
            mapdata.write_dir(mapdata.read_map(rom, i),
                              folder('maps', '%03d' % i))

    def unit_sprites():
        count = len(sprites.sprite_sets(rom, sprites.bases(rom)))
        for i in range(count):
            if spritewrite.pictures(rom, i):
                spritewrite.export(rom, i, folder('sprites', '%03d' % i))

    def music():
        folder('music')
        for slot in range(50):
            try:
                midisong.export_song(rom, slot, sub('music', '%02d.mid' % slot))
            except ValueError:
                pass                        # an unused slot

    def piece_banks():
        done = banks.export(rom, folder('screens', 'banks'))
        return sum(1 for count in done.values() if count)

    steps = {
        'data tables': lambda: stats.dump(rom, folder('stats')),
        'names': lambda: names.dump(rom, folder('names')),
        'learn lists': lambda: learn.dump(rom, sub('learn.tsv')),
        'laws': lambda: laws.dump(rom, folder('laws')),
        'world map': lambda: worldmap.dump_tables(rom, folder('world')),
        'battle tables': lambda: battles.dump(rom, folder('battles')),
        'units': lambda: unitsheet.dump(rom, sub('units', 'units.tsv')),
        'AI rules': lambda: ai.dump(rom, folder('ai')),
        'spell colours': lambda: spells.dump(rom, folder('spells')),
        'scene numbers': lambda: numbers.export(rom, folder('scene')),
        'scene effects': lambda: effectfiles.export(
            rom, folder('scene', 'effects')),
        'dialogue': lambda: dialogue.dump(rom, sub('dialogue.txt')),
        'scripts': scripts,
        'portraits': lambda: portraits.export(rom, folder('portraits')),
        'screens': lambda: screens_export.export(rom, folder('screens')),
        'maps': maps,
        'unit sprites': unit_sprites,
        'music': music,
        'map pictures': lambda: render_maps.export(rom, folder('maps')),
        'sprite sheets': lambda: len(sheets.export(rom, folder('sprites'))),
        'piece banks': piece_banks,
        'item icons': lambda: len(icons.export(rom, folder('icons'))[0]),
        'sound samples': lambda: samples(rom, folder('audio')),
        'font': lambda: font_sheet(rom, folder('font')),
        'engine data': lambda: assetdata.export(rom, folder()),
        'editor data': lambda: editor_data(rom, folder()),
        'play data': lambda: playdata.export(rom, folder('engine')),
        'clan rules': lambda: clanrules.dump(rom, sub('clan', 'rules.tsv')),
    }
    counted = {}
    for label in STEPS:
        if only not in (None, label):
            continue
        print('extracting %s' % label, flush=True)
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                counted[label] = steps[label]()
        except (Exception, SystemExit) as e:    # the tools exit on bad input
            if failed is None:
                raise
            failed.append((label, str(e) or type(e).__name__))
    return counted
