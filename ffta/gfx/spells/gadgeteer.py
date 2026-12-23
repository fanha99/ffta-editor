"""The Gadgeteer's skills (animations 239..246): routine 0x08105930.

Objects and a spinning coin at the caster, then the skill's picture over the
whole screen on BG2 (child 0x08105684: blend, palette script, each line moved
by a sine, scrolling), then sparkles on each target (child 0x0810578C).  The
caster is at (x, y); `targets` are places from it.  The caster's pose, the
targets' own reaction and the status text are not drawn.
"""
from ffta.gfx.spell import Frame, Spell, _at, boxed
from ffta.gfx.spells.holy import SINES
from ffta.gfx.spells.numbers import Num

FIRST = 239
LOADER, LOADED = 0x0839FBD8, 4          # object colours and tiles
PICTURE = 0x0839FC08                    # two entries a skill: tiles and map
COLOURS = 0x0839FD64                    # u32 by skill: the picture's colours
OBJECTS = 0x088E9C70                    # colours of the sparkles, a row a skill
CHAKRA = 0x088EA81C                     # skill 6 takes them from here
ROWS = 0x0839FD84                       # u8 by skill: that row
SCRIPTS = 0x0839FD8C                    # u32 by skill: palette script
MAPS = 0x0839FDAC                       # u32 by skill: the picture's map
BLEND = 0x0894D8EC
CASTER, SPARKLES = 0x0839FCC8, 0x0839FD10   # 3 and 2 particle objects
COIN = 0x084FE428                       # sprite resource of the coin
# The coin's sequence is 3..6 by the gadget's luck, the ticks of its sound by it
FIRST_SOUNDS, PICTURE_SOUND = 0x0839FDD0, 0x0839FDE0


class Gadgeteer(Spell):
    WAIT = Num(0x08105C66, what='frames from the picture to the sparkles')
    IDS = range(FIRST, FIRST + 8)
    KIND = 4                                # of the coin: the one drawn
    TICK = Num(0x08149E56, what='frames to the sound of the coin', code='H',
               most=0xFFFF)
    SONG = Num(0x08105BC4, what='song of the coin', shift=1, most=510)
    APART = Num(0x08105866, what='frames from one target to the next')
    targets = ((0, 0),)

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        animation = FIRST if animation is None else animation
        if animation not in self.IDS:
            raise ValueError('animation %d is not of this routine' % animation)
        self.v = animation - FIRST
        super().__init__(rom, x, y, palette)

    def _word(self, table):
        return _at(self.rom, '<I', table + 4 * self.v)[0]

    def load(self):
        self.load_sequence(LOADER, LOADED)
        self.load_sequence(PICTURE + 24 * self.v, 2)
        self.load_palette(self._word(COLOURS), self.bg_base, 6 * 16 + 1)
        block = CHAKRA if self.v == 6 else OBJECTS
        line = self.colour_rows(block)[_at(self.rom, '<B', ROWS + self.v)[0]]
        self.obj_base[8 * 16 + 1:8 * 16 + 1 + len(line)] = line

    def _coin(self):
        rel = _at(self.rom, '<H', COIN + 2)[0]
        return dict(resource=COIN, x=0, y=0, base=0x37F, palette=6,
                    priority=1, start=0, window=False,
                    steps=self.steps(COIN + rel, self.KIND))

    def _entries(self, table, count):
        return [self.object_entry(table + 24 * i) for i in range(count)]

    def _events(self, address, count):
        return [(tick, song) for tick, _, _, song, _ in
                (_at(self.rom, '<H2B2H', address + 8 * i)
                 for i in range(count))]

    def _times(self):
        """Frames on which the coin, the picture and the sparkles first show:
        each follows the end of what is before it."""
        last = max(e['start'] + sum(n for _, n in e['steps'])
                   for e in self._entries(CASTER, 3))
        coin = last + 3             # its end is seen, then the coin is made
        picture = coin + sum(n for _, n in self._coin()['steps']) + 5
        return coin, picture, picture + self.WAIT + 2

    def sounds(self):
        coin, picture, _ = self._times()
        return (self._events(FIRST_SOUNDS, 2)
                + [(coin - 1 + self.TICK, self.SONG)]
                + [(picture - 1 + t, s)
                   for t, s in self._events(PICTURE_SOUND, 1)])

    def frames(self):
        coin, picture, sparkles = self._times()
        shown = self.objects(self._entries(CASTER, 3))
        shown.update(self.objects([self._coin()], begin=coin))
        for dx, dy in self.targets:     # one at a time
            for t, pieces in self.objects(
                    self._entries(SPARKLES, 2), (self.x + dx, self.y + dy),
                    sparkles).items():
                shown.setdefault(t, []).extend(pieces)
            sparkles += self.APART
        control, alpha = self.blend_values(BLEND)
        scripts = {picture - 1 + t: line for t, line in
                   self.scripts([(self._word(SCRIPTS), None)]).items()
                   if t <= len(alpha)}
        _, _, ax, ay = _at(self.rom, '<4B', self._word(MAPS))
        entries = self.screen_map(0x5800)
        sine = _at(self.rom, '<256h', SINES)
        wave = [sine[line * 8 & 255] >> 7 for line in range(160)]
        sounds, out, bg = self.sounds(), [], list(self.bg_base)
        for t in range(max(max(shown), picture + len(alpha)) + 2):
            f = Frame()
            for first, colours, _ in scripts.get(t, ()):
                bg[first:first + len(colours)] = colours
            f.bg_palette, f.obj_palette = list(bg), list(self.obj_base)
            u = t - picture
            if 0 <= u < len(alpha):     # it scrolls a pixel a frame
                f.bg_map, f.wave = entries, wave
                f.scroll = -u & 511, (-u >> 1) & 511
                f.blend = control, alpha[u]
            f.objects = shown.get(t, [])
            f.sounds = [s for when, s in sounds if when == t]
            out.append(f)
        return out

    def parts(self):
        _, _, ax, ay = _at(self.rom, '<4B', self._word(MAPS))
        out = [('picture', boxed([self.map_dots(
            (self.screen_map(0x5800), ax, ay))]))]
        for i, e in enumerate(self._entries(CASTER, 3) + [self._coin()]
                              + self._entries(SPARKLES, 2)):
            out.append(('particles %d' % (i + 1), boxed(
                [self.object_dots(e, k) for k in
                 dict.fromkeys(c & 0x3F for c, _ in e['steps'])])))
        return out
