#!/usr/bin/env python3
"""Which bytes of the ROM the tools account for, and what is left.

    python research/rom_map.py [out.json]

Extents come from the decoders themselves (every compressed stream they unpack
is noted) and from the lengths of the formats; a table whose length is not
known is left out, so an unaccounted stretch may still hold known pointers.
"""
import bisect
import json
import re
import struct
import sys
import tempfile

sys.path.insert(0, __file__.replace('\\', '/').rsplit('/', 2)[0])

from ffta import playdata                                         # noqa: E402
from ffta.core import arcfmt, ffta_lzss                          # noqa: E402
from ffta.core.rompath import take_rom                           # noqa: E402
from ffta.field import bglayer, mapdata, mapfields, terrain      # noqa: E402
from ffta.gamedata import worldpics                             # noqa: E402
from ffta.gfx import banks, portraits, screens_assets, sprites   # noqa: E402
from ffta.gfx import screens_codec, screens_export, icons        # noqa: E402
from ffta.gfx.spells import assets as spells                     # noqa: E402
from ffta.scene import cutscenes, flags, romdata                 # noqa: E402
from ffta.sound import audio                                     # noqa: E402
from ffta.strings import messages                                # noqa: E402

B = 0x08000000
FOUND = {}              # kind -> [(start, end)] in ROM addresses
NOW = ['?']


def add(start, end, kind=None):
    if start < B:
        start += B
    if end < B:
        end += B
    if B <= start < end <= B + 0x1000000:
        FOUND.setdefault(kind or NOW[0], []).append((start, end))


def watch(rom):
    """Note the extent of every stream a decoder unpacks from the ROM."""
    originals = {}
    for module in list(sys.modules.values()):
        if not getattr(module, '__name__', '').startswith('ffta'):
            continue
        for name in ('decompress', 'lz77'):
            f = getattr(module, name, None)
            if callable(f) and f not in originals.values():
                def noted(buf, off=0, *a, _f=f, **k):
                    out = _f(buf, off, *a, **k)
                    if len(buf) == len(rom):
                        add(off, off + out[1])
                    return out
                originals[noted] = f
                setattr(module, name, noted)
    # a name imported before its module was patched
    swap = {f: noted for noted, f in originals.items()}
    for module in list(sys.modules.values()):
        if getattr(module, '__name__', '').startswith('ffta'):
            for name, value in list(vars(module).items()):
                if callable(value) and value in swap:
                    setattr(module, name, swap[value])


def a7(rom, address, kind):
    arc = arcfmt.A7Archive(rom, address)
    end = address + arc.total
    mode, bits, length, at = arc.codebook()
    add(address, B + at + length * (2 if mode else 1) if mode <= 2 else end,
        kind)


def guard(kind, failed, fn):
    NOW[0] = kind
    try:
        fn()
    except (Exception, SystemExit) as e:
        failed.append('%s: %s' % (kind, str(e)[:80]))


def screens(rom):
    store = screens_export.Store(rom)

    def block(addr, codec, size=None):
        if codec == 'a7':
            a7(rom, addr, 'screens')
            return
        r = store.get(addr, codec, size)
        add(addr, addr + r.packed)

    for t in [t for p in screens_export.pictures(rom) for t in p.tiles] \
            + [s.tiles for s in screens_assets.SHEETS]:
        block(t.addr, t.codec, t.size)
    for p in screens_export.pictures(rom):
        block(p.map.addr, p.map.codec,
              2 * p.map.count if p.map.codec == 'raw' else None)
    for p in screens_export.pictures(rom) + screens_assets.SHEETS:
        for addr, _, n in p.pal:
            add(addr, addr + 2 * n)


def piece_banks(rom):
    for e in banks.known():
        for t in e['tiles']:
            at = int(t['source'], 16)
            if t['codec'] == 'raw':
                add(at, at + t['length'])
            elif t['codec'] == 'a7':
                a7(rom, at, 'screen piece banks')
            else:
                screens_export.Store(rom).get(at, t['codec'])
                r = screens_export.Store(rom).get(at, t['codec'])
                add(at, at + r.packed)
        for m in e.get('maps', ()):
            at = int(m['source'], 16)
            add(at, at + 2 * m['width'] * m['height'])
        for at in [int(a, 16) for a in e.get('lists', ())]:
            add(at, at + 2 + 6 * struct.unpack_from('<H', rom, at - B)[0])
        if 'bank' not in e:
            continue
        bank = int(e['bank'], 16)
        n = struct.unpack_from('<I', rom, bank - B)[0] // 4
        offs = struct.unpack_from('<%dI' % n, rom, bank - B)
        add(bank, max(bank + o + 2 + 6 * struct.unpack_from(
            '<H', rom, bank - B + o)[0] for o in offs))
        script = e.get('script')
        if script:
            s = int(script, 16)
            k = struct.unpack_from('<I', rom, s - B)[0] // 4
            offs = struct.unpack_from('<%dI' % k, rom, s - B)
            add(s, max(s + o + 2 + 4 * struct.unpack_from(
                '<H', rom, s - B + o)[0] for o in offs))


def unit_sprites(rom):
    b = sprites.bases(rom)
    sets = sprites.sprite_sets(rom, b)
    add(b['index'], b['index'] + 4 * len(sets), 'unit sprite index')
    most = 0
    for s in sets:
        add(s['addr'], s['addr'] + 4 * len(s['actions']), 'unit sprite index')
        for anim in s['actions']:
            if anim is None:
                continue
            n = sprites.u16(rom, anim)
            add(anim, anim + 4 + 0x14 * n, 'unit sprite frames')
            for f, (tiles, oam) in enumerate(sprites.frames_of(rom, b, anim)):
                command = rom[anim - B + 4 + 0x14 * f + 9]
                if command in (sprites.BLANK, sprites.EVENT):
                    continue
                try:
                    pieces = sprites.frame_sprites(rom, oam)
                except ValueError:
                    continue
                add(oam, oam + 2 + 6 * len(pieces), 'unit sprite piece lists')
                for _, _, w, h, t in pieces:
                    add(tiles + 32 * t, tiles + 32 * (t + w * h // 64),
                        'unit sprite tiles')
        most = max(most, 1)
    add(b['palettes'], b['palettes'] + 3 * 32 * 16, 'unit sprite colours')


def faces(rom):
    arc = arcfmt.OffsetArchive(rom, portraits.PORTRAITS)
    add(arc.addr, arc.entry_addr(0), 'portraits')
    for i in range(arc.count):
        portraits.portrait_tiles(rom, arc, i)       # noted by the watch
    lists = arcfmt.OffsetArchive(rom, portraits.FRAMES)
    add(lists.addr, lists.entry_addr(0), 'portraits')
    for i in range(lists.count):
        at = lists.entry_offset(i)
        add(at, at + 2 + 6 * len(portraits.frame(rom, at)), 'portraits')
    for address in portraits.PAL_ARCHIVES.values():
        a7(rom, address, 'portraits')


def icon_sets(rom):
    for name in dir(icons):
        value = getattr(icons, name)
        if isinstance(value, int) and B <= value < B + len(rom) \
                and rom[value - B:value - B + 2] == b'A7':
            a7(rom, value, 'icons')


def maps(rom):
    for i in range(1, mapdata.COUNT + 1):
        data = mapdata.read_map(rom, i)
        rec = mapdata._record(rom, i)
        for k, (at, graphics, _) in enumerate(mapdata.SLOTS):
            if k not in data['anims']:
                continue
            for field, size in ((at, 4 + 4 * len(data['anims'][k]['frames'])),
                                (graphics, len(data['anims'][k]['tiles']))):
                o = (mapdata.TABLE - B
                     + struct.unpack_from('<I', rec, field)[0]) & 0xFFFFFFFF
                add(o, o + size)
    add(mapdata.TABLE, mapdata.TABLE + mapdata.COUNT * mapdata.REC)


def spell_data(rom):
    for block, t in spells.read_tiles(rom).items():
        _, used = spells._stored(rom, block, t)
        add(block, block + 4 + used)
    for entry, blocks in spells.read_sequences(rom).items():
        add(entry, entry + spells.ENTRY)
        for at in blocks:
            add(at, at + 2 + 2 * rom[at - B] * rom[at - B + 1])


def sound(rom):
    add(audio.SONG_TABLE, audio.SONG_TABLE + 8 * audio.SONG_COUNT)
    groups = set()
    for song in audio.songs(rom):
        h = song['header']
        if h:
            add(min(h['track'], default=h['addr']),
                h['addr'] + 8 + 4 * h['tracks'], 'songs')
            groups.add(h['voicegroup'])
    for at, group in audio.walk_groups(rom, sorted(groups)).items():
        add(at, at + 12 * len(group['voices']), 'voice groups')
        for voice in group['voices']:
            if voice['type'] in audio.PCM:
                found = audio.sample(rom, voice['a'])
                if found:
                    add(voice['a'], voice['a'] + 16 + found['length'],
                        'samples')


def dialogue(rom):
    messages.read_archive(rom, 0x089C1484)


def scripts(rom):
    base = cutscenes.archive_base(rom)
    ends = cutscenes.extent_ends(rom, base)
    for _, _, address in cutscenes.slots(rom, base):
        add(address, ends[address])
    add(base, cutscenes.groups(rom, base)[0])


def skies_and_map_colours(rom):
    """The sky gradients and the two tables of map palettes
    (docs/formats/maps.md), the stretch before the font."""
    for n in range(mapdata.SKIES):
        at = mapdata.SKY_TABLE + struct.unpack_from(
            '<H', rom, mapdata.SKY_TABLE - B + 2 * n)[0]
        add(at, at + 6 + 2 * mapdata.SKY_LINES)
    add(mapdata.SKY_TABLE, mapdata.SKY_TABLE + 2 * mapdata.SKIES)
    for table, count in mapfields.alt_palette_tables(rom).items():
        add(table, table + 2 * count)
        for n in range(count):
            at = table - B + struct.unpack_from('<H', rom,
                                                table - B + 2 * n)[0]
            try:                        # one entry of each is not a stream
                add(at, at + ffta_lzss.decompress(rom, at)[1])
            except ValueError:
                pass


def tables(rom):
    """Objects whose extent docs/formats gives."""
    for kind, start, end in (
            ('code', 0x08000000, 0x0814BB24),
            ('songs', 0x0814BB24, 0x0814BB48),
            ('font', 0x08433330, 0x084966B0 + 3175),
            ('text banks outside the archives', 0x08497418, 0x084EF394),
            ('items', 0x0851D180, 0x08520080), ('jobs', 0x08521A14, 0x085231A4),
            ('strings', 0x08526680, 0x08527244),
            ('special units', 0x085273F4, 0x0852790A),
            ('clan rules', 0x08527E62, 0x0852824A),
            ('laws', 0x08528E1C, 0x08529494),
            ('recruits', 0x08529764, 0x08529EE4),
            ('battle units and tiles', 0x0852A4D0, 0x0854BB30),
            ('battle units and tiles', 0x0854BB30, 0x0855128C),
            ('strings', 0x085516D0, 0x0855187C),
            ('abilities', 0x0855187C, 0x085541B4),
            ('strings', 0x085567F0, 0x085573EC),
            ('strings', 0x08557E98, 0x08558008),
            ('strings', 0x0855A64C, 0x0855AE4C),
            ('missions and battles', 0x0855AE4C, 0x085653F0),
            ('strings', 0x08565F14, 0x08566114),
            ('strings', 0x085668B0, 0x08566A00),
            ('strings', 0x085680DC, 0x08568C30),
            ('strings', 0x08569034, 0x08569104),
            ('world map tables', 0x08391E40, 0x08392098),
            ('world map tables', 0x08391D44, 0x08391DE4),
            ('world map tables', 0x08527E2A, 0x08527E3C),
            ('world map tables', 0x08527E4E, 0x08527E5F),
            ('world map tables', 0x08391B60, 0x08391B74),
            ('world map tables', 0x085231F4, 0x0852324A),
            ('world map tables', 0x08529494, 0x085295D4),
            ('world map tables', 0x0839191C, 0x0839195A),
            ('world map tables', 0x0836DA1C, 0x0836DA6C),
            ('world map tables', 0x085573F4, 0x085577F4),
            ('world map tables', 0x083917D4, 0x083917E6),
            ('world map tables', 0x083937F8, 0x08393800),
            ('world map tables', 0x08393890, 0x08393918),
            ('world map tables', 0x083BE6B4, 0x083BEAD4),
            # ffta.scene.effectfiles' parts, the exact stretches it reads
            ('scene effects', 0x0839562C, 0x08395670),
            ('scene effects', 0x083957E0, 0x083957EC),
            ('scene effects', 0x083959D4, 0x083959EC),
            ('scene effects', 0x08395B3C, 0x08395B44),
            ('scene effects', 0x08395B8C, 0x08395B94),
            ('scene effects', 0x083A69E8, 0x083A6A08),
            ('scene effects', 0x083A6C2C, 0x083A6CEC),
            ('scene effects', 0x0894C758, 0x0894C770),
            ('scene effects', 0x083A70CC, 0x083A72B8),
            ('scene effects', 0x083A81E0, 0x083A8214),
            ('scene effects', 0x084F29FA, 0x084F2A1C),
            ('scene effects', 0x084F2AD2, 0x084F2B94),
            ('scene effects', 0x084F32D4, 0x084F3316),
            ('scene effects', 0x085012BE, 0x085016F6),
            ('scene effects', 0x085031D0, 0x0850321A),
            ('scene effects', 0x085032A4, 0x085032BE),
            ('scene effects', 0x0850341E, 0x0850362C),
            ('scene effects', 0x08503962, 0x085039BE),
            ('scene effects', 0x08507EEA, 0x08507F3C),
            ('scene effects', 0x0850804E, 0x085080A8),
            ('scene effects', 0x088F58EC, 0x088F5A48),
            ('scene effects', 0x0894A07C, 0x0894A0E8),
            ('scene effects', 0x0894AC90, 0x0894ACDE),
            ('scene effects', 0x0894C7A4, 0x0894C850),
            ('scene effects', 0x0894C93C, 0x0894C9B0),
            ('scene effects', 0x0894CB14, 0x0894CB4C),
            ('scene effects', 0x0894D690, 0x0894D6A6),
            ('scene effects', 0x0894DDD0, 0x0894DDDA),
            ('unit reactions', 0x0839554C, 0x083955A4),
            ('unit reactions', 0x0869AAB4, 0x0869AAD4),
            *(('unit reactions', a, a + 20) for a in (
                0x08397CE4, 0x08397F78, 0x083981E8, 0x0839B008, 0x0839B13C,
                0x0839B150, 0x0839B164, 0x0839B780, 0x0839B9D0, 0x0839BA28,
                0x0839BA3C, 0x0839BD8C, 0x0839BDA0, 0x0839BEBC, 0x0839C0F0,
                0x0839C428, 0x0839CA0C, 0x0839D2B8, 0x0839D3D0)),
            ('spell player numbers', 0x08149E38, 0x08149E3D),
            ('spell player numbers', 0x08149E56, 0x08149E58),
            ('spell player numbers', 0x08949224, 0x08949238),
            ('scene effects', 0x083A7374, 0x083A73F8),
            ('scene effects', 0x083A7504, 0x083A7760),
            ('scene effects', 0x088F3A38, 0x088F3D90),
            ('scene effects', 0x0894DED0, 0x0894DEE8),
            ('scene effects', 0x083A7440, 0x083A7A34),
            ('scene effects', 0x085087D8, 0x085088B4),
            ('scene effects', 0x0850903C, 0x0851B88C),
            ('scene effects', 0x088EBF6C, 0x088EC71C),
            ('scene effects', 0x088F3D90, 0x088F6B00),
            ('scene effects', 0x0894CF90, 0x0894DED0),
            ('scene effects', 0x0894DEE8, 0x0894DF60),
            ('scene effects', 0x083A685C, 0x083A6864),
            ('scene effects', 0x083A686C, 0x083A688C),
            ('scene effects', 0x083A6898, 0x083A69E8),
            ('scene effects', 0x083A6A08, 0x083A6B24),
            ('scene effects', 0x083A6B24, 0x083A6BDC),
            ('scene effects', 0x083A81B8, 0x083A81C0),
            ('scene effects', 0x08149F94, 0x08149FA4),
            ('scene effects', 0x088F1B34, 0x088F1B54),
            ('scene effects', 0x0894C850, 0x0894C896),
            ('scene effects', 0x083A6D6C, 0x083A6D84),
            ('scene effects', 0x083A6D8C, 0x083A6DC4),
            ('scene effects', 0x083A6DD0, 0x083A6E64),
            ('scene effects', 0x083A6E6C, 0x083A6EB4),
            ('scene effects', 0x083A6EC0, 0x083A70CC),
            ('scene effects', 0x084F33FE, 0x084F340C),
            ('scene effects', 0x084F34F0, 0x084F36D0),
            ('scene effects', 0x084F435C, 0x084F435E),
            ('scene effects', 0x084F449E, 0x084F44AC),
            ('scene effects', 0x08503B7A, 0x0850428C),
            ('scene effects', 0x085042A8, 0x085042C4),
            ('scene effects', 0x0850782A, 0x08507EE6),
            ('scene effects', 0x08507F3E, 0x0850804C),
            ('scene effects', 0x088F1B56, 0x088F1D9A),
            ('scene effects', 0x08949F18, 0x08949F66),
            ('scene effects', 0x0894C744, 0x0894C758),
            ('scene effects', 0x0894C770, 0x0894C7A2),
            ('scene effects', 0x0894C9B0, 0x0894CB02),
            # docs/code-map.md, code that runs from RAM
            ('code and data copied to IWRAM', 0x08A38A2C, 0x08A3991C)):
        add(start, end, kind)


def merge(spans):
    out = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


# (start, records, bytes a record) of the tables whose length the docs give
DOCUMENTED = (
    # scripts.md: opcode tables of {u16 length, u32 handler}
    (0x0836D5A4, 17, 6), (0x083A7EE4, 114, 6),
    # code-map.md: pointer tables; text.md: banks and message ids
    (0x0836D4B8, 3, 4), (0x0836D678, 27, 4), (0x0836DA1C, 17, 8),
    # graphics.md: VRAM tiles and small picture of a unit sprite set
    (0x08391224, 248, 2), (0x08393F0C, 248, 2),
    # graphics.md: own palettes of special units, three sets
    (0x0841A560, 87, 32), (0x0841B060, 87, 32), (0x0841BB40, 87, 32),
    # game-data.md: world map, by slot, path and location
    (0x083931B0, 45, 8), (0x08391BBC, 1, 0x08391D1C - 0x08391BBC),
    (0x08391D1C, 5, 8), (0x0839191C, 31, 2), (0x08391DE4, 30, 1),
    (0x08391E02, 30, 2), (0x08563A50, 30, 1), (0x085653F0, 31, 38),
    (0x085289E4, 6, 96),
    # battle-engine.md: spell routines (the second table as far as it is filled)
    (0x083947D8, 341, 8), (0x08395280, 35, 8),
    # code-map.md: CRC-32 table, penalties
    (0x08393318, 256, 4), (0x083A8260, 36, 1),
    # game-data.md: laws (card stock, extra cards, statuses); icon palettes
    (0x08528C86, 7, 58), (0x0839475C, 7, 4), (0x083A8C3C, 21, 1),
    (0x083C7FE8, 522, 2), (0x083D3D18, 38, 2),
    # game-data.md: ability effects, grants, jobs and dispatch
    (0x083A87B0, 93, 12), (0x083A8604, 29, 4), (0x083A8678, 32, 4),
    (0x083A86F8, 46, 4), (0x08520080, 225, 0x14), (0x085231A4, 20, 4),
    (0x085231F4, 43, 2), (0x0852324C, 1, 48), (0x08527E2A, 9, 2),
    (0x08527E4A, 6, 4), (0x08528256, 64, 12), (0x08529494, 8, 40),
    # no count given: these run to the table that follows
    (0x0851BA84, 1, 0x0851D180 - 0x0851BA84),       # learn lists, item masks
    (0x08521214, 1, 0x08521A14 - 0x08521214),       # mission items
    (0x08527244, 74, 4),                            # command sets
    (0x0852736C, 34, 4),                            # combos
    (0x083A843C, 4, 4),                             # facing: evasion, status
    (0x085295D4, 10, 40),                           # what Throw and Hurl throw
)


def documented(rom):
    for start, count, size in DOCUMENTED:
        add(start, start + count * size)
    # world map: the points of each path
    for i in range(45):
        entry = 0x083931B0 + 8 * i - B
        at = struct.unpack_from('<I', rom, entry + 4)[0]
        add(at, at + 2 * rom[entry])
    # scripts.md: event directory, then the ROM paths it runs up to
    add(0x08A19970, romdata.PATHS)
    first = struct.unpack_from('<I', rom, romdata.PATHS - B)[0]
    add(romdata.PATHS, romdata.PATHS + first)
    for o in struct.unpack_from('<%dI' % (first // 4), rom, romdata.PATHS - B):
        at = romdata.PATHS + o
        add(at, at + 2 + 2 * struct.unpack_from('<H', rom, at - B)[0])
    # scripts.md: the trigger VM
    archive = flags.SMALL_ARCHIVE - B
    lengths = [struct.unpack_from('<H', rom, flags.SMALL_TABLE - B + 6 * k)[0]
               for k in range(17)]
    add(archive, archive + 2 * flags.SMALL_BANKS)
    for script in flags.triggers(rom)[1]:
        bank = archive + struct.unpack_from('<H', rom,
                                            archive + 2 * script['bank'])[0]
        start = bank + struct.unpack_from('<H', rom,
                                          bank + 2 * script['index'])[0]
        add(bank, bank + 2 * (1 if script['bank'] == 2
                              else flags.SMALL_SCRIPTS))
        add(start, start + 1 + max(
            (off + lengths[op] for off, (op, _) in script['ins'].items()),
            default=0))


# text.md: the string-pointer tables and their counts
STRING_TABLES = (
    (0x085567F0, 767), (0x08526680, 753), (0x085680DC, 725),
    (0x0855A64C, 512), (0x08565F14, 128), (0x085516D0, 107),
    (0x08557E98, 92), (0x085668B0, 84), (0x08569034, 52),
)


def strings(rom):
    """The tables and the NUL-terminated strings they point at."""
    for table, count in STRING_TABLES:
        add(table, table + 4 * count)
        for at in struct.unpack_from('<%dI' % count, rom, table - B):
            add(at, B + rom.index(0, at - B) + 1)


def pointed(rom):
    """'A7' archives and FFTA streams that a word of the ROM points at and
    nothing else accounts for; what uses them is not known."""
    words = struct.unpack('<%dI' % (len(rom) // 4), rom)
    targets = sorted({w for w in words if B <= w < B + len(rom) and not w & 3})
    known = merge([s for v in FOUND.values() for s in v])
    starts = [a for a, _ in known]
    for at in targets:
        i = bisect.bisect_right(starts, at) - 1
        if i >= 0 and at < known[i][1]:
            continue
        stop = known[i + 1][0] if i + 1 < len(known) else B + len(rom)
        o = at - B
        size = int.from_bytes(rom[o:o + 4], 'big')
        try:
            if rom[o:o + 2] == b'A7':
                arc = arcfmt.A7Archive(rom, at)
                mode, _, length, book = arc.codebook()
                end = B + book + length * (2 if mode else 1) if mode <= 2 \
                    else at + arc.total
            elif 64 <= size <= 0x20000 and not size % 32:
                used = ffta_lzss.decompress(rom, o)[1]
                end = at + used if used < size else at
            else:
                continue
        except (IndexError, ValueError):
            continue
        if at < end <= stop:
            add(at, end, 'streams found by pointer')


def recorded(rom):
    """The bytes the players (spells/, scene/data/) and the world map picture export
    read, so data added there is counted without a line here."""
    seen = playdata._Recorder(rom)
    with playdata._recording():
        for kind, read in (('read by the spell player', playdata._spells),
                           ('read by the scene effects', playdata._scenes),
                           ('read by the world map export', lambda r: (
                               worldpics.export(r, tempfile.mkdtemp())))):
            seen.used = bytearray(len(rom))
            read(seen)
            for run in re.finditer(b'\x01+', bytes(seen.used)):
                add(run.start(), run.end(), kind)


def padding(rom, a, b):
    piece = rom[a - B:b - B]
    return (piece.count(0) + piece.count(0xFF)) / max(1, len(piece))


def main(argv):
    path, argv = take_rom(argv)
    with open(path, 'rb') as f:
        rom = f.read()
    watch(rom)
    failed = []
    for kind, fn in (('tables', tables), ('screens', screens),
                     ('screen piece banks', piece_banks),
                     ('unit sprites', unit_sprites), ('portraits', faces),
                     ('icons', icon_sets), ('maps', maps),
                     ('spells', spell_data), ('sound', sound),
                     ('skies and map colours', skies_and_map_colours),
                     ('story dialogue', dialogue),
                     ('cutscene scripts', scripts),
                     ('tables in the docs', documented),
                     ('strings', strings),
                     ('bytes the players read', recorded),
                     ('streams found by pointer', pointed)):
        guard(kind, failed, lambda: fn(rom))
    kinds = {k: merge(v) for k, v in FOUND.items()}
    known = merge([s for v in kinds.values() for s in v])
    gaps = [(a[1], b[0]) for a, b in zip(known, known[1:])]
    gaps.append((known[-1][1], B + len(rom)))
    total = sum(b - a for a, b in known)
    print('accounted: %d of %d bytes (%.1f%%)'
          % (total, len(rom), 100 * total / len(rom)))
    empty = sum((b - a) * padding(rom, a, b) for a, b in gaps if b - a >= 256
                and padding(rom, a, b) > 0.98)
    print('empty (padding) stretches: %d bytes' % empty)
    for k in sorted(kinds, key=lambda k: kinds[k][0]):
        v = kinds[k]
        print('  %-32s %08X..%08X %9d bytes in %d pieces'
              % (k, v[0][0], v[-1][1], sum(b - a for a, b in v), len(v)))
    print('largest unaccounted stretches:')
    for a, b in sorted(gaps, key=lambda g: g[0] - g[1])[:30]:
        print('  %08X..%08X %9d  %3.0f%% 00/FF'
              % (a, b, b - a, 100 * padding(rom, a, b)))
    for line in failed:
        print('FAILED', line)
    if argv:
        with open(argv[0], 'w') as f:
            json.dump({'kinds': kinds, 'gaps': gaps}, f)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
