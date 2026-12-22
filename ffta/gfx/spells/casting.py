"""The casting effect on a caster: routine 0x080E2398 and its child 0x080E0E98.

The caster takes its casting pose (animation 0x3C); at the pose's first event
the pose stops for 60 frames while a glow (a picture on BG2, blended in and
out), particle objects and two songs show on the caster.  Not an ability's
animation: in battle it goes before one (effect id 0x159, 0x080D3508), and
scene `clip 47` plays it before Stop.

`casting` is the u16 at +6 of an animation's record in the table 0x083947D8:
the low byte says which effect, bits 8..11 its colours.  Effects 0, 1, 2, 3 and
8 are played; the others start other children.

Frame 0 is the pose's first.  The caster is not drawn: `ready` is the frame it
stops on and `HOLD` how long, for who draws it.
"""
from ffta.gfx.spell import ATTACKER, Frame, Spell, _at, boxed

KINDS = (0, 1, 2, 3, 8)
OPENING, OPENED = 0x08395720, 2         # tiles and the glow's map
LOADERS = 0x08395840                    # one entry an effect: its particles'
BG_COLOURS = 0x088EA66C                 # row by `casting`, to BG row 6
OBJ_COLOURS = 0x088EA6D0                # its row 0 to object row 6
PICTURE = 0x088F5568                    # u8 wide, high, x, y
MAP = 0x5800
BLEND = 0x0894D8C8
TABLES, COUNTS = 0x08395A4C, 0x08395AA8
SOUNDS, SOUND = 0x08395ADC, 0x08395AD4
POSE = 0x3C                             # the casting animation, facing 0
HOLD = 60
LAG = 2                                 # frames from the event to the glow
STOP = 0x503                            # Stop's, what `clip 47` casts


class Casting(Spell):
    HOLD = HOLD

    def __init__(self, rom, casting=STOP, x=120, y=96, palette=None,
                 caster=(ATTACKER[0], ATTACKER[1] & 3), ready=None):
        """`caster` is (sprite set, facing); who knows its caster's pictures
        may give `ready` instead, the frame of the pose's first event."""
        self.kind, self.row = casting & 0xFF, casting >> 8 & 0xF
        if self.kind not in KINDS or casting >> 12:
            raise NotImplementedError('casting effect %X' % casting)
        self.caster = caster
        super().__init__(rom, x, y, palette)
        if ready is None:
            events, _ = self.pose({}, (caster[0], POSE + caster[1]))
            ready = min(events.values())
        self.ready = ready

    def load(self):
        self.load_sequence(OPENING, OPENED)
        self.load_sequence(_at(self.rom, '<I', LOADERS + 4 * self.kind)[0], 1)
        line = self.colour_rows(BG_COLOURS)[self.row]
        self.bg_base[97:97 + len(line)] = line
        line = self.colour_rows(OBJ_COLOURS)[0]
        self.obj_base[97:97 + len(line)] = line

    def _picture(self):
        _, _, ax, ay = _at(self.rom, '<4B', PICTURE)
        return self.screen_map(MAP), ax, ay

    def _particles(self):
        table = _at(self.rom, '<I', TABLES + 4 * self.kind)[0]
        return [self.object_entry(table + 24 * i)
                for i in range(_at(self.rom, '<B', COUNTS + self.kind)[0])]

    def sounds(self):
        begin = self.ready + LAG
        return [(begin + t, s) for at in (SOUNDS + 8 * self.kind, SOUND)
                for t, s in self.song_events(at)]

    def frames(self):
        picture, ax, ay = self._picture()
        begin = self.ready + LAG
        objects = self.objects(self._particles(), begin=begin)
        control, alpha = self.blend_values(BLEND)
        alpha = alpha[:-1]      # the glow's tiles are cleared as it ends
        sounds, out = self.sounds(), []
        end = max(max(objects) + 2, begin + len(alpha) + 1, self.ready + HOLD)
        for t in range(end):
            f = Frame()
            if begin <= t < begin + len(alpha):
                f.bg_map = picture
                f.scroll = (ax - self.x) & 511, (ay - self.y) & 511
                f.blend = control, alpha[t - begin]
            f.bg_palette = list(self.bg_base)
            f.obj_palette = list(self.obj_base)
            f.objects = objects.get(t, [])
            f.sounds = [s for when, s in sounds if when == t]
            out.append(f)
        return out

    def parts(self):
        return ([('glow', boxed([self.map_dots(self._picture())]))]
                + [('particles %d' % (i + 1), boxed(
                    [self.object_dots(e, k) for k in dict.fromkeys(
                        c & 0x3F for c, _ in e['steps'])]))
                   for i, e in enumerate(self._particles())])
