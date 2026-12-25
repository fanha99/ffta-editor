"""The two units during a spell: the attacker's pose (0x080DDF68) and the
target's reaction (0x080DCFE4).

A player notes the poses it starts and its reactions (Spell.struck,
Spell.reacted); add() puts the units' pictures into its frames, in
`Frame.units`.  Without that call the frames are the effect alone.
By default both units are the captured battle's attacker with Own('unit.weapon');
add() can be given the attacker's sprite set and weapon.

A unit is an engine sprite: the frame records of its set, the shake of a hit
being their offsets; a weapon is a second sprite drawn over it, and the
shadow one of its own that stays put.  Not drawn: the damage number.
"""
import struct

from ffta.battle.poses import ATTACK_POSE, ITEM_TYPE, UNARMED
from ffta.gfx import sheets, sprites
from ffta.gfx.spell import (ATTACKER, Frame, _at, _channels, _colour,
                            _grey, _ramp)
from ffta.gfx.spells import numbers
from ffta.gfx.spells.numbers import Num, Own

SCRIPT = '<hBBhh'
STYLES, COLOURS = 0x08395574, 0x0839554C
SHADOW = 0x0869AAB4
STAND, STRUCK = 0, 8
WALK = 4
ATTACK = 4
HIT = -2
BESIDE = {0: (16, -8), 1: (16, 8)}


class Units:
    """The numbers of the units' drawing."""
    FACING = Own('unit.facing', 1, 'facing of the units drawn', most=1)
    WEAPON = Own('unit.weapon', 162, 'item the attacker swings', most=375)
    PALETTE = Own('unit.palette', 1, 'palette of a set no job or unit names',
                  most=15)
    LAG = Own('lag.pose', 0, 'frames a pose shows after its count')
    BEGIN = Own('lag.reaction', 2, 'frames from a child to its reaction')
    PAUSE = Own('lag.pause', 1, 'frames a stand shows after its pose saw it')
    GLOW = Own('lag.flash', 2, 'frames to the attacker\'s flash')
    FADE = Num(0x080DD02C, what='frames a flash takes, and takes back')
    HOLD = Num(0x080DD032, what='frames a flash stays')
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

    def has(self, number, animation):
        """Whether the set has a body record for the animation; sets that share
        a table all have it."""
        sets = sprites.sprite_sets(self.rom, self.bases)
        record = (animation >> 2) * 2 + (animation & 3 in (1, 2))
        if not 0 < number < len(sets):
            return False
        actions = sets[number]['actions'] or next(
            (s['actions'] for s in sets
             if s['addr'] == sets[number]['addr'] and s['actions']), [])
        if record >= len(actions):
            return False
        index = self.bases['index'] - 0x08000000
        actions, = struct.unpack_from('<I', self.rom, index + 4 * number)
        anim, = _at(self.rom, '<I', actions + 12 * record)
        return 0x08000000 <= anim < 0x08000000 + len(self.rom)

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
                if command == sprites.EVENT:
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

    def standing(self, number, run):
        """The records of a unit the game has stood (0x080DE278): its walk,
        paused on the second record, `run` frames after a pose released it."""
        animation = WALK + self.facing
        first = next(d for d, command, _, _
                     in self.spell.anim_steps(number, animation)
                     if command != sprites.EVENT)
        return self.records(number, animation, {}, first + run, True)

    def held(self, number, animation, holds, start):
        """(frame, delay) of each hold at an event of a pose begun on
        `start`."""
        t = start
        for duration, command, value, _ in self.spell.anim_steps(number,
                                                                 animation):
            if command == sprites.EVENT and holds.get(value):
                yield t, holds[value]
                t += holds[value]
            t += duration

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
        off = (-size if (k + 1) // side % 2 else size) >> 1
        return off, min(off, 0)


def beside(x, y):
    """Where the attacker of a target at (x, y) stands: one tile from it, so
    that the facing of the units drawn looks at it."""
    dx, dy = BESIDE[Units.FACING()]
    return x + dx, y + dy


def add(spell, frames, at=None, to=None, attacker=None, weapon=None):
    """Put the units into a player's frames: the target at `to`, by default
    (spell.x, spell.y), the attacker at `at`, by default the same unit, as in
    a skill on oneself.  `attacker` is its sprite set and `weapon` its weapon
    item, 0 for none; its weapon pose is then that of the weapon's type, and
    it stands where its set lacks a pose.  Returns the frames."""
    units = Units(spell)
    target = to or (spell.x, spell.y)
    at = at or target
    default = ATTACKER[0]()
    caster = default
    if attacker is not None and units.has(attacker, STAND + units.facing):
        caster = attacker
    other = default if at != target else caster
    kind = None
    if weapon is not None:
        units.weapon = weapon
        kind = _at(spell.rom, '<B', sprites.ITEMS + weapon * sprites.ITEM_REC
                   + ITEM_TYPE)[0] if weapon else 0
    weapon = units.item()
    hits = []
    for child, (script, delay, _) in spell.hits.items():
        flash, effect, _, start, action = _at(spell.rom, SCRIPT, script)
        if spell.reaction_effect is not None:
            effect = spell.reaction_effect
        first = child + delay + units.begin
        hits.append((None if flash == -1 else first + flash, effect,
                     None if start == -1 else first + start, action))
    hits.sort(key=lambda h: h[2] or h[0] or 0)
    stands = [h[2] + units.begin for h in spell.hits.values()]
    hurts = units.has(other, STRUCK + units.facing)
    hurt = sum(s[0] for s in spell.anim_steps(
        other, STRUCK + units.facing)) if hurts else 0
    acted = {HIT: hurt if hurts else None,
             **{a: units.shakes[a][2] - 1 for a in units.shakes}}
    ends = [start + acted[action] for _, _, start, action in hits
            if start is not None and acted.get(action)]
    poses, windows = {}, []
    for since, (start, unit, animation, holds, armed) in spell.acts.items():
        pose = animation & ~3
        if attacker is not None:
            unit = caster
            if kind is not None and pose == ATTACKER[1]() & ~3:
                pose = ATTACK_POSE.get(kind, UNARMED)
        if attacker is None or units.has(unit, pose + units.facing):
            start += units.lag
            poses[since] = start, unit, pose + units.facing, holds, armed
            for event, delay in units.held(unit, pose + units.facing, holds,
                                           start):
                paused = min([event] + [s - units.PAUSE() for s in stands
                                        if s > start])
                windows.append((paused, paused + delay))

    def stood(number, t, releases):
        """A unit's records if it has been stood by frame `t`, else None."""
        last = max([s for s in stands + ends if s <= t], default=None)
        if last is None:
            return None
        freed = min([r for h, r in releases if h <= last <= r <= t],
                    default=t)
        return units.standing(number, t - freed)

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
        rest = idle if other == caster \
            else units.records(other, STAND + units.facing, {}, t, True)
        number, records, over = caster, idle, []
        since = max([s for s in spell.acts if s <= t], default=None)
        if since in poses:
            start, unit, animation, holds, armed = poses[since]
            if t >= start:
                number = unit
                records = units.records(unit, animation, holds, t - start)
                if armed and weapon:
                    over = units.records(weapon[0], ATTACK + units.facing,
                                         holds, t - start)
        if at == target:
            last = max([s for s in stands + ends if s <= t], default=None)
            if last is not None and (since is None or since <= last):
                still = stood(caster, t, windows)
                if still:
                    number, records, over = caster, still, []
        else:
            rest = stood(other, t, []) or rest
        own = plain = units.body_palette(number)
        for flash, effect in spell.flashes.items():
            own = units.flash(own, effect, t - flash - units.glow)
        behind, front = [], []
        if over:
            side = _at(spell.rom, '<b', over[-1] + 0x0B)[0]
            (behind if side < 0 else front).append(
                units.picture(over, weapon[1], *at))
        striker = [units.shadow(plain, *at)] + behind \
            + [units.picture(records, own, *at)] + front
        x, y = target
        body, shown, palette, struck = rest, other, None, False
        for flash, effect, start, action in hits:
            if start is not None and t >= start:
                if action == HIT and hurts and t < start + hurt \
                        and not any(start < s <= t for s in stands):
                    body = units.records(other, STRUCK + units.facing, {},
                                         t - start)
                    shown, struck = other, True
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
        gone = spell.unseen and spell.unseen[0] <= t < spell.unseen[1]
        if gone:
            striker = []
        reacting = [units.shadow(units.body_palette(shown), x, y)] \
            + behind + [units.picture(body, palette, x, y)] + front
        if at == target:
            frame.units = [] if gone else reacting
        else:
            pair = [(at[1], striker), (target[1], reacting)]
            frame.units = [p for _, found in sorted(pair, key=lambda one:
                                                    one[0]) for p in found]
        if any(frame.tint):
            frame.units = [units.tinted(p, frame.tint) for p in frame.units]
    return frames
