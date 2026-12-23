"""Stop and Stillness (animations 38 and 313): routine 0x080E9920 and its
per-target child 0x080E97F4.

A clock face, a box of tiles at the screen's middle, turns and goes grey; the
child's objects play at the target half way through.
"""
from ffta.gfx.spell import _at, _channels, _colour, _grey, _ramp
from ffta.gfx.spells.esuna import Esuna
from ffta.gfx.spells.numbers import Num

SEQUENCES = 0x083986C0
SECOND = 0x083986CC, 2                  # the child's objects
# the script that greys the clock: its colours, a wait, the fade
GREY = 0x08949224
TURNS = 0x08949268, 0x0894923C          # each half of them turns


class Stop(Esuna):
    MODEL = 0x088F4F6C
    # the map's; the clock's are below
    SCRIPTS = ((0x0894AC90, Num(0x080E9A72, what='map script delay')),)
    CALL = Num(0x080E9A84, what='frames to the second objects')
    BLEND, SOUND = 0x0894D754, 0x08398710
    START = 0

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        animation = 38 if animation is None else animation
        if animation not in (38, 313):
            raise ValueError('animation %d is not of this routine' % animation)
        self.ANIMATION, self.of = animation, int(animation == 313)
        super().__init__(rom, animation, x, y, palette)

    def load(self):
        entry = SEQUENCES + 4 * self.of
        self.load_sequence(int.from_bytes(
            self.rom[entry - 0x08000000:entry - 0x08000000 + 4], 'little'), 5)

    def _particles(self):
        table, count = SECOND
        out = [self.object_entry(table + 24 * i) for i in range(count)]
        for e in out:
            e['start'] += self.CALL
        return out

    def sounds(self):
        later = self.song_events(0x08398718)
        return super().sounds() + [(self.CALL + t, s) for t, s in later]

    def _last(self):
        return max(len(self.blend_values(self.BLEND)[1]),
                   max(self._scripts()))

    def _turns(self, script):
        """The frames a script of rotations (all upward) turns its colours."""
        _, _, _, commands = self._commands(script)
        t, out = 1, set()
        for op, _, length, offset in commands:
            if op != 10:
                t += length
                continue
            for _ in range(_at(self.rom, '<B', script + offset)[0]):
                t += length
                out.add(t)
        return out

    def _scripts(self):
        """The clock's two halves turn while the whole of it fades to grey.
        A turn carries each colour's share of the fade along with it."""
        out = super()._scripts()
        first, count, _, commands = self._commands(GREY)
        wait, frames = commands[0][2], commands[1][2]
        turns = [self._turns(s) for s in TURNS]
        buffer = [_channels(c) for c in self.bg_base[first:first + count]]
        ramps = None
        for t in range(1, max(max(s) for s in turns) + 1):
            k = t - wait - 2
            if 0 <= k < frames:
                for now, three in zip(buffer, ramps):
                    for n, r in enumerate(three):
                        now[n] += r[k + 1] - r[k]
            for half, when in enumerate(turns):
                if t in when:
                    part = slice(5 * half, 5 * half + 5)
                    for row in (buffer, ramps):
                        if row:
                            row[part] = row[part][-1:] + row[part][:-1]
            if t == wait + 1:
                ramps = [[[a] + _ramp(a, _channels(_grey(_colour(c)))[0],
                                      frames) for a in c] for c in buffer]
            out.setdefault(t, []).append(
                (first, [_colour(c) for c in buffer], None))
        return out
