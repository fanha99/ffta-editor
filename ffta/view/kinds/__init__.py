"""What every kind of picture gives the viewer.  Each module of this package
has `listed(rom)`: [(key, name)] and `load(rom, key)`: a Loaded; `rom` is the
bytes of an image or a Reader over them.  No Qt.

A picture is frames of pieces over tile pixels; each frame knows which block of
the ROM its tiles come from (Block), so a dot leads to an address."""
import struct
from dataclasses import dataclass, field
from importlib import import_module
from typing import NamedTuple

from ffta.battle.laws import strings
from ffta.gamedata import index as tables
from ffta.gfx import portraits as P
from ffta.gfx import screens_export
from ffta.gfx import sprites as sp
from ffta.pic import draw

B = 0x08000000
CODE_END = 0x150000             # literals the game's code reads
NAMES = 0x08526680              # unit and job names, item names from 123 on
KINDS = ('portraits', 'units', 'banks', 'tilesheets', 'icons')


def kind(name):
    """The module of a kind."""
    return import_module('ffta.view.kinds.' + name)


def listed(rom, name):
    return kind(name).listed(Reader.of(rom))


def load(rom, name, key):
    return kind(name).load(Reader.of(rom), key)


class Reader:
    """An image the kinds read.  `ref` is an image whose code still names the
    blocks by the addresses the kinds know (the shipped ROM): a block a build
    moved is found by the word the image now has at those places."""

    def __init__(self, rom, ref=None):
        self.rom = bytes(rom)
        self.ref = self.rom if ref is None else bytes(ref)
        self.store = screens_export.Store(self.rom)
        self._literals = self._records = self._names = None
        self.cache = {}             # what a kind keeps about this image

    @classmethod
    def of(cls, rom):
        return rom if isinstance(rom, cls) else cls(rom)

    def u32(self, address):
        return struct.unpack_from('<I', self.rom, address - B)[0]

    def follow(self, address):
        """Where the image has the block the reference has at `address`."""
        if self.rom == self.ref:
            return address
        if self._literals is None:
            found = {}
            words = struct.unpack_from('<%dI' % (CODE_END // 4), self.ref)
            for i, v in enumerate(words):
                if B <= v < B + 0x2000000:
                    found.setdefault(v, []).append(B + 4 * i)
            self._literals = found
        for at in self._literals.get(address, ()):
            now = self.u32(at)
            if now != address and B <= now < B + len(self.rom):
                return now
        return address

    def records(self):
        """The image with a moved job or special unit table copied back over
        the place the sheet exporters read (its shipped records only)."""
        if self._records is None:
            out = self.rom
            for table, was, size in (
                    ('jobs', 0x08521A14, 116 * 0x34),
                    ('specials', 0x085273D8, 0x5F * 0x0E)):
                try:
                    at = tables.address(self.rom, table)
                except ValueError:
                    continue
                if at != was:
                    out = bytearray(out)
                    out[was - B:was - B + size] = \
                        self.rom[at - B:at - B + size]
            self._records = bytes(out)
        return self._records

    def names(self):
        if self._names is None:
            self._names = strings(self.rom, self.follow(NAMES))
        return self._names

    def users(self, what):
        """{number: [name]} of the jobs and special units by the 'portrait'
        or the 'sprite' set their records name."""
        rom, names, out = self.records(), self.names(), {}

        def add(number, name_id):
            found = out.setdefault(number, [])
            name = names[name_id] if name_id < len(names) else ''
            if name not in ('', '-') and name not in found:
                found.append(name)

        def special(i):
            add_at = P.CHARS - B + i * P.CHAR_REC
            return rom[add_at]

        def job(i):
            return struct.unpack_from('<H', rom, P.JOBS - B + i * P.JOB_REC)[0]

        if what == 'portrait':
            for r in P.character_records(rom):
                add(r['portrait'], special(r['character']))
            for r in P.job_records(rom):
                add(r['portrait'], job(r['job']))
        else:
            for number, found in sp.users(rom).items():
                for i in found['units']:
                    add(number, special(i))
                for i in found['jobs']:
                    add(number, job(i))
        return out


class Block(NamedTuple):
    """Tiles of one place of the ROM, as a frame numbers them."""
    address: int            # of the block, raw or packed
    codec: str              # 'raw', 'lz77', 'ffta' or 'a7'
    bpp: int
    first: int              # its first tile's number, in 32-byte units
    offset: int             # of that tile, bytes into the unpacked block
    length: int             # bytes of the block the frame has


def tile_keys(block, offset, bpp):
    """The names of the 32-byte units of the tile at `offset` of a block, the
    same whichever kind or depth reads it: (ROM address, 0) in a raw block,
    (block address, unit) in a packed one."""
    if block.codec == 'raw':
        return [(block.address + offset + 32 * k, 0) for k in range(bpp // 4)]
    return [(block.address, offset // 32 + k) for k in range(bpp // 4)]


@dataclass
class Shot:
    """One frame."""
    pieces: list            # pic Pieces, the first in front
    pixels: object          # uint8 (n, 8, 8): the tiles the pieces number
    bpp: int
    blocks: list            # [Block], a later one lies over an earlier
    duration: int = 0       # screen frames
    name: str = ''

    def locate(self, tile):
        """(Block, offset in it) of tile `tile` of the pixels, or None."""
        unit = tile * self.bpp // 4
        for block in reversed(self.blocks):
            at = (unit - block.first) * 32
            if 0 <= at and at + 8 * self.bpp <= block.length:
                return block, block.offset + at
        return None

    def tiles_used(self):
        """The tile numbers of the pixels the pieces show, in order."""
        out = []
        for p in self.pieces:
            first = p.tile // (p.bpp // 4)
            out += range(first, first + p.w * p.h // 64)
        return out

    def keys(self):
        """The tiles of the ROM the frame shows."""
        out = set()
        for tile in self.tiles_used():
            found = self.locate(tile)
            if found:
                out.update(tile_keys(*found, self.bpp))
        return out

    def draw(self, box=None):
        return draw.compose(self.pixels, self.pieces, box)


class Palette(NamedTuple):
    name: str
    colours: list           # (r, g, b) by colour number
    users: str


@dataclass
class Loaded:
    kind: str
    key: object
    name: str
    shots: list
    palettes: list          # [Palette], the one to show first
    animations: dict = field(default_factory=dict)  # name -> [frame number]
    shift: int = 0          # tile bytes are colour numbers plus this

    def box(self):
        """(left, top, width, height) holding every frame."""
        return draw.bounds([p for s in self.shots for p in s.pieces])
