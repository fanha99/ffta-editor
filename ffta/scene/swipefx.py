"""`clip 35..39` and `42..44` of a scene: the map leaves or comes back line by
line (effects 397..406, func_0811E1F8).  Frames count from the `clip`
instruction.

The even lines of the two map layers slide right and the odd ones left, 6
pixels a frame, the middle of the screen first and the top and bottom 40
frames later; a window hides what is past the map's 512 pixels.  35..39 take
the map off the screen while it and the sky darken to black, where they stay;
42..44 bring it back from there.  The units are not moved or darkened.  One
sound.

The darkening steps and the sound are read from the play image
(ffta.playdata).

    Swipe(rom)          what the routine draws from; rom a ROM or play image
"""
from ffta.gfx.spell import Spell, _at, _ramp

STEPS = 0x083A7314          # 10 bytes a way (out, in): a sequence of BLDY
WAITS = 0x083A7328          # frames before it starts, a byte a way
SOUND = 0x083A732C
HEIGHTS = 0x08149FB4        # frames before the sound, a byte a way

OUT, IN = (35, 36, 37, 38, 39), (42, 43, 44)
CLIPS = OUT + IN
SPEED, FAR = 6, 660         # pixels a frame; how far `42..44` start
# frames from the first step of the lines to the end of the window, and the
# rows' waits: 40 at the top and bottom, 0 in the middle
LENGTH = 150
ROWS = [40] + _ramp(40, 0, 80)[:79]
ROWS += ROWS[::-1]
# frames from the instruction to the first step, a task setting the lines up one
# frame before; the effect's start is not read out of the code: seen on event
# 222
LEAD = 4


def lines(way_in, x, k):
    """[(x scrolled to, left, right)] of the 160 screen lines `k` frames after
    the first step (-1: set up, not yet moved), for a camera at `x`; the screen
    pixels left..right - 1 of a line show no map."""
    out = []
    for y, wait in enumerate(ROWS):
        way = 1 if y & 1 else -1
        at = x - way * FAR if way_in else x
        hidden = (0, 240) if way_in else (0, 0)
        for frame in range(min(k + 1, LENGTH)):
            if frame < wait:
                continue
            if not way_in or at != x:
                at += way * SPEED
                edge = at + 240 - 512
                if edge > 0:
                    hidden = max(0, 240 - edge), 240
                if at < 0:
                    hidden = 0, min(240, -at)
            else:
                hidden = 0, 0           # it is back
        out.append((at, *hidden))
    return out


class Swipe(Spell):
    def load(self):
        self.values, self.waits, self.sounds_after = [], [], []
        for way in (0, 1):
            self.values.append(
                [v & 31 for v in self.blend_values(STEPS + 10 * way)[1]])
            self.waits.append(_at(self.rom, '<B', WAITS + way)[0])
            self.sounds_after.append(_at(self.rom, '<B', HEIGHTS + way)[0])
        self.song = self.song_events(SOUND)[0]      # (tick, song)

    def level(self, way_in, k):
        """The sixteenths of black on the map and the sky `k` frames after the
        first step, or None while the steps still wait."""
        step = k + 1 - self.waits[way_in]
        if step < 0:
            return None
        values = self.values[way_in]
        return values[min(step, len(values) - 1)]


def of(data):
    """The Swipe of a scene's data, None when its play image lacks it (an
    export made before it)."""
    def make():
        rom = data.effect_image()
        if rom is None or rom[STEPS - 0x08000000:STEPS - 0x08000000 + 8] == b'\xff' * 8:
            return None
        return Swipe(rom)
    return data._once('swipe effect', make)


def record(rom):
    """Read all a Swipe reads, for ffta.playdata."""
    Swipe(rom)
