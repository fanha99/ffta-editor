"""The two units during a spell: the attacker's pose (0x080DDF68) and the
target's reaction (0x080DCFE4).

A player notes the poses it starts and its reactions (Spell.struck,
Spell.reacted); add() puts the units' pictures into its frames, in
`Frame.units`.  Without that call the frames are the effect alone.

A unit is an engine sprite: the frame records of its set, the shake of a hit
being their offsets; a weapon is a second sprite drawn over it, and the
shadow one of its own that stays put.  Not drawn: the damage number.
"""
from ffta.gfx import sheets, sprites
from ffta.gfx.spell import (ATTACKER, Frame, _at, _channels, _colour,
                            _grey, _ramp)
from ffta.gfx.spells import numbers
from ffta.gfx.spells.numbers import Num, Own

# 0x080DCFE4's script: the frame of the flash and its effect id, the frame of
# the action and the action
SCRIPT = '<hBBhh'
# effect id -> {u8 mode, colour}; colour -> {u16 to, u8 of it, u8 of its own},
# in sixteenths (0x08147830); mode 1 is grey
STYLES, COLOURS = 0x08395574, 0x0839554C
# the shadow's tile: two 8x8 objects, the right one mirrored, in colour 1
SHADOW = 0x0869AAB4
STAND, STRUCK = 0, 8            # animations, facing 0 (0x0809836C)
ATTACK = 4                      # the weapon's in an attack (action 7)
HIT = -2                        # the script's action: the hit animation
LAST = 1 << 20                  # a frame past any animation's end


class Units:
    """The numbers of the units' drawing."""
    FACING = Own('unit.facing', 1, 'facing of the units drawn', most=1)
    WEAPON = Own('unit.weapon', 162, 'item the attacker swings', most=375)
    PALETTE = Own('unit.palette', 1, 'palette of a set no job or unit names',
                  most=15)
    LAG = Own('lag.pose', 0, 'frames a pose shows after its count')
    BEGIN = Own('lag.reaction', 2, 'frames from a child to its reaction')
    GLOW = Own('lag.flash', 2, 'frames to the attacker\'s flash')
    # 0x080DAE7C's flash
    FADE = Num(0x080DD02C, what='frames a flash takes, and takes back')
    HOLD = Num(0x080DD032, what='frames a flash stays')
    # actions -3 and -4 (0x080DF7F8): pixels, frames a side, frames
    SHAKES = {
        -3: (Num(0x080DC6DA, what='shake pixels'),
             Num(0x080DC6DC, what='frames a side'),
             Num(0x080DC6CC, what='shake frames')),
        -4: (Num(0x080DC740, what='shake pixels'),
             Num(0x080DC742, what='frames a side'),
             Num(0x080DC734, what='shake frames'))}

    def __init__(self, spell):
        self.spell, self.rom = spell, spell.rom
        self.facing, self.weapon = self.FACING(), self.WEAPON()
        self.lag, self.begin = self.LAG(), self.BEGIN()
        self.glow = self.GLOW()
        self.fade, self.hold = self.FADE(self.rom), self.HOLD(self.rom)
        self.shakes = {a: numbers.read(self.rom, v)
                       for a, v in self.SHAKES.items()}
        self.bases = sprites.bases(self.rom)
        self._pictures, self._palettes, self._steps = {}, None, {}

    def palette(self, table, index):
        return list(_at(self.rom, '<16H', table + 32 * index))

    def body_palette(self, number):
        if self._palettes is None:
            self._palettes = sheets.palettes(self.rom, self.bases)
        found = self._palettes.get(number)
        where = found[0][1] if found else (self.bases['palettes'],
                                           self.PALETTE())
        return self.palette(*where)

    def item(self):
        """(sprite set, palette) of the weapon, or None."""
        at = sprites.ITEMS + self.weapon * sprites.ITEM_REC
        number, = _at(self.rom, '<H', at + 0x0E)
        if not self.weapon or not number:
            return None
        return number, self.palette(self.bases['palettes'],
                                    _at(self.rom, '<B', at + 0x0D)[0])

    def records(self, number, animation, holds, k, loop=False):
        """The frame records on screen k frames into an animation: the
        layers of the unit's sprite (0x08097704), a shadow among them, and
        its picture, back to front."""
        out = []
        for layer in (2, 1, 0):
            steps = self._steps.get((number, animation, layer))
            if steps is None:
                steps = self._steps[number, animation, layer] = \
                    self.spell.anim_steps(number, animation, layer)
            if not steps:
                continue
            total = sum(s[0] for s in steps)
            left = k % total if loop else k
            shown = None
            for duration, command, value, record in steps:
                if command == sprites.EVENT:        # the picture stays
                    duration += holds.get(value, 0)
                else:
                    shown = None if command == sprites.BLANK \
                        or sprites.empty(self.rom, record) else record
                left -= duration
                if left < 0:
                    break
            if shown:
                out.append(shown)
        return out

    def picture(self, records, palette, x, y):
        """{(x, y): colour} of the screen."""
        out = {}
        for record in records:
            found = self._pictures.get(record)
            if found is None:
                found = self._pictures[record] = sheets.picture(
                    self.rom, self.bases, record)
            out.update({(x + i, y + j): palette[v]
                        for (i, j), v in found.items()})
        return out

    def shadow(self, palette, x, y):
        """The engine sprite under a unit at (x, y)."""
        out = {}
        for n, byte in enumerate(_at(self.rom, '<32B', SHADOW)):
            for half, v in enumerate((byte & 15, byte >> 4)):
                if v:
                    i, j = 2 * (n % 4) + half, n // 4
                    out[x - 8 + i, y - 4 + j] = palette[v]
                    out[x + 7 - i, y - 4 + j] = palette[v]
        return out

    def flash(self, palette, effect, k):
        """A palette k frames into the flash of an effect id."""
        if not 0 <= k < 2 * self.fade + self.hold:
            return palette
        mode, colour = _at(self.rom, '<2B', STYLES + 4 * effect)
        if mode:
            ends = [_grey(c) for c in palette]
        else:
            to, amount, own = _at(self.rom, '<H2B', COLOURS + 4 * colour)
            ends = [_colour(a * own // 16 + b * amount // 16 for a, b in
                            zip(_channels(c), _channels(to)))
                    for c in palette]
        if k < self.fade:
            start, goal, i = palette, ends, k
        elif k < self.fade + self.hold:
            return ends
        else:
            start, goal, i = ends, palette, k - self.fade - self.hold
        return [_colour(_ramp(a, b, self.fade)[i] for a, b in
                        zip(_channels(c), _channels(d)))
                for c, d in zip(start, goal)]

    def tinted(self, picture, add):
        """A picture in colours a palette script has added to."""
        return {p: _colour([a + b for a, b in zip(_channels(c), add)])
                for p, c in picture.items()}

    def shake(self, action, k):
        """(x, y) a unit is off, k frames into an action.  The object's offset
        is +-size; half of it shows, and +1 nothing down the screen (mGBA)."""
        if action not in self.shakes:
            return 0, 0
        size, side, frames = self.shakes[action]
        if not 0 <= k < frames - 1:
            return 0, 0
        # the side is swapped when its count runs out, before the frame
        off = (-size if (k + 1) // side % 2 else size) >> 1
        return off, min(off, 0)


def add(spell, frames, at=None):
    """Put the units into a player's frames: the target at (spell.x, spell.y),
    the attacker at `at`, by default the same unit, as in a skill on oneself.
    Returns the frames."""
    units = Units(spell)
    target = spell.x, spell.y
    at = at or target
    caster = ATTACKER[0]()
    weapon = units.item()
    hits = []
    for child, (script, delay, _) in spell.hits.items():
        flash, effect, _, start, action = _at(spell.rom, SCRIPT, script)
        first = child + delay + units.begin
        hits.append((None if flash == -1 else first + flash, effect,
                     None if start == -1 else first + start, action))
    hits.sort(key=lambda h: h[2] or h[0] or 0)
    # a child's start stands its target: the pose of one on itself ends there
    stands = min((h[2] for h in spell.hits.values()), default=None) \
        if at == target else None
    stands = stands if stands is None else stands + units.begin
    stand = units.records(caster, STRUCK + units.facing, {}, LAST)
    # a reaction the routine waits for may last past the effect
    hurt = sum(s[0] for s in spell.anim_steps(caster, STRUCK + units.facing))
    end = max([len(frames)] + [
        max((flash or 0) + 2 * units.fade + units.hold,
            (start or 0) + hurt) for flash, _, start, _ in hits])
    while len(frames) < end:
        more, last = Frame(), frames[-1]
        more.bg_palette, more.obj_palette = last.bg_palette, last.obj_palette
        more.flash = last.flash
        frames.append(more)
    for t, frame in enumerate(frames):
        idle = units.records(caster, STAND + units.facing, {}, t, True)
        number, records, over = caster, idle, []
        acts = [since for since in spell.acts if since <= t]
        if acts:
            start, unit, animation, holds, armed = spell.acts[max(acts)]
            k = t - start - units.lag
            if k >= 0:
                number = unit
                records = units.records(
                    unit, (animation & ~3) + units.facing, holds, k)
                if armed and weapon:
                    over = units.records(weapon[0], ATTACK + units.facing,
                                         holds, k)
        if stands is not None and t >= stands:
            number, records, over = caster, stand, []
        own = plain = units.body_palette(number)
        for flash, effect in spell.flashes.items():
            own = units.flash(own, effect, t - flash - units.glow)
        # +0x0B of a weapon's record: -1 behind the unit, else in front
        behind, front = [], []
        if over:
            side = _at(spell.rom, '<b', over[-1] + 0x0B)[0]
            (behind if side < 0 else front).append(
                units.picture(over, weapon[1], *at))
        attacker = [units.shadow(plain, *at)] + behind \
            + [units.picture(records, own, *at)] + front
        # the target: what it does itself, else (being the attacker) that
        x, y = target
        body, shown, palette, struck = idle, caster, None, False
        for flash, effect, start, action in hits:
            if start is not None and t >= start:
                if action == HIT:
                    body = units.records(caster, STRUCK + units.facing, {},
                                         t - start)
                    shown, struck = caster, True
                dx, dy = units.shake(action, t - start)
                x, y = x + dx, y + dy
        if at == target and not struck:
            body, shown, palette = records, number, own
        else:
            behind, front = [], []
            palette = units.body_palette(shown)
        for flash, effect, start, action in hits:
            if flash is not None:
                palette = units.flash(palette, effect, t - flash)
        reacting = [units.shadow(units.body_palette(shown), x, y)] \
            + behind + [units.picture(body, palette, x, y)] + front
        if at == target:
            frame.units = reacting
        else:       # the lower one is in front
            pair = [(at[1], attacker), (target[1], reacting)]
            frame.units = [p for _, found in sorted(pair, key=lambda one:
                                                    one[0]) for p in found]
        if any(frame.tint):
            frame.units = [units.tinted(p, frame.tint) for p in frame.units]
    return frames
