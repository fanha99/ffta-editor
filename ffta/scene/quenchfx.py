"""`clip 5` of a scene (effect 367, routine 0x0811B1C8): a light of the map
goes out.  A palette script brightens the colours of the map's row 5 and then
takes them to black; when it has ended, colour 159 is made black and two
rectangles of the ground layer are filled with a tile of that colour.  Both
stay until the map is loaded again.  The routine does not copy the cells to
the screen: they show once the camera has moved, and in what is made from the
layers afterwards (the window of `clip 6`).

Frames count from the `clip` instruction; `quench.lead` is the engine's.
"""
from ffta.scene import effectfiles, numbers
from ffta.scene import effectparts as parts

NAME = 'quench'
CLIPS = (5,)
_DARK = 0x9F            # the routine writes this colour of the map, 0

PARTS = (
    parts.songs(0x083A69E8, 1),
    parts.Script('script', 0x0894C758, 'what the map\'s colours 81..95 do'),
    effectfiles.Table('rects', 0x083A69F0,
                      (('left', 'B'), ('_a', 'B'), ('top', 'B'), ('_b', 'B'),
                       ('right', 'h'), ('bottom', 'h'), ('_c', 'I')), 2,
                      'the cells of the ground layer painted black: right and '
                      'bottom are past the last'),
    parts.Fixed('fill', 0x0811B298, (('entry', 'H'),), 1,
                'the screen entry they are filled with'),
)


class Script(parts.Played):
    """The palette script on the map's colours."""

    def load(self):
        pass


class Show:
    actors = ()

    def __init__(self, found, n):
        self.found, self.n = found, n
        self.sounds = [(n.quench_lead + tick, song)
                       for tick, song in found['sounds']]
        self.length = n.clip[5]

    def start(self, stage, units):
        """The show of this scene: the script starts from the map's colours."""
        out = Show(self.found, self.n)
        colours = stage.map_palette()
        made = Script(self.found, palette=list(colours))
        out.changes = made.palette_frames(self.found['script'])
        out.end = max(out.changes) + 1      # the routine sees the task gone
        out.length = max(out.length, self.n.quench_lead + out.end + 1)
        return out

    def player(self, x=120, y=96, palette=None):
        return None, []

    def act(self, stage, units, k):
        j = k - self.n.quench_lead
        for first, colours, _ in self.changes.get(j, ()):
            stage.paint({first + i: c for i, c in enumerate(colours)})
        if j == self.end:
            (entry,), = self.found['fill']
            stage.paint({_DARK: 0})
            stage.filled += tuple(
                (left, top, right, bottom, entry)
                for left, top, right, bottom in self.found['rects'])
            stage.filled_at = tuple(stage.camera)


def of(data, n):
    found = effectfiles.load(data, NAME)
    return found and Show(found, numbers.of(data))
