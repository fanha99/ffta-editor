"""`clip 19` of a scene (effect 381, routine 0x0811C860): rays of light out of
the unit of the clip's record, then it goes white and dissolves (task
0x080DF31C).  Frames count from the `clip` instruction.

The rays: a loader sequence, one map on BG2 added onto the screen (blend
sequence 0x0894D69C), its centre at the unit, and three palette scripts.  The
dissolve: a copy of the unit brightened 8/16 towards white is added onto it in
steps (blend sequence 0x0839565C); then the unit is hidden, a window object
cuts the copy away from below and sparks go up.

`clip 20` and `21` share the routine; only test events have them.
"""
from ffta.gfx.spell import Spell, Frame
from ffta.scene import unitfx

CLIPS = (19,)
SEQUENCE, LOADED = 0x083A6C7C, 8    # the loader's
RAYS_MAP = 0x5800           # VRAM offset the loader makes the map at
CENTRE = (120, 96)          # the map's pixel that goes on the unit
SCRIPTS = (0x0894C7E4, 0x0894C818, 0x0894AC90)
BLEND = 0x0894D69C          # the rays': BLDCNT and weights
WHITE = 0x0839565C          # the copy's weights, 0 to 16
PIECES = 0x0839562C         # two particle objects: the window, the sparks
TILES = (0x3ED, 0x3E6)      # their first tiles and palette, set over the
PALETTE = 7                 # table's (0x080DF3C8)
ABOVE = 0                   # 20 with flag 0x20, which clip 19 does not set
LIGHT = 8                   # sixteenths towards white of the copy
SONGS = (0x083A6CDC, 0x08395668)    # the rays', the dissolve's

# seen on event 69: the loaders take frames of their own
RAYS = 26                   # the scripts begin
SHOWN = 52                  # frames of them: the last ends at 51
WHITEN = 86                 # the copy's weights begin
HIDE = 104                  # the unit is hidden, the objects begin
COPY = 70                   # frames the copy stays after (0x080DF5D4)
LENGTH = 183                # of the whole clip


def record_of(rom):
    """The unit the clip is on."""
    return unitfx.units(rom, CLIPS[0])[0]


class Beam(Spell):
    """The clip on the unit at (x, y) of the screen, over the map's colours."""

    def __init__(self, rom, x=120, y=96, palette=None):
        super().__init__(rom, x, y, palette)

    def load(self):
        self.load_sequence(SEQUENCE, LOADED)

    def _pieces(self, i):
        entry = self.object_entry(PIECES + 24 * i)
        entry.update(base=TILES[i], palette=PALETTE)
        return entry

    def _at(self):
        return self.x, self.y - ABOVE

    def _window(self):
        return self.objects([self._pieces(0)], self._at(), HIDE)

    def frames(self):
        rays = self.scripts([(a, None) for a in SCRIPTS])
        control, weights = self.blend_values(BLEND)
        sparks = self.objects([self._pieces(1)], self._at(), HIDE)
        sounds = [(RAYS, self.song_events(SONGS[0])),
                  (HIDE, self.song_events(SONGS[1]))]
        colours, out = list(self.bg_base), []
        made = self.screen_map(RAYS_MAP)
        for k in range(LENGTH):
            f = Frame()
            for first, new, _ in rays.get(k - RAYS, ()):
                colours[first:first + len(new)] = new
            f.bg_palette = list(colours)
            f.obj_palette = list(self.obj_base)
            if RAYS <= k < RAYS + SHOWN:
                f.bg_map = made
                f.scroll = (CENTRE[0] - self.x, CENTRE[1] - self.y)
                i = min(k - RAYS, len(weights) - 1)
                f.blend = (control, weights[i])
            f.objects = sparks.get(k, [])
            f.sounds = [s for start, events in sounds
                        for t, s in events if start + t == k]
            out.append(f)
        return out

    def sounds(self):
        return [(k, s) for k, f in enumerate(self.frames()) for s in f.sounds]

    def weight(self, k):
        """Sixteenths of the white copy added on frame k, None when off."""
        if not WHITEN <= k < HIDE + COPY:
            return None
        values = self.blend_values(WHITE)[1]
        return values[min(k - WHITEN, len(values) - 1)] & 31

    def cut(self, k):
        """{(x, y) of the screen} where the window takes the copy away."""
        out = set()
        for a0, a1, a2 in self._window().get(k, ()):
            x, y = a1 & 0x1FF, a0 & 0xFF
            x, y = x - 512 * (x >= 256), y - 256 * (y >= 160)
            out.update((i, j) for i, j, _ in
                       self._object_pixels(a0, a1, a2 & 0x3FF, x, y))
        return out


def image(data):
    """The image the effect is read from, None when the play image lacks it
    (an export made before it)."""
    rom = data.effect_image()
    at = PIECES - 0x08000000
    return None if rom is None or rom[at:at + 4] == b'\xff' * 4 else rom


def record(rom):
    """Read all this reads, for ffta.playdata."""
    record_of(rom)
    beam = Beam(rom, palette=[0] * 256)
    beam.frames()               # compose and cut read the tiles loaded only
    beam.weight(WHITEN)
    beam._window()
