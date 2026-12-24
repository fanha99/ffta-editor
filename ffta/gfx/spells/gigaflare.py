"""Giga Flare (animation 21) and Explode (312, the same in other colours):
routine 0x080E76A4, its child 0x080E75B8.

A picture on a rotated BG2 turns half round and shrinks while colour scripts
start on it one after another; then a second picture on BG3, mirrored four
ways, with three particle objects.  A child a target adds one object, its song
and the reaction.  The camera's move to the target is not drawn.
"""
from ffta.gfx.spell import Frame, Spell, _at, bg_affine
from ffta.gfx.spells.numbers import Num

SEQUENCE, LOADED = 0x0839782C, 7    # colours, tiles, the two maps
TURNED_MAP, PICTURE_MAP = 0x5800, 0x5000
TURNED = 0x088F4F98                 # u8 wide, high, anchor x, anchor y
PICTURE = 0x088F53DC                # the same
SCALES = 0x083978E0                 # s16 a frame
# each in two colours: (Giga Flare, Explode)
GLOWS = 0x0894941C, 0x0894C088      # a script of one colour, started again
LAST_GLOWS = 0x08949830, 0x0894C0A4     # for the later ones
FADES = 0x0894AFA0, 0x0894C0BC      # over the map's palette
SCRIPTS = 0x089493BC, 0x0894C028    # over the second picture's
ROWS = 0x088EA1F8, 0x088EA6F8       # object rows 6 and 7 of Explode
TURN_BLEND, BLEND = 0x0894D8DC, 0x0894D69C
SOUNDS = 0x08397A20                 # two
PARTICLES = 0x08397880              # three particle objects
CHILD_PARTICLE, CHILD_SOUND = 0x083978C8, 0x08397A30
REACTION = 0x08397A0C
EXPLODE = 312


class GigaFlare(Spell):
    IDS = (21, EXPLODE)
    TURN = Num(0x080E77A4, shift=8, least=0x100, most=0xFF00,
               what='angle it turns, 65536 a turn')
    TURNS = Num(0x080E77A8, what='frames of the turn')
    PERIOD = Num(0x080E781E, 0x080E789C, what='frames between two glows')
    COUNT = Num(0x080E79DC, what='particle objects')
    APART = Num(0x080E7ABC, what='frames between two targets')

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        if animation not in (None,) + self.IDS:
            raise ValueError('animation %d is not of this routine' % animation)
        self.explode = int(animation == EXPLODE)
        super().__init__(rom, x, y, palette)

    def load(self):
        self.load_sequence(SEQUENCE, LOADED)
        if self.explode:
            for row, block in zip((6, 7), ROWS):
                line = self.colour_rows(block)[1]
                self.obj_base[row * 16 + 1:row * 16 + 1 + len(line)] = line

    def _angles(self):
        """The angle of each frame: the game's line walk (0x080076A0) from 0
        to TURN in TURNS steps."""
        steps, turn = self.TURNS, self.TURN
        x, spare, half, out = 0, 0, steps >> 1, [0]
        for _ in range(steps):
            spare += turn
            while spare >= steps:
                x, spare = x + 1, spare - steps
            if 0 < half <= spare:
                x, spare = x + 1, spare - steps
            out.append(x)
        return out

    def _matrix(self, scale, angle):
        _, _, ax, ay = _at(self.rom, '<4B', TURNED)
        return bg_affine((ax, ay), (self.x, self.y - 16), (scale, scale),
                         angle)

    def sounds(self):
        return (self.song_events(SOUNDS) + self.song_events(SOUNDS + 8))

    def frames(self):
        v = self.explode
        control, alpha = self.blend_values(TURN_BLEND)
        turned = len(alpha)             # the first picture goes
        angles = self._angles()
        scripts = {}

        def add(start, found, until=None):
            for t, lines in found.items():
                if until is None or start + t < until:
                    scripts.setdefault(start + t, []).extend(lines)

        # a glow each PERIOD frames, on the next colour
        for k, at in enumerate(range(0, turned, self.PERIOD)):
            step = k + 1
            if step > 7:
                break
            script = (LAST_GLOWS if step > 5 else GLOWS)[v]
            moved = (0x70 + step,) if k else ()
            add(at - 1, self.scripts([(script, None) + moved]), turned)
        add(-1, self.scripts([(FADES[v], None)]))
        second = self.scripts([(SCRIPTS[v], None)])
        add(turned - 1, second)
        fade = self.scripts([(FADES[v], None)])
        particles = self.objects(
            [self.object_entry(PARTICLES + 24 * i) for i in range(self.COUNT)],
            begin=turned)
        blend2, alpha2 = self.blend_values(BLEND)
        off = max(turned - 1 + max(second), max(fade), max(particles))
        child = off + 1                 # one target
        for t, pieces in self.objects([self.object_entry(CHILD_PARTICLE)],
                                      begin=child).items():
            particles.setdefault(t, []).extend(pieces)
        sounds = self.sounds() + [(child + t, s)
                                  for t, s in self.song_events(CHILD_SOUND)]
        _, _, ax, ay = _at(self.rom, '<4B', PICTURE)
        first, picture = self.affine_screen(TURNED_MAP), \
            self.screen_map(PICTURE_MAP)
        self.reacted(child - 1, REACTION, 10)
        colours = list(self.bg_base) + list(self.obj_base)
        flash, out = (0, 0, 0), []
        scales = _at(self.rom, '<%dh' % self.TURNS, SCALES)
        for t in range(max(particles) + 2):
            f = Frame()
            for start, line, change in scripts.get(t, ()):
                colours[start:start + len(line)] = line
                if start < 96:
                    flash = change or flash
            f.bg_palette, f.obj_palette = colours[:256], colours[256:]
            f.flash = flash
            f.objects = particles.get(t, [])
            f.sounds = [s for when, s in sounds if when == t]
            if t < turned:
                k = min(t, len(scales) - 1)
                f.affine = first, self._matrix(scales[k], angles[k])
                f.blend = control, alpha[t]
            elif t < off:               # its targets: BG2 and BG3
                f.bg_map, f.layer = picture, 3
                f.scroll = (ax - self.x) & 511, (ay - self.y) & 511
                f.blend = blend2 | 0x0C, alpha2[min(t - turned,
                                                    len(alpha2) - 1)]
            out.append(f)
        return out
