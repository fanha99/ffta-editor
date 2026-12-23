"""The first part of `clip 51` (ffta.scene.grimoirefx; task 0x0811EF58): the
book flies down the sky, showing only below and right of a window that goes
with it, sparks flying off its pages.

A background model on BG3 (map resource 0x088F3A38) turns its pages; 0x0811ED40
starts a spark at the frames of a table, 0x0811EE48 one of the trail behind
every few frames.
"""
from ffta.gfx.spell import _ramp
from ffta.scene import effectfiles
from ffta.scene import effectparts as parts

NAME = 'grimoire_book'

_MODEL = 0x088F3A38             # the book: u16 flags 000C, steps at, cells
_SPARKS = 0x085087D8            # the sparks' object resource
_LAYER = 3
_BLEND = 0x0894DED0

PARTS = (
    parts.entries(0x083A7394 + 12, 2),
    parts.loads(0x083A7384, 2),
    parts.colouring(0x083A7374, 1),
    parts.Model('book', _MODEL, 9, 'the book: the tile numbers of its '
                'pictures'),
    parts.ModelSteps('turning', _MODEL, 'which picture of the book shows how '
                     'long, over and over'),
    parts.Script('glow', 0x0894CF90, 'the book\'s colours as it appears'),
    parts.Script('fade', 0x0894CFBC, 'and as it goes'),
    parts.Blend('blend', _BLEND, 'how see-through the sparks are'),
    effectfiles.Table('tile', 0x0811F09C, (('tile', 'H'), ('_', 'H')), 1,
                      'the tile number the book\'s first tile has'),
    effectfiles.Table('flight', 0x0811F0AC, (('frames', 'H'), ('_', 'H')), 1,
                      'frames of the flight'),
    effectfiles.Table('leaving', 0x0811F1FC, (('frame', 'H'), ('_', 'H')), 1,
                      'the frame of the flight the colours start to go'),
    effectfiles.Table('when', 0x083A7504, (('frame', 'H'),), 22,
                      'the frame of the flight each spark starts'),
    effectfiles.Table('sequence', 0x083A7530, (('sequence', 'B'),), 22,
                      'which pictures each spark shows'),
    effectfiles.Table('motion', 0x083A7546, (('motion', 'B'),), 22,
                      'which row of motions each spark flies by'),
    effectfiles.Table('x', 0x083A755C, (('x', 'B'),), 22,
                      'where each spark starts, right of the book'),
    effectfiles.Table('y', 0x083A7572, (('y', 'B'),), 22, 'and below it'),
    effectfiles.Table('motions', 0x083A7588,
                      (('frames', 'B'), ('_', 'B'), ('x', 'h'), ('y', 'h'),
                       ('_b', 'H')), 4, 'the sparks\' ways: frames, and how '
                      'far right and down'),
    effectfiles.Table('trail_motion', 0x083A75A8, (('motion', 'B'),), 64,
                      'which row of trail_motions each mote flies by'),
    effectfiles.Table('trail_x', 0x083A75E8, (('x', 'B'),), 64,
                      'where each mote of the trail starts'),
    effectfiles.Table('trail_y', 0x083A7628, (('y', 'B'),), 64, 'and below'),
    effectfiles.Table('trail_motions', 0x083A7668,
                      (('frames', 'B'), ('_', 'B'), ('x', 'h'), ('y', 'h'),
                       ('_b', 'H')), 8, 'the motes\' ways'),
    parts.Cells('pictures', _SPARKS, range(17), 'the pieces of the sparks\' '
                'pictures'),
    parts.Steps('steps', _SPARKS, (0, 1, 2), 'picture and frames of each step '
                'of the sparks (2: the trail)'),
)


def _way(ramp_from, to, frames):
    """Positions of an object: where it is made, then a step a frame."""
    return [ramp_from] + _ramp(ramp_from, to, frames)


class Book:
    def __init__(self, clip, found, loaded):
        n = clip.n
        self.found = found
        clip.load(found, loaded)
        self.start = n.grimoire_lead
        flight, = found['flight'][0]
        self.flight = flight
        self.xs = _way(n.grimoire_x, n.grimoire_to_x, flight)
        self.ys = _way(n.grimoire_y, n.grimoire_to_y, flight)
        self.gone = self.start + 1 + flight
        clip.script(found['glow'], self.start - 1)
        clip.script(found['fade'], self.start + found['leaving'][0][0] - 1)
        self.control, weights = clip.weights(found['blend'])
        self.weights = weights[-1]
        self.maps = [None] * len(found['turning'])
        sequences = {}
        for sequence, _, cell, frames in found['steps']:
            sequences.setdefault(sequence, []).append((cell, frames))
        pieces = {}
        for cell, _, a0, a1, tile in found['pictures']:
            pieces.setdefault(cell, []).append((a0, a1, tile))
        self.model = {}
        for cell, _, line in found['book']:
            self.model.setdefault(cell, []).append(line)
        dest = found['entries'][1][4]
        base = (dest - 0x06010000) // 32
        row = found['colouring'][0][1]
        self.sparks = {}                # frame: [OAM entries]
        for i, (when,) in enumerate(found['when']):
            if when >= flight:          # the flight is over: none starts
                continue
            self._spark(self.start + 1 + when,
                        self.xs[when + 1] + n.grimoire_spark_x + found['x'][i][0],
                        self.ys[when + 1] + n.grimoire_spark_y + found['y'][i][0],
                        found['motions'][found['motion'][i][0]],
                        sequences[found['sequence'][i][0]], pieces, base, row)
        every = n.grimoire_every
        i, t = 0, every - 1
        while t < flight and i < len(found['trail_x']):
            self._spark(self.start + 1 + t,
                        self.xs[t + 1] + n.grimoire_trail_x
                        + found['trail_x'][i][0],
                        self.ys[t + 1] + n.grimoire_trail_y
                        + found['trail_y'][i][0],
                        found['trail_motions'][found['trail_motion'][i][0]],
                        sequences[2], pieces, base, row, 1)
            i, t = i + 1, t + every

    def _spark(self, born, x, y, motion, steps, pieces, base, row,
               priority=0):
        frames, dx, dy = motion
        xs, ys = _way(x, x + dx, frames), _way(y, y + dy, frames)
        k = 0
        for i, (cell, held) in enumerate(steps):
            # it is taken down a frame after its last picture
            for _ in range(held + (i == len(steps) - 1)):
                at = min(k + 1, frames)
                px, py = xs[at], ys[at]
                self.sparks.setdefault(born + k, []).extend(
                    ((a0 & 0xFF00) | (py + (a0 & 0xFF)) & 0xFF,
                     (a1 & 0xFE00) | (px + (a1 & 0x1FF)) & 0x1FF,
                     (tile + base + (priority << 10) + (row << 12)) & 0xFFFF)
                    for a0, a1, tile in pieces.get(cell, ()))
                k += 1

    def _map(self, cell):
        if self.maps[cell] is None:
            entries = [0x3FF] * 1024
            base = self.found['tile'][0][0]
            row = self.found['colouring'][0][1]
            for r, line in enumerate(self.model[cell]):
                for c, v in enumerate(line):
                    if v != 0x3FF:
                        entries[r * 32 + c] = (v + base + (row << 12)) & 0xFFFF
            self.maps[cell] = entries
        return self.maps[cell]

    def frame(self, clip, k, screen):
        screen.objects += self.sparks.get(k, [])
        if k < self.start:
            return
        screen.blend(self.control, self.weights)     # the sparks outlive it
        if k >= self.gone:
            return
        t = min(k - self.start, self.flight)
        x, y = self.xs[t], self.ys[t]
        turning = self.found['turning']
        length = sum(held for _, _, held in turning)
        at = (k - self.start) % length
        for _, cell, held in turning:
            if at < held:
                break
            at -= held
        screen.text(_LAYER, 0, self._map(cell), 32, 2, -x, -y)
        screen.window(x, 240, y, 160, 0x3F, 0x37)
