"""Sensor, Blitz, Mog Peek and Take Aim (animations 81, 134, 112, 174):
routine 0x080F38C4.

A picture on BG2 at the target with a palette script and a blend, four
particle objects and a song.  Mog Peek and Take Aim start a child
(0x080F378C) that waits, has the attacker take its pose and then shows one more
object.  The target's reaction and the attacker are not drawn.
"""
from ffta.gfx.spell import SWING, Frame, Spell, _at, boxed
from ffta.gfx.spells.numbers import Num, Own

LOADER, LOADED = 0x0839AC1C, 5
PICTURE = 0x088F46F0                    # u8 wide, high, x, y
MAP = 0x5800
OBJECTS = 0x0839AC58
SCRIPT, BLEND = 0x08949D48, 0x0894D69C
SOUND = 0x0839AD00

# 112 and 174
COLOURS = 0x088EA990                    # its row 1 is object row 6
LATE_SCRIPT = 0x08949FC0                # in place of SCRIPT
POSE = 0x0839ACF8
ARROW, ARROW_SOUND = 0x0839ACB8, 0x0839AD08


class Sensor(Spell):
    IDS = (81, 134, 112, 174)
    LATE = (112, 174)
    SETUP = Own('setup.sensor', 1, '81, 112, 134, 174: frame it starts on')
    LIFT = Num(0x080F39E8, what='picture above the target', taken=True,
               least=0)
    COUNT = Num(0x080F3A28, what='particles count')
    POSE_WAIT = Num(0x080F37C4, what='frames after the pose')
    ARROW_DELAY = Num(0x080F3856, what='arrow sound delay')

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        if animation not in (None,) + self.IDS:
            raise ValueError('animation %d is not of this routine' % animation)
        self.late = animation in self.LATE
        super().__init__(rom, x, y, palette)

    def load(self):
        self.load_sequence(LOADER, LOADED)
        if self.late:
            line = self.colour_rows(COLOURS)[1]
            self.obj_base[97:97 + len(line)] = line

    def _attack(self):
        """(the frame the pose starts on, the one it shows its second event,
        the one it ends on)."""
        events, length = self.pose(self.holds(POSE))
        start = self.SETUP + self.POSE_WAIT + 1
        return start, start + events[2] + 1, start + length

    def _script(self):
        return LATE_SCRIPT if self.late else SCRIPT

    def _picture(self):
        _, _, ax, ay = _at(self.rom, '<4B', PICTURE)
        return self.screen_map(MAP), ax, ay

    def _particles(self):
        return [self.object_entry(OBJECTS + 24 * i) for i in range(self.COUNT)]

    def sounds(self):
        out = [(self.SETUP + t, s) for t, s in self.song_events(SOUND)]
        if self.late:
            start, ready, _ = self._attack()
            out.append((ready, SWING()))
            out += [(ready + self.ARROW_DELAY + t, s)
                    for t, s in self.song_events(ARROW_SOUND)]
        return out

    def frames(self):
        picture, ax, ay = self._picture()
        objects = self.objects(self._particles(), begin=self.SETUP + 1)
        scripts = {self.SETUP + t: v
                   for t, v in self.scripts([(self._script(), None)]).items()}
        control, alpha = self.blend_values(BLEND)
        sounds = self.sounds()
        last = max(max(objects), max(scripts))
        end = last + 2
        if self.late:
            _, ready, over = self._attack()
            arrow = self.objects([self.object_entry(ARROW)], begin=ready)
            end = max(end, max(arrow) + 2, over)
        bg, out = list(self.bg_base), []
        for t in range(end):
            f = Frame()
            f.blend = control, alpha[min(max(t - 1, 0), len(alpha) - 1)]
            for first, colours, _ in scripts.get(t, ()):
                bg[first:first + len(colours)] = colours
            f.bg_palette, f.obj_palette = list(bg), list(self.obj_base)
            if self.SETUP < t <= last:
                f.bg_map = picture
                f.scroll = (ax - self.x) & 511, (ay - self.y + self.LIFT) & 511
            f.objects = objects.get(t, [])
            if self.late:
                f.objects = arrow.get(t, []) + f.objects
            f.sounds = [s for when, s in sounds if when == t]
            out.append(f)
        return out

    def parts(self):
        out = ([('picture', boxed([self.map_dots(self._picture())]))]
                + [('particles %d' % (i + 1), boxed(
                    [self.object_dots(e, k) for k in dict.fromkeys(
                        c & 0x3F for c, _ in e['steps'])]))
                   for i, e in enumerate(self._particles())])
        if self.late:
            arrow = self.object_entry(ARROW)
            out.append(('mark', boxed(
                [self.object_dots(arrow, c & 0x3F) for c, _ in arrow['steps']])))
        return out
