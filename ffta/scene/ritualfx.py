"""`clip 30` of a scene (effect 392 + ..., routine 0x0811D4A0): the unit of
the clip's record strikes a pose, two white rings close over its head with a
burst of light (task 0x0811D218), Holy's pillar comes down (task 0x080E5310)
and under it the second unit of the record stands in its place.

The pillar is ffta.gfx.spells.holy's second part, over the tiles the clip's
own loader puts up; the burst's blend weights are `clip 32`'s record.

Frames count from the `clip` instruction; `ritual.lead` is the loader's.
"""
from ffta.gfx.spell import Frame, _at, _ramp
from ffta.gfx.spells import holy
from ffta.scene import effectfiles, numbers, portalfx
from ffta.scene import effectparts as parts

NAME = 'ritual'
CLIPS = (30,)
_BURST = 0x08503B78             # the burst's object resource

PARTS = (
    parts.cue(30),
    parts.entries(0x083A6DC4 + 12, 7),
    parts.loads(0x083A6D8C, 6),
    parts.colouring(0x083A6D6C, 3),
    parts.layout('layout', 0x083A6DBC),
    parts.particles('burst', 0x083A6E24, 1),
    parts.Cells('pictures', _BURST, range(30, 42), 'the pieces of the burst\'s '
                'pictures'),
    parts.Steps('steps', _BURST, (2,), 'picture and frames of each step of '
                'the burst'),
    parts.songs(0x083A6E3C, 1),
)


def _load_tiles(spell, blocks):
    """The loader's tiles; a 1-bit block is drawn in the colour its record
    names."""
    values = [value & 0xFF for _, value in spell.found['loads']]
    parts.Played.load_tiles(spell, [
        [p and add for p in pixels] if add and max(pixels) == 1 else pixels
        for pixels, add in zip(blocks, values)])


class Ring(parts.Played):
    """The first part on the unit at (x, y) of the screen: {frame of the
    clip: ...} from frame `begin` on."""

    def __init__(self, found, loaded, blend, n, x=120, y=96, palette=None):
        self.loaded_data, self.blend_rows, self.n = loaded, blend, n
        super().__init__(found, x, y - n.ritual_above, palette)

    def load(self):
        tiles, colours = self.loaded_data
        _load_tiles(self, tiles)
        self.load_colours(colours)
        self.use_cells(_BURST, self.found['pictures'])
        (base, row), = self.found['layout']
        self.bg_base[row * 16:row * 16 + 16] = [0x7FFF] * 16    # the task's
        self.white = [base | row << 12] * 1024      # one solid tile

    def made(self, begin):
        """({frame: Frame}, the frame the burst has ended)."""
        n = self.n
        burst = self.particle_frames(_BURST, self.found['burst'],
                                     self.found['steps'], (self.x, self.y),
                                     begin)
        control, weights = self.weights(self.blend_rows)
        radii = list(zip(_ramp(n.ritual_outer, 0, n.ritual_shrink),
                         _ramp(n.ritual_inner, 0, n.ritual_shrink)))
        end = max(begin + len(radii), max(burst, default=0))
        out = {}
        for k in range(begin, end + n.ritual_teardown):
            f = Frame()
            f.bg_palette = list(self.bg_base)
            f.obj_palette = list(self.obj_base)
            f.objects = burst.get(k, [])
            f.blend = (control, weights[min(k - begin, len(weights) - 1)])
            if k - begin < len(radii):
                outer, inner = (_disc(self.x, self.y, r)
                                for r in radii[k - begin])
                f.windows = [(self.white, outer - inner)]
            out[k] = f
        return out, end + n.ritual_teardown


def _disc(x, y, radius):
    """The screen pixels of a disc window."""
    rows = portalfx.circle(x, y, radius) if radius else {}
    return {line * 240 + i for line, (a, b) in rows.items()
            for i in range(a, b)}


class Pillar(holy.Holy):
    """Holy's pillar, fixed on the screen, over the clip's tiles."""
    load_colours = parts.Played.load_colours

    def __init__(self, rom, found, loaded, palette=None):
        self.found, self.loaded_data = found, loaded
        super().__init__(rom, palette=palette)

    def load(self):
        tiles, colours = self.loaded_data
        _load_tiles(self, tiles)
        self.load_colours(colours)

    def made(self, lag_at=0, lag=0):
        """([Frame] from the first shown, frames of its longest piece).  The
        game drops `lag` frames at frame `lag_at` of them: the other unit's
        pictures are loading."""
        beam = [c for c, n in self._beam_steps() for _ in range(n)]
        rings = self.objects(self._rings(), begin=0)
        script = self.scripts([(holy.PILLAR_SCRIPT, None)])
        alpha = self.blend_values(holy.BLEND)[1]
        tall = _at(self.rom, '<B', holy.STRETCH)[0]
        length = max(len(beam), max(rings))
        colours, out = list(self.bg_base), []
        for k in range(length + 2):     # the task's frames: 0 sets it up
            for first, new, _ in script.get(k, ()):
                colours[first:first + len(new)] = new
            if not k:
                continue
            f = Frame()
            f.bg_palette, f.obj_palette = list(colours), list(self.obj_base)
            f.blend = 0x3B44, alpha[-1]
            if k <= len(beam):
                f.bg_map = self._cell(beam[k - 1])[0]
                f.stretch = tall
            f.objects = rings.get(k - 1, [])
            out.append(f)
        out[lag_at:lag_at] = [out[lag_at - 1]] * lag if lag_at else []
        return out, length


class Both:
    """The frames of the two, each drawn by the one that made it."""

    def __init__(self, x, y):
        self.x, self.y = x, y

    def compose(self, frame, background):
        return frame.by.compose(frame, background)


class Show:
    def __init__(self, found, loaded, blend, rom, n):
        self.found, self.loaded, self.blend, self.rom, self.n = \
            found, loaded, blend, rom, n
        (_, first, second, _), = found['cue']
        self.actors = (first, second)

    def start(self, stage, units):
        """The show of this scene: its times hang on the unit's picture."""
        n = self.n
        out = Show(self.found, self.loaded, self.blend, self.rom, n)
        look = stage.sprite_set(units[0])
        out.ready = stage._ready(look[0], n.ritual_pose // 4, units[0].facing)
        out.ring = n.ritual_lead + out.ready + n.ritual_wait
        ring = Ring(self.found, self.loaded, self.blend, n,
                    palette=[0] * 256)
        out.pillar = ring.made(out.ring)[1] + n.ritual_pillar
        pillar = Pillar(self.rom, self.found, self.loaded, [0] * 256)
        out.length = (out.pillar + pillar.made()[1] + n.ritual_teardown
                      + n.ritual_tail + 1)
        burst_song = self.found['sounds'][0]
        out.sounds = [(out.ring + burst_song[0], burst_song[1]),
                      (out.pillar, pillar.sounds()[1][1])]
        return out

    def player(self, x=120, y=96, palette=None):
        both = Both(x, y)
        ring = Ring(self.found, self.loaded, self.blend, self.n, x, y,
                    list(palette or [0] * 256))
        pillar = Pillar(self.rom, self.found, self.loaded,
                        list(palette or [0] * 256))
        frames = []
        for k in range(self.length):
            f = Frame()
            f.bg_palette = list(ring.bg_base)
            f.obj_palette = list(ring.obj_base)
            f.by = ring
            frames.append(f)
        fallen = pillar.made(self.n.ritual_swap, self.n.ritual_lag)[0]
        for by, made in ((ring, ring.made(self.ring)[0]),
                         (pillar, dict(enumerate(fallen, self.pillar)))):
            for k, f in made.items():
                if k < self.length:
                    f.by, frames[k] = by, f
        return both, frames

    def act(self, stage, units, k):
        n = self.n
        if k == n.ritual_lead:      # it stands at the pose's event
            stage.animate_actor(units[0], n.ritual_pose // 4,
                                (self.ready - 1, self.length))
        if k == self.pillar + n.ritual_swap and len(units) > 1:
            units[0].hidden = True
            units[1].hidden = False
            stage.still_actor(units[1], n.ritual_pose // 4, 0)
        if k == self.length - 1 and len(units) > 1:
            stage.animate_actor(units[1], n.ritual_pose // 4)


def of(data, n):
    found = effectfiles.load(data, NAME)
    arrival = found and effectfiles.load(data, 'arrival')
    rom = arrival and data.effect_image()
    return rom and Show(found, parts.spell_data(data, found),
                        arrival['blend_burst'], rom, numbers.of(data))
