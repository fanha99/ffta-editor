"""`clip 40` and `41` of a scene: units take other sprite sets, under light
(effects 402 and 403, func_0811E618 and func_0811E7E0).  Ticks count from the
routine's first frame.

40: for each of the three units of its record, a burst (objects, over the unit)
at one tick and the unit's new set 20 ticks later; a sound with each burst.
41: the one unit of its record goes white by a palette script, takes another
set and animation 16 at tick SWAP, and comes back.  One sound.

The bursts' colours, tiles, cells and steps, the ticks and the sets of 40, the
palette script and the sounds are read from the play image (ffta.playdata);
the set, the animation and the tick of 41 are in the code.

    Change(rom)         what the routine draws from; rom a ROM or play image
"""
from ffta.gfx.screens_gba import rgb
from ffta.gfx.spell import Spell, _at

CUES = 0x083A8194           # 4 bytes a `clip`: kind, actors
SEQUENCE = 0x083A734C       # loader entries: colours, tiles
BURST, TILE, BANK = 0x084FAAA4, 0x3B1, 6    # object resource, where it loads
BEGINS = 0x08149FC4         # 3 bytes: the tick of each burst
SWAPS = 0x08149FC7          # 3 bytes: the tick each unit changes
SETS = 0x08149FCA           # 3 u16: what it changes to
FLASH = 0x0894C898          # palette script of 41, over OBJ colours 1..15
SOUNDS = {40: 0x083A7364, 41: 0x083A736C}

CLIPS = (40, 41)
SWAP, SET, ANIMATION = 10, 43, 4        # 41: the game's action 16, 4 each
# frames from the instruction to tick 0: the loader of 40 takes frames of its
# own; seen on events 225 and 226
LEAD = {40: 10, 41: 0}
SHOWN = {40: 1, 41: 2}  # frames after a change that its pictures show (seen)


class Change(Spell):
    def load(self):
        self.load_sequence(SEQUENCE, 2)
        cue = [_at(self.rom, '<4B', CUES + 4 * (n - 1)) for n in CLIPS]
        self.units = {40: list(cue[0][1:]), 41: [cue[1][1]]}
        self.begins = list(_at(self.rom, '<3B', BEGINS))
        self.swaps = {40: list(_at(self.rom, '<3B', SWAPS)), 41: [SWAP]}
        self.sets = {40: list(_at(self.rom, '<3H', SETS)), 41: [SET]}
        rel = _at(self.rom, '<H', BURST + 2)[0]
        self.burst = dict(resource=BURST, x=0, y=0, base=TILE, palette=BANK,
                          priority=0, start=0, window=False,
                          steps=self.steps(BURST + rel, 0))
        self.length = sum(n for _, n in self.burst['steps'])
        script = self.scripts([(FLASH, None)])
        self.flash = {t: found[-1][2] for t, found in script.items()}
        self.songs = {n: self.song_events(SOUNDS[n])[0] for n in CLIPS}

    def bursts(self, k, x, y):
        """[(x, y, [(x, y, (r, g, b))])] of the burst of a unit at (x, y) of
        the screen, `k` frames after it began."""
        found = self.objects([self.burst], (x, y), 0)
        out = []
        for a0, a1, a2 in reversed(found.get(k, ())):
            left, top = a1 & 0x1FF, a0 & 0xFF
            left, top = left - 512 * (left >= 256), top - 256 * (top >= 160)
            out.append((left, top, [
                (px, py, rgb(self.obj_base[(a2 >> 12) * 16 + p]))
                for px, py, p in self._object_pixels(a0, a1, a2 & 0x3FF,
                                                     0, 0)]))
        return out

    def added(self, k):
        """What 41 adds to each 5-bit channel of its unit on tick `k`."""
        at = [t for t in self.flash if t <= k]
        return self.flash[max(at)] if at else (0, 0, 0)


def of(data):
    """The Change of a scene's data, None when its play image lacks it (an
    export made before it)."""
    def make():
        rom = data.effect_image()
        if rom is None or rom[FLASH - 0x08000000:FLASH - 0x08000000 + 8] == b'\xff' * 8:
            return None
        return Change(rom)
    return data._once('change effect', make)


def record(rom):
    """Read all a Change reads, for ffta.playdata."""
    change = Change(rom)
    for k in range(change.length):
        change.bursts(k, 120, 100)
