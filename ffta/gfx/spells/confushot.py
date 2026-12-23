"""The status shots, Confushot to Stopshot (animations 234..238): routine
0x0810533C.

A BG2 animation on the target with a blend, three palette scripts and a song;
when the status takes, one particle object and a second song follow.  The
attacker's pose and the target's reaction are not drawn.
"""
from ffta.gfx.spell import Burst, Spell, _at
from ffta.gfx.spells.numbers import Num

FIRST = 234
LOADER, LOADED = 0x0839F9C0, 2
COLOURS = 0x0839FA64        # u32 by shot: rows 6, 7 and 8 of the background
OBJECTS = 0x088E9C70        # object colours, row 6 from the block's row below
SCRIPTS = 0x0839FA78        # three u32 by shot
PARTICLES = 0x0839FA50      # u32 by shot: one object
PICTURE, BASE = 0x088EDC04, 0x3CB
BLEND = 0x0894D7E4
SOUND, SECOND = 0x0839FB20, 0x0839FB28


class Confushot(Burst):
    IDS = range(FIRST, FIRST + 5)
    SEQUENCE, LOADED = LOADER, LOADED
    BURST, BASE, BLEND = PICTURE, BASE, BLEND
    ROWS = tuple(Num(0x08149E38 + i, what='object colour row of a shot',
                     code='B', least=0, most=15) for i in range(5))

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        animation = FIRST if animation is None else animation
        if animation not in self.IDS:
            raise ValueError('animation %d is not of this routine' % animation)
        self.v = animation - FIRST
        Spell.__init__(self, rom, x, y, palette)
        self.before = list(palette or [0] * 256)

    def load(self):
        super().load()
        block = _at(self.rom, '<I', COLOURS + 4 * self.v)[0]
        for row in (6, 7, 8):
            self.load_palette(block, self.bg_base, row * 16 + 1)
        line = self.colour_rows(OBJECTS)[self.ROWS[self.v]]
        self.obj_base[6 * 16 + 1:6 * 16 + 1 + len(line)] = line

    def _after(self):
        """The frame the particle object is made on: the picture and the
        scripts have ended."""
        return max(self._played()) + 1

    def _particles(self):
        # the game starts it only when the status takes (0x080DD670)
        e = self.object_entry(_at(self.rom, '<I', PARTICLES + 4 * self.v)[0])
        e['start'] += self._after()
        return [e]

    def _scripts(self):
        return self.scripts([(s, None) for s in _at(
            self.rom, '<3I', SCRIPTS + 12 * self.v)])

    def sounds(self):
        return (self.song_events(SOUND)
                + [(self._after() + t, s)
                   for t, s in self.song_events(SECOND)])
