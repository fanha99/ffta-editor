"""Unit battle sprites: raw 4bpp, an OAM list a frame."""
import struct

from ffta.gfx import sheets
from ffta.gfx import sprites as sp
from ffta.pic import draw, gba
from ffta.pic.model import Frame
from ffta.view.kinds import B, Block, Loaded, Palette, Shot


def _bases(reader):
    if 'bases' not in reader.cache:
        b = sp.bases(reader.rom)
        # the key asked about goes in last: another thread may be reading
        reader.cache['palettes'] = sheets.palettes(reader.records(), b)
        reader.cache['bases'] = b, sp.sprite_sets(reader.rom, b)
    return reader.cache['bases']


def listed(reader):
    b, sets = _bases(reader)
    users, out = reader.users('sprite'), []
    for number in range(len(sets)):
        record = next((r for _, frames
                       in sheets.actions(reader.rom, b, number, sets)
                       for _, r in frames if r), None)
        if record:
            tiles = struct.unpack_from('<I', reader.rom, record - B)[0]
            out.append((number, 'set %03d %s 0x%08X'
                        % (number, ', '.join(users.get(number, ())[:3]),
                           b['tiles'] + tiles)))
    return out


def _shot(reader, b, record, duration, name):
    rom = reader.rom
    if record is None:
        return Shot([], gba.tiles(b'', 4), 4, [], duration, name)
    to, oa = struct.unpack_from('<2I', rom, record - B)
    dx, dy = struct.unpack_from('<2h', rom, record - B + 0x0C)
    pieces = draw.placed(Frame(
        gba.piece_list(rom, b['oam'] + oa - B), 0, dx, dy,
        rom[record - B + 0x11] != 0, rom[record - B + 0x12] != 0))
    end = max((p.tile + p.w * p.h // 64 for p in pieces), default=0)
    at = b['tiles'] + to
    pixels = gba.tiles(rom[at - B:at - B + 32 * end], 4)
    return Shot(pieces, pixels, 4, [Block(at, 'raw', 4, 0, 0, 32 * end)],
                duration, name)


def load(reader, number):
    b, sets = _bases(reader)
    shots, animations = [], {}
    for action, frames in sheets.actions(reader.rom, b, number, sets):
        layer, plain = divmod(action, sp.LAYER)
        label = 'action %d (animation %d, %s%s)' % (
            action, plain // 2, 'back' if plain & 1 else 'front',
            ', layer %d' % layer if layer else '')
        animations[label] = list(range(len(shots), len(shots) + len(frames)))
        shots += [_shot(reader, b, record, duration,
                        '%s, frame %d' % (label, k))
                  for k, (duration, record) in enumerate(frames)]
    palettes = []
    for who, (table, index) in reader.cache['palettes'].get(number) \
            or [('no known user', (b['palettes'], 0))]:
        colours = sp.palette(reader.rom, table, index)
        same = next((p for p in palettes if p.colours == colours), None)
        if same:
            palettes[palettes.index(same)] = same._replace(
                users=same.users + ', ' + who)
        else:
            palettes.append(Palette('0x%08X, row %d' % (table, index),
                                    colours, who))
    return Loaded('units', number, 'set %03d' % number, shots, palettes,
                  animations)
