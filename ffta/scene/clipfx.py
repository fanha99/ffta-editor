"""`clip 48` and `clip 49` of a scene: a unit comes out of, or goes into,
light and sparks (effects 357 and 356, both func_080E3388; 357 is the one
that brings it).  Frames count from the `clip` instruction.

The routine copies the unit's picture to BG3 and adds it to what is under it,
eva sixteenths rising to 16 (`UP`); then the unit itself is shown or hidden
and eva falls back to 0 (`DOWN`).  Sparks: particle objects, from the start
for the unit coming, from the swap for the one going.  One song.

The colours and tiles are those `spells/` of an export holds; the ramps, the
object lists and the song are read from the play image (ffta.playdata).

    Clip(rom)           what the routine draws from; rom a ROM or play image
"""
from ffta.gfx.screens_gba import rgb
from ffta.gfx.spell import Spell, _at
from ffta.scene import numbers

SEQUENCE, LOADED = 0x083960A8, 2    # loader entries: colours, tiles
UP, DOWN = 0x083960F8, 0x08396102   # blend ramps
PARTICLES = 0x083960F0              # [object list] of going, of coming
SONG = 0x0839610C

# whether the effect brings the unit, by `clip n`
CLIPS = {48: True, 49: False}


class Clip(Spell):
    def __init__(self, rom, n=None):
        self.n = n or numbers.from_rom(rom)
        super().__init__(rom)

    def length(self, appear):
        """Frames from the first step to BG3 off."""
        return self.n.clipfx_length[appear]

    def load(self):
        self.load_sequence(SEQUENCE, LOADED)
        self.up = [v & 31 for v in self.blend_values(UP)[1]]
        self.down = [v & 31 for v in self.blend_values(DOWN)[1]]
        self.lists = [self.object_entry(
            _at(self.rom, '<I', PARTICLES + 4 * i)[0]) for i in (0, 1)]
        self.song = self.song_events(SONG)[0]       # (tick, song)

    def eva(self, appear, k):
        """The sixteenths of the unit's picture added, `k` frames after the
        first step; None when BG3 is off."""
        if not 0 <= k < self.length(appear):
            return None
        swap = self.n.clipfx_swap
        if k < swap:
            return self.up[min(k, len(self.up) - 1)]
        return self.down[min(k - swap, len(self.down) - 1)]

    def sparks(self, appear, k, x, y):
        """[(x, y, w, h, [(x, y, (r, g, b))])] of the spark objects on frame
        `k`, for a unit at (x, y) of the screen; back to front."""
        begin = 0 if appear else self.n.clipfx_swap
        found = self.objects([self.lists[appear]], (x, y), begin)
        out = []
        for a0, a1, a2 in reversed(found.get(k, ())):
            left, top = a1 & 0x1FF, a0 & 0xFF
            left, top = left - 512 * (left >= 256), top - 256 * (top >= 160)
            out.append((left, top, [
                (px, py, rgb(self.obj_base[(a2 >> 12) * 16 + p]))
                for px, py, p in self._object_pixels(a0, a1, a2 & 0x3FF,
                                                     0, 0)]))
        return out


def of(data):
    """The Clip of a scene's data (romdata, assetdata), None when its play
    image lacks the effect (an export made before it)."""
    def make():
        rom = data.effect_image()
        if rom is None or rom[SONG - 0x08000000:SONG - 0x08000000 + 8] == b'\xff' * 8:
            return None
        return Clip(rom, numbers.of(data))
    return data._once('clip effect', make)


def record(rom):
    """Read all a Clip reads, for ffta.playdata."""
    clip = Clip(rom)
    for appear in CLIPS.values():
        for k in range(clip.length(appear)):
            clip.sparks(appear, k, 120, 100)
