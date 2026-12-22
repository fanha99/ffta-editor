"""`clip 14`, `15` and `18` of a scene: a unit flies from a point of the map to
its own place, a picture on BG3 added to the screen, and is there when it
arrives (effects 376, 377, 380, func_0811C2E8).  Frames count from the `clip`
instruction.

The unit is that of the effect's record (the game's table of what each `clip`
is about).  Its picture fades in over WAIT frames while it waits, goes in a
straight line of the screen over GLIDE frames, and turns solid over WAIT
more.  One sound.

The start points, the blend steps and the sound are read from the play image
(ffta.playdata).

    Flight(rom)         what the routine draws from; rom a ROM or play image
"""
from ffta.gfx.spell import Spell, _at, _ramp

CUES = 0x083A8194           # 4 bytes a `clip`: kind, actors
POINTS = 0x083A6C18         # s16 x, y of the map picture, by effect - 0x178
BLEND = 0x0894DD84
SOUND = 0x083A6C10

CLIPS = (14, 15, 18)
WAIT, GLIDE = 40, 90        # in the code
RISE = 8                    # the start is this much higher than its point
# frames from the instruction to the first step of the blend: a task copies
# the unit's picture to the background first (func_080DB00C); no one number in
# the code, seen on event 25
LEAD = 8
# from there to the unit shown: WAIT, GLIDE, WAIT, and the steps' task ends
LENGTH = WAIT + GLIDE + WAIT


class Flight(Spell):
    def load(self):
        self.values = self.blend_values(BLEND)[1]
        self.actors, self.points = {}, {}
        for n in CLIPS:
            _, self.actors[n] = _at(self.rom, '<2B', CUES + 4 * (n - 1))
            self.points[n] = _at(self.rom, '<2h', POINTS + 4 * (n - 14))
        self.song = self.song_events(SOUND)[0]      # (tick, song)

    def place(self, start, end, k):
        """Where on the screen the unit's position is `k` frames after the
        first step, from `start` to `end`."""
        step = min(max(k - WAIT + 1, 0), GLIDE)
        if not step:
            return start
        return tuple(_ramp(a, b, GLIDE)[step - 1] if a != b else a
                     for a, b in zip(start, end))

    def weights(self, k):
        """(eva, evb) `k` frames after the first step."""
        value = self.values[min(max(k, 0), len(self.values) - 1)]
        return value & 31, value >> 8 & 31


def of(data):
    """The Flight of a scene's data, None when its play image lacks it (an
    export made before it)."""
    def make():
        rom = data.effect_image()
        if rom is None or rom[BLEND - 0x08000000:BLEND - 0x08000000 + 8] == b'\xff' * 8:
            return None
        return Flight(rom)
    return data._once('flight effect', make)


def record(rom):
    """Read all a Flight reads, for ffta.playdata."""
    Flight(rom)
