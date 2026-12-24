"""`clip 6` and `clip 7` of a scene (routines 0x0811B2A0 and 0x0811B3B0): the
map takes other colours inside a circle that opens to the whole screen, and
gets its own back from the bottom up, behind a ragged edge of window objects.
The units keep theirs.

The colours are those of `clip 12` (ffta.scene.portalfx).  Frames count from
the `clip` instruction; `recolour.lead` and `recolour.sweep` are the loaders'.
"""
from ffta.scene import effectfiles, numbers, portalfx
from ffta.scene import effectparts as parts

NAME = 'recolour'
CLIPS = (6, 7)
_EDGE = 0x08507C68                  # the edge's object resource

PARTS = (
    parts.songs(0x083A6A08, 1),
    parts.songs(0x083A6A9C, 1, 'restore_sounds'),
    parts.loads(0x083A6A10, 1),
    parts.entries(0x083A6A18, 1),
    parts.particles('edge', 0x083A6A24, 5),
    parts.Cells('edge_pictures', _EDGE, range(13), 'the pieces of the edge\'s '
                'pictures'),
    parts.Steps('edge_steps', _EDGE, (0,), 'their pictures and frames'),
    effectfiles.Table('timers', 0x08149F88, (('frame', 'B'),), 5,
                      'the frames at which the window over the old colours '
                      'rises'),
    effectfiles.Table('lines', 0x08149F8D, (('line', 'B'),), 5,
                      'and the line it then starts at'),
)


class Edge(parts.Played):
    """The edge's objects."""

    def __init__(self, found, tiles):
        self.tiles = tiles
        super().__init__(found)

    def load(self):
        self.load_tiles(self.tiles)
        self.use_cells(_EDGE, self.found['edge_pictures'])


class Show:
    actors = ()

    def __init__(self, found, tiles, clip, n):
        self.clip, self.n = clip, n
        self.length = n.clip[clip]
        songs = found['sounds' if clip == 6 else 'restore_sounds']
        start = n.recolour_lead if clip == 6 else n.recolour_sweep
        self.sounds = [(start + tick, song) for tick, song in songs]
        if clip == 6:
            self.end = n.recolour_lead + n.recolour_grow
            self.radii = portalfx._ramp(0, n.recolour_radius, n.recolour_grow)
            return
        self.steps = [(t, y) for (t,), (y,) in zip(found['timers'],
                                                    found['lines'])]
        # the window is off two frames after its last step
        self.end = n.recolour_sweep + self.steps[-1][0] + 2
        spell = self.spell = Edge(found, tiles)
        self.edge = spell.particle_frames(_EDGE, found['edge'],
                                          found['edge_steps'],
                                          (n.recolour_sweep_x, 0),
                                          n.recolour_sweep)

    def player(self, x=120, y=96, palette=None):
        return None, []

    def act(self, stage, units, k):
        # building the window sets the camera anew, so the screen's maps are
        # made from the layers again (0x080D8384, 0x0801E0DC)
        stage.filled_at = None
        if k >= self.end:
            stage.recoloured = self.clip == 6

    def opened(self, k):
        """({screen line: (left, right)}, {(x, y)}) where the map shows the
        other way round `k` frames after the instruction, or None."""
        if k >= self.end:
            return None
        n = self.n
        if self.clip == 6:
            j = k - n.recolour_lead
            if j <= 0:
                return None
            return portalfx.circle(n.recolour_x, n.recolour_y,
                                   self.radii[j - 1]), set()
        j = k - n.recolour_sweep
        top = 160
        for timer, line in self.steps:
            if j >= timer:
                top = line
        dots = set()
        for a0, a1, a2 in self.edge.get(k, ()):
            x, y = a1 & 0x1FF, a0 & 0xFF
            x, y = x - 512 * (x >= 256), y - 256 * (y >= 160)
            dots.update((i, j) for i, j, _ in
                        self.spell._object_pixels(a0, a1, a2 & 0x3FF, x, y))
        return {line: (0, 240) for line in range(top, 160)}, dots


def of(data, n):
    found = effectfiles.load(data, NAME)
    if not found or not portalfx.of(data):
        return None
    tiles = [effectfiles.spell_tiles(data, block)
             for block, _ in found['loads']]
    return Show(found, tiles, n, numbers.of(data))
