"""Cure, Cura and Curaga (animations 2..4): routine 0x080E3C0C and its
per-target child 0x080E3AC8.

A glow on BG2 and objects placed by the screen's middle, then objects and a
second song at the target.
"""
from ffta.gfx.spell import Frame, Spell, _at, boxed
from ffta.gfx.spells.numbers import Num

FIRST = 2
SEQUENCES, LOADED = 0x083965D0, 5       # loader sequences, entries of each
GLOW, GLOW_MAP = 0x088F4674, 0x08396514  # u8 wide, high, x, y; (-, u32 entry)
CASTS, CAST_COUNTS = 0x083967C0, 0x083967D8     # object entries, u8 how many
HITS, HIT_COUNTS = 0x083967CC, 0x083967DB       # the same at the target
BLENDS = 0x083967E4
LASTS = 0x083967F0                      # u8 frames of glow, before the target
SCRIPT, DELAYS = 0x0894ABA0, 0x083967F3
SOUNDS, HIT_SOUNDS = 0x08396824, 0x0839683C     # 8 bytes each
BG2_ROW = 6


class Cure(Spell):
    # where the first objects and the glow are placed
    CENTRE = (Num(0x080E3CFA, what='first objects, screen x'),
              Num(0x080E3CFC, what='first objects, screen y'))
    GLOW_AT = (Num(0x080E3CD6, what='glow, screen x'),
               Num(0x080E3CCC, what='glow, screen y'))

    def __init__(self, rom, animation=FIRST, x=120, y=96, palette=None):
        if not FIRST <= animation < FIRST + 3:
            raise ValueError('animation %d is not of this routine' % animation)
        self.v = animation - FIRST
        super().__init__(rom, x, y, palette)

    def load(self):
        entry = _at(self.rom, '<I', SEQUENCES + 4 * self.v)[0]
        self.load_sequence(entry, LOADED)

    def _byte(self, table):
        return _at(self.rom, '<B', table + self.v)[0]

    def _entries(self, table, counts):
        at = _at(self.rom, '<I', table + 4 * self.v)[0]
        return [self.object_entry(at + 24 * i)
                for i in range(self._byte(counts))]

    def _glow(self):
        """(32x32 map, x, y): tiles in a row, filling a box."""
        wide, high, ax, ay = _at(self.rom, '<4B', GLOW)
        value = _at(self.rom, '<I', GLOW_MAP + 4)[0]
        entries = [0x3FF] * 1024
        for i in range(wide * high):
            entries[i // wide * 32 + i % wide] = \
                (value & 0x3FF) + i | (value >> 16) << 12
        return entries, ax, ay

    def _target_at(self):
        """The frame the objects at the target start on."""
        return 1 + _at(self.rom, '<B', LASTS + self.v)[0] + 1

    def sounds(self):
        first = self.song_events(SOUNDS + 8 * self.v)
        later = self.song_events(HIT_SOUNDS + 8 * self.v)
        return [(1 + t, s) for t, s in first] + [
            (self._target_at() + t, s) for t, s in later]

    def frames(self):
        glow, ax, ay = self._glow()
        lasts = _at(self.rom, '<B', LASTS + self.v)[0]
        cast = self.objects(self._entries(CASTS, CAST_COUNTS), self.CENTRE)
        hit = self.objects(self._entries(HITS, HIT_COUNTS),
                           begin=self._target_at())
        scripts = self.scripts([(SCRIPT, self._byte(DELAYS))])
        control, alpha = self.blend_values(
            _at(self.rom, '<I', BLENDS + 4 * self.v)[0])
        sounds = self.sounds()
        last = max(max(cast), max(hit), max(scripts), lasts)
        bg, flash, out = list(self.bg_base), (0, 0, 0), []
        for t in range(last + 2):
            f = Frame()
            f.blend = control, alpha[min(max(t - 1, 0), len(alpha) - 1)]
            for first, colours, add in scripts.get(t, ()):
                bg[first:first + len(colours)] = colours
                flash = add or flash
            f.bg_palette, f.obj_palette = list(bg), list(self.obj_base)
            f.flash = flash
            if 1 <= t <= lasts:
                f.bg_map = glow
                f.scroll = (ax - self.GLOW_AT[0]) & 511, (ay - self.GLOW_AT[1]) & 511
            f.objects = cast.get(t, []) + hit.get(t, [])
            f.sounds = [s for when, s in sounds if when == t]
            out.append(f)
        return out

    def parts(self):
        """The glow and each kind of object, as Strike.parts."""
        glow = self._glow()
        out = [('glow', boxed([self.map_dots(glow)]))]
        entries = self._entries(CASTS, CAST_COUNTS) \
            + self._entries(HITS, HIT_COUNTS)
        for i, e in enumerate(entries):
            out.append(('particles %d' % (i + 1), boxed(
                [self.object_dots(e, k) for k in
                 dict.fromkeys(c & 0x3F for c, _ in e['steps'])])))
        return out
