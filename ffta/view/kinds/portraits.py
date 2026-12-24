"""Character portraits: 8bpp, packed, one frame each."""
import numpy as np

from ffta.core.arcfmt import A7Archive, OffsetArchive
from ffta.core.ffta_lzss import decompress
from ffta.gfx import portraits as P
from ffta.pic import gba
from ffta.view.kinds import Block, Loaded, Palette, Shot


def _archive(reader):
    return OffsetArchive(reader.rom, reader.follow(P.PORTRAITS))


def listed(reader):
    arc, users = _archive(reader), reader.users('portrait')
    return [(i, 'portrait %03d %s 0x%08X'
             % (i, ', '.join(users.get(i, ())[:3]), arc.entry_addr(i)))
            for i in range(arc.count)]


def _palettes(reader, i):
    """Each palette entry a record names for portrait i, in the 3 COLOR
    MODEs, the one the export uses first."""
    records = reader.records()
    named = {}
    for r in P.character_records(records) + P.job_records(records):
        if r['portrait'] != i:
            continue
        who = 'job %d' % r['job'] if 'job' in r \
            else 'special unit %d' % r['character']
        for key in ('palette_a', 'palette_b'):
            named.setdefault(r[key], []).append('%s %s' % (who, key[-1]))
    out = []
    for mode, address in sorted(P.PAL_ARCHIVES.items()):
        arc = A7Archive(reader.rom, reader.follow(address))
        for entry, who in named.items():
            if entry >= arc.count:
                continue
            colours = P.png_palette(arc.colors(entry))
            out.append(Palette('entry %d, COLOR MODE %d' % (entry, mode),
                               colours, ', '.join(who)))
    return out


def load(reader, i):
    arc = _archive(reader)
    address = arc.entry_addr(i)
    data = decompress(reader.rom, arc.entry_offset(i))[0]
    pixels = gba.tiles(data, 8)
    # colour numbers as the export has them: 1.. from PAL_BASE
    pixels = np.where(pixels != 0, pixels - np.uint8(P.PAL_BASE), 0).astype(
        np.uint8)
    frames = OffsetArchive(reader.rom, reader.follow(P.FRAMES))
    pieces = gba.piece_list(reader.rom, frames.entry_offset(i))
    block = Block(address, 'ffta', 8, 0, 0, len(data))
    palettes = _palettes(reader, i) or [Palette(
        'no record names it', [(v, v, v) for v in range(0, 256, 5)][:49], '')]
    return Loaded('portraits', i, 'portrait %03d' % i,
                  [Shot(pieces, pixels, 8, [block])], palettes,
                  shift=P.PAL_BASE)
