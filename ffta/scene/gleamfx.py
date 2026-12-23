"""`clip 22` of a scene: a light turns and shrinks above a unit's head while
the map flashes (effect 384, func_0811CA70).  Frames count from the `clip`
instruction.

LEAD frames for the loader, then the unit takes animation 6 and a sound plays;
WAIT frames on, a picture on BG2, an affine layer, is added to the screen over
everything.  It turns half a circle and shrinks to its own size over TURN
frames, its three cells timed by the game, while a blend script takes it out
and a palette script whitens the map's colours and brings them back.

The picture's colours, tiles, cells and steps, the scale of each frame, the
blend and palette scripts, the offsets and the sounds are read from the play
image (ffta.playdata); the frames of WAIT and TURN, the angle and the height
are in the code.

    Gleam(rom)          what the routine draws from; rom a ROM or play image
"""
import math

from ffta.gfx.spell import Spell, _at, _ramp
from ffta.gfx.spells.assets import _stored, read_tiles, unpack_pixels
from ffta.scene import numbers

CUES = 0x083A8194           # 4 bytes a `clip`: kind, actors
SEQUENCE = 0x083A6D04       # loader entries: colours, then 8bpp tiles
MODEL = 0x088F104C          # u16 flags, u16 steps at, then the cells
SCALES = 0x083A6D1C         # u16 a frame of TURN, 0x100 is the own size
OFFSETS = 0x08149FA4        # s16 x by the unit's facing
BLEND = 0x0894DB48
FLASH = 0x08949F18          # palette script, over the map's colours
SOUNDS = 0x083A6D5C, 0x083A6D54     # with the pose, with the picture

CLIPS = (22,)
ANGLE = -0x80               # in 256ths of a circle, reached over TURN
CENTRE = 32, 48             # the point of the picture it turns about
ANIMATION = 6               # the game's action 24, 4 each


class Gleam(Spell):
    def __init__(self, rom, n=None):
        self.n = n or numbers.from_rom(rom)
        super().__init__(rom)

    @property
    def shown(self):
        """Frames from the instruction to the layer switched on."""
        return self.n.gleam_lead + self.n.gleam_wait

    @property
    def length(self):
        """And to it off."""
        return self.shown + 1 + self.n.gleam_turn

    def load(self):
        self.load_sequence(SEQUENCE, 1)
        _, self.actor = _at(self.rom, '<2B', CUES + 4 * (CLIPS[0] - 1))
        kind, _, _, source, _ = _at(self.rom, '<BBHII', SEQUENCE + 12)
        if kind != 3:
            raise NotImplementedError('loader entry of kind %d' % kind)
        block, value = _at(self.rom, '<II', source)
        tile = read_tiles(self.rom)[block]
        add = (value >> 8) * 16     # 8bpp: the palette row it draws with
        self.tiles = [p and p + add for p in unpack_pixels(
            _stored(self.rom, block, tile)[0], tile['bits'], tile['pixels'])]
        rel = _at(self.rom, '<H', MODEL + 2)[0]
        self.steps_of = self.steps(MODEL + rel)
        self.cells = [self.cell(k) for k in range(len(self.steps_of))]
        self.scales = _at(self.rom, '<%dH' % self.n.gleam_turn, SCALES)
        self.offsets = _at(self.rom, '<4h', OFFSETS)
        self.angles = _ramp(0, ANGLE, self.n.gleam_turn)
        self.values = self.blend_values(BLEND)[1]
        script = self.scripts([(FLASH, None)])
        self.flash = {t: found[-1][2] for t, found in script.items()}
        self.songs = [self.song_events(a)[0] for a in SOUNDS]

    def cell(self, k):
        """{(column, line): tile} of cell `k`, an 8-bit map coded in runs."""
        at = MODEL + 4 + _at(self.rom, '<H', MODEL + 4 + 2 * k)[0]
        wide, high = _at(self.rom, '<2B', at)
        at, values = at + 4, []
        while len(values) < wide * high:
            word = _at(self.rom, '<H', at)[0]
            n, at = word & 0x3FFF, at + 2
            if word & 0xC000:
                first = _at(self.rom, '<H', at)[0]
                values += [first + (i if word & 0x8000 else 0)
                           for i in range(n)]
                at += 2
            else:
                values += _at(self.rom, '<%dB' % n, at)
                at += n + (n & 1)
        return {(i % wide, i // wide): v
                for i, v in enumerate(values[:wide * high]) if v}

    def matrix(self, k, x, y):
        """(pa, pb, pc, pd, X, Y) of the layer `k` frames after it shows, the
        centre at (x, y) of the screen, or None when it is not drawn yet."""
        if not 1 <= k <= self.n.gleam_turn:
            return None
        scale = self.scales[k - 1]
        angle = (self.angles[k - 1] & 0xFF) / 128 * math.pi
        a = d = math.cos(angle) * scale
        c = math.sin(angle) * scale
        b = -c
        return (int(a), int(b), int(c), int(d),
                math.floor(CENTRE[0] * 256 - a * x - b * y),
                math.floor(CENTRE[1] * 256 - c * x - d * y))

    def picture(self, k):
        """The cell shown `k` frames after the layer."""
        for cell, frames in self.steps_of:
            if k < frames:
                return self.cells[cell]
            k -= frames
        return self.cells[self.steps_of[-1][0]]

    def pixel(self, cell, u, v):
        """The colour of the picture at (u, v) of the layer, or None."""
        tile = cell.get((u >> 3, v >> 3))
        if tile is None:
            return None
        p = self.tiles[tile * 64 + (v & 7) * 8 + (u & 7)]
        return self.bg_base[p] if p else None

    def weights(self, k):
        """(eva, evb) `k` frames after the layer shows."""
        value = self.values[min(max(k, 0), len(self.values) - 1)]
        return min(value & 31, 16), min(value >> 8 & 31, 16)

    def added(self, k):
        """What is added to each 5-bit channel of the map's colours `k` frames
        after the layer shows."""
        at = [t for t in self.flash if t <= k + 1]
        return self.flash[max(at)] if at else (0, 0, 0)


def of(data):
    """The Gleam of a scene's data, None when its play image lacks it (an
    export made before it)."""
    def make():
        rom = data.effect_image()
        if rom is None or rom[FLASH - 0x08000000:FLASH - 0x08000000 + 8] == b'\xff' * 8:
            return None
        return Gleam(rom, numbers.of(data))
    return data._once('gleam effect', make)


def record(rom):
    """Read all a Gleam reads, for ffta.playdata."""
    Gleam(rom)
