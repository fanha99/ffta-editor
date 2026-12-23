"""`clip 24` to `28` of a scene: a unit casts, a circle opens in which the map
is drawn in other colours and the other side's units stand grey; the map comes
back from the middle and they take their colours one by one (effects 386 to
390, one routine, func_0811CDCC).  Frames count from the `clip` instruction.

The casting is the spell player's (ffta.gfx.spells.casting, casting CASTING).
The window task starts GAP frames after its last frame: a circle at CENTRE
grows to RADIUS over GROW frames, the recoloured map inside; then the same
circle, after DELAY frames, grows over BACK frames with the map as it was
inside.  The units show grey from the window's start, and GAPS frames apart
from each other take their colours over FADE frames.

The casting effect, the gaps, the sound and the colours (those of `clip 12`,
ffta.scene.portalfx) are read from the play image (ffta.playdata); the other
numbers are in the code.

    Grey(rom)           what the routine draws from; rom a ROM or play image
"""
from ffta.gfx.spell import Spell, _at, _ramp
from ffta.gfx.spells.casting import Casting
from ffta.scene import numbers

CUES = 0x083A8194           # 4 bytes a `clip`: kind, actor
GAPS = 0x08149FAC           # u8 x 8, frames after each unit starts
SOUND = 0x083A6D64
CLIPS = (24, 25, 26, 27, 28)
CASTING = 0x402             # casting effect 2 in colours 4, in the code
ANIMATION = 15              # the game's action 0x3C, 4 each
KNEEL = 3                   # the units' pose under grey, action 0xC
HOLD = Casting.HOLD


class Grey(Spell):
    def __init__(self, rom, n=None):
        self.n = n or numbers.from_rom(rom)
        super().__init__(rom)

    def load(self):
        self.gaps = _at(self.rom, '<8B', GAPS)
        self.song = self.song_events(SOUND)[0]

    def caster(self, n):
        """The actor the game's table names."""
        return _at(self.rom, '<2B', CUES + 4 * (n - 1))[1]


class Timeline:
    """What happens when, for a casting with the pose's first event at `ready`
    on `count` units."""

    def __init__(self, gaps, casting, count, n):
        self.n = n
        self.window = n.grey_lead + len(casting) + n.grey_gap
        self.starts = []
        at = self.window + n.grey_grow + n.grey_delay
        for i in range(count):
            self.starts.append(at)
            at += gaps[i & 7]
        self.back = self.window + n.grey_grow + n.grey_delay
        ended = max([self.back + n.grey_back - 1] + self.starts[-1:])
        self.over = ended + 1           # the window is switched off
        self.length = max([ended] + [s + n.grey_fade for s in self.starts[-1:]]) + 2
        self.out, self.in_ = (
            _ramp(0, n.grey_radius, n.grey_grow),
            _ramp(0, n.grey_radius, n.grey_back))

    def circle(self, k):
        """(radius, whether the other colours are inside it) `k` frames after
        the instruction, or None when the map is as it was."""
        if not self.window <= k < self.over:
            return None
        if k <= self.window + self.n.grey_grow:
            return (self.out[k - self.window - 1] if k > self.window
                    else 0), True
        i = k - self.back
        return (0 if i < 0 else self.in_[min(i, self.n.grey_back - 1)]), False

    def grey(self, i, k):
        """How grey unit `i` is `k` frames after the instruction, n.grey_fade: all."""
        if k < self.window:
            return 0
        fade = self.n.grey_fade
        return min(max(fade - (k - self.starts[i] - 1), 0), fade)


def greyed(c, level, fade):
    """A colour (r, g, b) of 5 bits, `level` of `fade` of the way to its
    grey."""
    grey = (30 * c[0] + 59 * c[1] + 11 * c[2]) // 100
    return tuple(v + (grey - v) * level // fade for v in c)


def of(data):
    """The Grey of a scene's data, None when its play image lacks it (an
    export made before it)."""
    def make():
        rom = data.effect_image()
        at = GAPS - 0x08000000
        if rom is None or rom[at:at + 8] == b'\xff' * 8:
            return None
        return Grey(rom, numbers.of(data))
    return data._once('grey effect', make)


def record(rom):
    """Read all this reads, for ffta.playdata."""
    grey = Grey(rom)
    for n in CLIPS:
        grey.caster(n)
    casting = Casting(rom, CASTING, caster=(0, 0), ready=15)
    casting.frames()
    casting.sounds()
