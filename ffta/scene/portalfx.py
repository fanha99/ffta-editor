"""`clip 12` and `clip 13` of a scene: a round hole opens in the middle of the
screen, showing the map in other colours, its rows waving (effects 374 and
375, func_0811C018).  Frames count from the `clip` instruction.

12 opens a circle of radius 32 over 30 frames, holds it 60 and closes it over
30, its edges wobbling.  13 opens to radius 145 over 60 frames, the screen
going black with it, and leaves the screen black.

The wobble, the waves, the colours, the fade and the two sounds are read from
the play image (ffta.playdata).

    Portal(rom)         what the routine draws from; rom a ROM or play image
"""
from ffta.gfx.spell import Spell, _at, _ramp
from ffta.scene import numbers

WOBBLE = 0x083A6BDC                 # s8 x 20, an edge's offset
WAVES = 0x083A6BF0                  # {frame step, line step, amplitude,
                                    #  phase} x 4: BG2 x, y, BG3 x, y
SONGS = {12: 0x083A6C08, 13: 0x083A6C00}
FADE = 0x0894DD64                   # BLDY of clip 13
COLOURS = 0x088EB4A4                # the hole's palette bank



def radii(n, clip):
    """The radius of each frame of `clip 12` or 13."""
    if clip == 13:
        return _ramp(0, n.portal_full, n.portal_full_grow)
    peak, grow = n.portal_peak, n.portal_grow
    return (_ramp(0, peak, grow) + [peak] * n.portal_hold
            + _ramp(peak, 0, grow))


class Portal(Spell):
    def __init__(self, rom, n=None):
        n = n or numbers.from_rom(rom)
        self.radii = {c: radii(n, c) for c in (12, 13)}
        super().__init__(rom)

    def load(self):
        self.wobble = _at(self.rom, '<20b', WOBBLE)
        self.waves = [_at(self.rom, '<4B', WAVES + 4 * i) for i in range(4)]
        self.colours = self.colour_rows(COLOURS)[0]     # entries 1..15
        self.fade = [v & 31 for v in self.blend_values(FADE)[1]]
        self.songs = {n: self.song_events(a)[0] for n, a in SONGS.items()}

    def window(self, n, k):
        """{screen line: (left, right)} of the hole `k` frames after the first
        radius; right is past the last pixel."""
        radius = self.radii[n][k]
        rows = circle(120, 80, radius) if radius else {}
        if n != 12:                 # its edges are still
            return rows
        steps = (k + 1) // 2        # the two phases move every other frame
        left, right = (19 - steps) % 20, steps % 20
        for y in range(80 - radius, 80 + radius):
            if y < 0:
                continue
            if y > 159:
                break
            a, b = rows.get(y, (0, 0))
            a = max(0, a + self.wobble[left])
            b = b + self.wobble[right]
            b = 240 if b > 239 else b
            rows[y] = a, max(a, b)
            left, right = (left + 1) % 20, (right + 1) % 20
        return rows

    def wave(self, k, sines):
        """[how many lines lower in the map each screen line reads]; `sines`
        the game's table."""
        frame_step, line_step, amplitude, phase = self.waves[1]
        out = []
        for line in range(160):
            v = sines[(phase + frame_step * k + line_step * line) & 255]
            if amplitude == 12:
                v >>= 5
                v += v >> 1
            else:
                v >>= {1: 8, 2: 7}[amplitude]
            out.append(v)
        return out


def circle(x, y, radius):
    """The lines of a disc as func_080D9F60 puts them in a window buffer."""
    rows = {}
    width, offset, decision = radius, 0, 3 - 2 * radius
    while width >= offset:
        for line, half in ((y + offset, width), (y - offset, width),
                           (y + width, offset), (y - width, offset)):
            if 0 <= line < 160:
                rows[line] = max(0, x - half), min(240, x + half + 1)
        if decision >= 0:
            width -= 1
            decision -= 4 * width
        offset += 1
        decision += 2 + 4 * offset
    return rows


def of(data):
    """The Portal of a scene's data, None when its play image lacks it (an
    export made before it)."""
    def make():
        rom = data.effect_image()
        if rom is None or rom[FADE - 0x08000000:FADE - 0x08000000 + 8] == b'\xff' * 8:
            return None
        return Portal(rom, numbers.of(data))
    return data._once('portal effect', make)


def record(rom):
    """Read all a Portal reads, for ffta.playdata."""
    Portal(rom)
