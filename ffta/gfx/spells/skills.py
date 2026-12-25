"""Skills of one pose and a child a target: the attacker takes a pose, the
routine draws round it, then starts a task on each target (particle objects,
its reaction and a song).

Animation and routine: 85 0x080F41C8, 95 0x080F6060, 99 0x080F6A40,
100 and 329 0x080F6E74, 105 and 131 0x080F7720, 106 and 327 0x080F7B18,
107 0x080F7F70, 110 0x080F86EC, 117 0x080F9168, 127 and 184 0x080FA76C,
128 0x080FADA8, 141 0x080FC13C, 143 0x080FC504.

Each routine here is a generator written as its phases are: what it does
between two `yield`s it does on one frame.  Drawn for an attacker of facing 1
and one target, both at the captured unit's place.  The camera is not drawn and
the target's answer to 0x080DD580 is taken as yes; the units are units.py's.
"""
from ffta.gfx.spell import (ATTACKER, SWING, UNARMED_SWING, Frame, Spell, _at,
                            _ramp, bg_affine)
from ffta.gfx.spells.numbers import Num, Own

SETUP = Own('setup.skills', 1, 'frame the loader of a skill is done')
CASTER = Own('caster.skills', 11, 'sprite set posing for 106, 117, 128, 329')
BLANK = [0x3FF] * 1024
NEVER = 2000
UNITS = 256 + 16 + 1
ONCE = 0x100


class Task:
    """A task the routine waits for: done from frame `end`."""

    def __init__(self, end):
        self.end = end

    def done(self, t):
        return t >= self.end


class Pose:
    """The attacker's pose (0x080DDF68) from frame `t`, with the `count`
    {u8 type, event, repeat, delay} at `entries`: it stays `delay` frames at an
    event of type 1, and at one of type 2 or 3 until `resume`.  With no
    `count`, `entries` are those four numbers themselves."""

    def __init__(self, skill, t, animation, entries, count, unit=None):
        self.start, self.skill = t + 1, skill
        self.given = (unit, animation)
        self.weapon = animation == ATTACKER[1]()
        self.entries = entries if count is None else [
            _at(skill.rom, '<4B', entries + 4 * i) for i in range(count)]
        self._shape({e: d for kind, e, _, d in self.entries if kind == 1})
        self.stopped = next((e for kind, e, _, _ in self.entries
                             if kind > 1), None)
        self.held = self.stopped is not None
        self._draw(t + 1)

    def _draw(self, since):
        holds = {e: d if kind == 1 else NEVER
                 for kind, e, _, d in self.entries if kind}
        self.skill.struck(since, self.start, self.unit, holds, self.weapon)

    def _shape(self, holds):
        number, animation = self.given
        stance = self.skill.stance or (number or ATTACKER[0](), animation)
        self.unit = stance[0], stance[1] + 1
        self.events, self.length = self.skill.pose(holds, self.unit)
        self.last = self.skill.last_step

    def ready(self, t, i=0):
        return self.reached(t, self.entries[i][1])

    def reached(self, t, event):
        """Whether it came to `event`; not to one after that it is held at."""
        if self.held and self.events[event] > self.events[self.stopped]:
            return False
        return t >= self.start + self.events[event]

    def done(self, t):
        """Over, or held at an event: 0x080DE1F0 takes a stopped animation
        (flag 0x100) for a finished one."""
        for kind, event, _, delay in self.entries:
            held = self.start + self.events[event]
            if kind and held <= t < held + (delay if kind == 1 else NEVER):
                return True
        return t >= self.start + self.length - self.last - 1

    def resume(self, t, entries):
        """Go on from the event it is stopped at, with another entry."""
        self.held, held = False, self.events[self.stopped]
        kind, event, _, delay = entries if isinstance(entries, tuple) \
            else _at(self.skill.rom, '<4B', entries)
        self._shape({event: delay} if kind == 1 else {})
        self.start = t + 1 - held
        self.entries = [(kind, event, 0, delay)]
        self._draw(t + 1)


class Map:
    """A picture on a background from the frame after `t`, until `end`."""

    def __init__(self, t, layer, shown, total=0):
        self.start, self.layer, self.shown = t, layer, shown
        self.total, self.end = total, None

    def done(self, t):
        """As 0x080D4D2C: a map sprite's steps are over."""
        return t >= self.start + self.total

    def close(self, t):
        if self.end is None:
            self.end = t


class Turned:
    """A map sprite on a rotated background from the frame after `t`, until
    `end`; `matrices` {frame: the matrix set on it}."""

    def __init__(self, t, cells):
        self.start, self.cells, self.matrices = t, cells, {}
        self.end = None

    def done(self, t):
        return t >= self.start + len(self.cells)

    def shown(self, t):
        k = t - self.start - 1
        entries = self.cells[k] if k < len(self.cells) else [255] * 256
        return entries, self.matrices[max(m for m in self.matrices if m < t)]


class Skill(Spell):
    ANIMATION = 0
    LOADER = 0, 0
    ROW = 6

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        if animation not in (None, self.ANIMATION):
            raise ValueError('animation %d is not of this routine' % animation)
        self.stance = None
        super().__init__(rom, x, y, palette)

    def load(self):
        self.load_sequence(*self.LOADER)

    def colour_row(self, block, first, base, row):
        """Row `first` of a palette block to `row` (0x080D45D0)."""
        line = self.colour_rows(block)[first]
        base[row * 16 + 1:row * 16 + 1 + len(line)] = line

    def particles(self, table, count, lift=0, entries=None, place=None):
        """Particle objects (0x080D6098) `lift` under the unit.  Its `found`
        are for `freed`."""
        entries = entries or [self.object_entry(table + 24 * i)
                              for i in range(count)]
        end, each = self.t, []
        for i, entry in enumerate(entries):
            found = self.objects([entry], place or (self.x, self.y + lift),
                                 self.t + 1)
            self.oam.append(((self.t + entry['start'], len(self.oam)), found))
            end = max(end, max(found) + 1)
            each.append(found)
        task = Task(end)
        task.found = each
        return task

    def freed(self, task):
        """Particle objects told to stay once over (0x080D6180) go as their
        task does, on this frame."""
        for found in task.found:
            last = max(found)
            for t in range(last + 1, self.t + 1):
                found[t] = found[last]

    def song(self, table, count=1):
        for i in range(count):
            tick, _, _, song, _ = _at(self.rom, '<H2B2H', table + 8 * i)
            self.songs.append((self.t + tick, song))

    def script(self, address, delay=None, until=0):
        found = self.scripts([(address, delay)], until)
        lines = {self.t + k: v for k, v in found.items()}
        self.lines.append([lines, None])
        return Task(self.t + self.script_length(address, delay))

    def stop_scripts(self, first):
        """No script started from the `first`th on changes a colour later."""
        for one in self.lines[first:]:
            one[1] = self.t

    def blend(self, address, first=None):
        """A blend sequence; `first` its first targets (0x080D3F84)."""
        control, values = self.blend_values(address)
        if first is not None:
            control = control & ~0x3F | first
        self.blends.append((self.t, control, values))
        return Task(self.t + len(values))

    def sprite(self, model, base, row=6, layer=2, loop=False, place=None):
        """A map sprite (0x080D4B64) at `place`, the unit; a looping one
        goes round until closed."""
        steps = self.steps(model + _at(self.rom, '<H', model + 2)[0])
        cells = [c for c, n in steps for _ in range(n)]
        place = place or (lambda t: (self.x, self.y))

        start = self.t

        def shown(t):
            k = t - start - 1
            cell = cells[k % len(cells) if loop else min(k, len(cells) - 1)]
            entries, ax, ay = self.map_cell(model, cell, base, row)
            x, y = place(t)
            return entries, ((ax - x) & 511, (ay - y) & 511)

        one = Map(start, layer, shown, NEVER if loop else len(cells))
        self.maps.append(one)
        return one

    def box(self, place, right=0, down=0):
        """The loader's map at the anchor of the record `place`
        (0x080D7220), moved off the unit by `right` and `down`."""
        _, _, ax, ay = _at(self.rom, '<4B', place)
        picture = (self.screen_map(0x5800),
                   ((ax - self.x - right) & 511,
                    (ay - self.y - down) & 511))
        one = Map(self.t, 2, lambda t: picture, NEVER)
        self.maps.append(one)
        return one

    def off(self, layer):
        """The background is turned off."""
        for one in self.maps:
            if one.layer == layer:
                one.close(self.t)

    def spawn(self, task):
        """Start a child; its first phase that acts is this frame's."""
        one = Task(NEVER)
        if next(task, False) is False:
            one.end = self.t + 1
        else:
            self.tasks.append((task, one))
        return one

    def child(self, table, count, sound=None, wait=0, reacts=True):
        """The child most routines start: after `wait` frames, objects and
        for most a song on the target."""
        began = self.t
        for _ in range(wait):
            yield
        if reacts:
            self.reacted(self.t, *self.REACTION, began)
        objects = self.particles(table, count)
        if sound:
            self.song(sound)
        while not objects.done(self.t):
            yield

    def until(self, *tasks):
        for task in tasks:
            while not task.done(self.t):
                yield

    def wait(self, frames):
        for _ in range(frames):
            yield

    def ready(self, pose, i=0):
        while not pose.ready(self.t, i):
            yield

    def _run(self):
        self.t, self.oam, self.songs, self.lines = 0, [], [], []
        self.acts, self.hits, self.flashes = {}, {}, {}
        self.blends, self.maps, self.turned = [], [], []
        self.sorted = []
        main = Task(NEVER)
        self.tasks = [(self.routine(), main)]
        while self.tasks:
            for task, handle in list(self.tasks):
                if next(task, False) is False:
                    handle.end = self.t + 1
                    self.tasks.remove((task, handle))
            self.t += 1
            if self.t > NEVER:
                raise RuntimeError('animation %d does not end'
                                   % self.ANIMATION)

    def sounds(self):
        self._run()
        return sorted(self.songs)

    def frames(self):
        self._run()
        objects = {}
        for _, found in sorted(self.oam, key=lambda one: one[0]):
            for t, pieces in found.items():
                objects.setdefault(t, []).extend(pieces)
        for found in self.sorted:
            for t, pieces in found.items():
                objects.setdefault(t, []).extend(pieces)
        lines = {}
        for found, stopped in self.lines:
            for t, more in found.items():
                if stopped is None or t <= stopped:
                    lines.setdefault(t, []).extend(more)
        last = max(self.t, max(objects, default=0) + 2,
                   max(lines, default=0) + 1)
        colours = list(self.bg_base) + list(self.obj_base)
        flash, tint, out = (0, 0, 0), (0, 0, 0), []
        for t in range(last):
            f = Frame()
            for first, line, change in lines.get(t, ()):
                colours[first:first + len(line)] = line
                flash = change or flash
                if change and first <= UNITS < first + len(line):
                    tint = change
            f.tint = tint
            f.bg_palette, f.flash = colours[:256], flash
            f.obj_palette = colours[256:]
            for start, control, values in self.blends:
                if t > start:
                    f.blend = control, values[min(t - start, len(values)) - 1]
            for one in self.maps:
                if one.start < t and (one.end is None or t <= one.end):
                    f.layer = one.layer
                    f.bg_map, f.scroll = one.shown(t)
                    if t > one.start + one.total and t != one.end:
                        f.bg_map = BLANK
            for one in self.turned:
                if one.start < t and (one.end is None or t <= one.end):
                    f.affine = one.shown(t)
            f.objects = objects.get(t, [])
            f.sounds = [s for when, s in self.songs if when == t]
            out.append(f)
        return out

    def begin(self):
        """Phase 0 and the loader."""
        yield from self.wait(SETUP())


class Nurse(Skill):
    """Three flowers of the engine's sprites fall past the caster, then the
    child of each target."""
    ANIMATION = 85
    LOADER = 0x0839AF60, 4
    BELOW = Num(0x080F42DA, what='pixels under the unit')
    PARTICLES = 0x0839AF90, Num(0x080F42E0, what='particles count')
    DELAY = Num(0x080F433E, what='palette script delay')
    DELAYS = 0x08149D10
    CHILD = 0x0839AFC0, Num(0x080F412A, what='particles count')
    FLOWER, TILE = 0x084F6130, Num(0x080F4064, what='tile', code='H',
                                   most=1023)
    TOP = Num(0x080F3FD4, what='height over the unit', code='h', least=-128,
              most=127)
    DROP = Num(0x080F404A, what='pixels fallen')
    FALL = Num(0x080F4050, what='frames falling')

    REACTION = 0x0839B008, Num(0x080F4162,
                               what='frames before the reaction', least=0)
    def routine(self):
        yield from self.begin()
        pose = Pose(self, self.t, 0x3C, 0x0839B01C, 2)
        yield
        yield from self.ready(pose)
        objects = self.particles(*self.PARTICLES, lift=self.BELOW)
        flowers = [self.spawn(self.flower(_at(self.rom, '<B',
                                              self.DELAYS + i)[0], i))
                   for i in range(3)]
        script = self.script(0x08949F18, self.DELAY)
        self.song(0x0839B024)
        yield
        yield from self.until(script, objects, *flowers)
        yield
        child = self.spawn(self.child(*self.CHILD, 0x0839B02C))
        yield
        yield from self.until(pose, child)

    def flower(self, delay, i):
        """Two engine sprites (0x08005CC0), sequences 6 and 7 of one
        resource, moved down each frame."""
        yield from self.wait(delay)
        flags, rel = _at(self.rom, '<HH', self.FLOWER)
        y = self.y + self.TOP
        path = [y] + _ramp(y, y + self.DROP, self.FALL)
        found = {}
        for k, sequence in enumerate((6, 7)):
            entry = dict(resource=self.FLOWER, x=0, y=0, base=self.TILE,
                         palette=6, priority=1, start=0, window=False,
                         steps=self.steps(self.FLOWER + rel, sequence))
            moving = self.objects([entry], (self.x, y), self.t + 1)
            for t, pieces in moving.items():
                down = path[min(t - self.t - 1, len(path) - 1)] - y
                found.setdefault(t, []).extend(
                    (a0 & 0xFF00 | a0 + down & 0xFF, a1, a2)
                    for a0, a1, a2 in pieces)
        self.sorted.insert(0, found)
        yield from self.wait(len(path))


class MowDown(Skill):
    ANIMATION = 95
    LOADER = 0x0839B664, 8
    FIRST = 0x0839B6C4, Num(0x080F6192, what='particles count')
    CAST = 0x0839B6DC, Num(0x080F6248, what='particles count')
    LAST = 0x0839B754, Num(0x080F640E, what='particles count')
    INDEX = Num(0x080F6278, what='frames before the second picture')
    DELAY = Num(0x080F62DC, what='palette script delay')
    POSE = Num(0x080F621E, what='attacker pose')
    BEGINS = Num(0x080F614A, what='animation before the pose')

    REACTION = 0x0839B780, Num(0x080F644E,
                               what='frames before the reaction', least=0)
    def routine(self):
        yield from self.begin()
        first = self.sprite(0x088EF398, 0x3BF)
        self.struck(self.t + 2, self.t + 2,
                    (ATTACKER[0](), self.BEGINS + 1), {})
        blend = self.blend(0x0894D90C)
        self.particles(*self.FIRST)
        self.song(0x0839B798)
        yield
        yield from self.until(first, blend)
        self.off(2)
        pose = Pose(self, self.t, self.POSE, 0x0839B794, 1)
        yield
        yield from self.ready(pose)
        cast = self.particles(*self.CAST)
        yield
        yield from self.wait(self.INDEX - 1)
        second = self.sprite(0x088EF44C, 0x35D, 7, layer=3)
        blend = self.blend(0x0894D91C, first=8)
        script = self.script(0x089484DC, self.DELAY)
        self.song(0x0839B7A0)
        yield
        yield from self.until(cast, second, blend)
        self.off(3)
        yield from self.until(script, pose)
        yield
        yield
        self.reacted(self.t, *self.REACTION, NEVER)
        last = self.particles(*self.LAST)
        self.song(0x0839B7A8)
        yield
        yield from self.until(last)


class Whirlwind(Skill):
    ANIMATION = 99
    LOADER = 0x0839B904, 3
    PARTICLES = 0x0839B928, Num(0x080F6B1C, what='particles count')
    SCRIPTS = 0x0839B9B8
    CHILD = 0x0839B970, Num(0x080F69A4, what='particles count')
    INDEX = Num(0x080F6B94, what='frames before the targets')
    POSE = Num(0x080F6AE8, what='attacker pose')

    REACTION = 0x0839B9D0, Num(0x080F69DC,
                               what='frames before the reaction', least=0)
    def routine(self):
        yield from self.begin()
        pose = Pose(self, self.t, self.POSE, 0x0839B9E4, 1)
        yield
        yield from self.ready(pose)
        objects = self.particles(*self.PARTICLES)
        scripts = [self.script(*_at(self.rom, '<IH', self.SCRIPTS + 8 * i))
                   for i in range(3)]
        self.song(0x0839B9E8)
        yield
        yield from self.wait(self.INDEX - 1)
        child = self.spawn(self.child(*self.CHILD, 0x0839B9F0))
        yield
        yield from self.until(*scripts, objects, pose, child)


class EarthRender(Skill):
    ANIMATION = 100
    LOADER = 0x0839BA10, 2
    STANCE = Num(0x080F6FDC, what='attacker pose')
    OTHER = None
    TIMER = Num(0x080F7068, what='frames before the targets')
    ROCKS = 0x085000D8
    SEQUENCES = 0x08149D2C, 0x08149D30
    ORDERS = 0x08149D38, 0x08149D2C
    FLASH = 0x08949DD8
    GLOW = Num(0x080F7020, what='effect id of the attacker\'s flash')

    REACTION = 0x0839BA28, Num(0x080F6DF4,
                               what='frames before the reaction', least=0)
    def load(self):
        super().load()
        if self.OTHER:
            self.colour_row(*self.OTHER, self.obj_base, 6)

    def routine(self):
        yield from self.begin()
        pose = Pose(self, self.t, self.STANCE, 0x0839BA50, 2, self.unit())
        yield
        yield from self.ready(pose)
        self.flashed(self.t, self.GLOW)
        self.song(0x0839BA58)
        yield
        yield from self.wait(self.TIMER)
        child = self.spawn(self.rocks())
        yield
        yield from self.until(pose, child)

    def unit(self):
        return None

    def rocks(self):
        flags, rel = _at(self.rom, '<HH', self.ROCKS)
        entries, order = [], []
        for sequence, by in zip(self.SEQUENCES, self.ORDERS):
            index = _at(self.rom, '<b', sequence + 1)[0]
            entries.append(dict(
                resource=self.ROCKS, x=0, y=0, base=0x392, palette=6,
                priority=2, start=0,
                window=False, steps=self.steps(self.ROCKS + rel, index)))
            order.append(_at(self.rom, '<b', by + 1)[0])
        entries = [e for _, e in sorted(zip(order, entries),
                                        key=lambda one: one[0])]
        objects = self.particles(0, 0, entries=entries)
        script = self.script(self.FLASH)
        self.reacted(self.t, *self.REACTION)
        self.song(0x0839BA60)
        yield
        yield from self.until(objects, script)


class Firestream(EarthRender):
    ANIMATION = 329
    STANCE = Num(0x080F6FE4, what='attacker pose')
    OTHER = 0x088EAA30, 2
    FLASH = 0x0894848C
    GLOW = Num(0x080F702A, what='effect id of the attacker\'s flash')

    REACTION = 0x0839BA3C, EarthRender.REACTION[1]

    def unit(self):
        return CASTER()


class AirRender(Skill):
    """The pose is held at its blow while a picture shows by the attacker;
    released, its next event starts the one target's part, which the routine
    does itself."""
    ANIMATION = 105
    LOADER = 0x0839BC28, 5
    STANCE = Num(0x080F77EA, what='attacker pose')
    ENTRIES = 0x0839BCA8, Num(0x080F780E, what='attacker pose entries')
    PICTURE = 0x088F58E0
    ASIDE = 0x08149D4C
    PARTICLES = 0x0839BC64, Num(0x080F7978, what='particles count')
    REACTION = 0x0839BC94, Num(0x080F79AE,
                               what='frames before the reaction', least=0)

    SWUNG = Num(0x080DE02E, what='pose event of the swing song', least=0)

    def stand(self):
        return self.STANCE

    def swing(self):
        return UNARMED_SWING

    def swung(self, pose):
        """The pose task (0x080DDC18) plays the swing song itself."""
        while not pose.reached(self.t, self.SWUNG):
            yield
        self.songs.append((self.t, self.swing()))

    def routine(self):
        yield from self.begin()
        table, count = self.ENTRIES
        pose = Pose(self, self.t, self.stand(), table, count)
        self.spawn(self.swung(pose))
        yield
        yield from self.ready(pose)
        self.box(self.PICTURE, *_at(self.rom, '<2h', self.ASIDE + 4))
        blend = self.blend(0x0894D69C)
        first = self.script(0x0894A028)
        second = self.script(0x0894A050)
        self.song(0x0839BCB0)
        yield
        yield from self.until(first, second, blend)
        self.off(2)
        pose.resume(self.t, table + 4)
        yield
        yield from self.ready(pose)
        yield
        objects = self.particles(*self.PARTICLES)
        script = self.script(0x089484DC)
        self.reacted(self.t, *self.REACTION)
        self.song(0x0839BCB8)
        yield
        yield from self.until(pose, objects, script)


class MogLance(AirRender):
    """Air Render with the pose of the attacker's weapon (command 0x8007)."""
    ANIMATION = 131

    def stand(self):
        return ATTACKER[1]()

    def swing(self):
        return SWING()


class Wyrmkiller(AirRender):
    """A picture over the target turns over about its middle, rises and falls
    on it: a map sprite on a rotated background."""
    ANIMATION = 127
    VARIANT = 0
    SEQUENCES, COUNTS = 0x0839C964, 0x0839C96C
    ENTRIES = 0x0839CA34, Num(0x080FA882, what='attacker pose entries')
    LIFT = Num(0x080FA8D6, 0x080FA95C, 0x080FA9B0, 0x080FAA2A, 0x080FAAA0,
               0x080FAB44, 0x080FABC2, what='pixels over the unit',
               taken=True)
    OPENING = 0x0839C9D0, Num(0x080FA8DC, what='particles count')
    FLASHES = 0x0839C9D8
    MODELS, BASES = 0x0839C9E0, 0x0839C9E8
    ACROSS, DOWN = 0x0839CA48, 0x0839CA4A
    TURNS = 0x0839C9EC
    LAST = Num(0x080FAA7C, what='last scale of the turn', most=14)
    HOLD = Num(0x080FA9EC, what='frames before the turn')
    WAIT = Num(0x080FAAF8, what='frames after the turn')
    RISE = Num(0x080FAB1E, 0x080FAB94, what='pixels risen')
    RISING = Num(0x080FAB24, what='frames rising')
    FALL = Num(0x080FAB9A, what='pixels fallen')
    FALLING = Num(0x080FAB9C, what='frames falling')
    PARTICLES = 0x0839C970, Num(0x080FAC28, what='particles count')
    REACTIONS = 0x0839CA0C
    DELAY = Num(0x080FAC5C, what='frames before the reaction', least=0)

    def load(self):
        v = self.VARIANT
        self.load_sequence(_at(self.rom, '<I', self.SEQUENCES + 4 * v)[0],
                           _at(self.rom, '<B', self.COUNTS + v)[0])

    def stand(self):
        return ATTACKER[1]()

    def swing(self):
        return SWING()

    def turn(self, picture, scale, down=0):
        """The picture's height at `scale`, `down` under its place."""
        point = [_at(self.rom, '<B', table + self.VARIANT)[0]
                 for table in (self.ACROSS, self.DOWN)]
        picture.matrices[self.t] = bg_affine(
            point, (self.x, self.y - self.LIFT + down), (ONCE, scale), 0)

    def routine(self):
        v = self.VARIANT
        yield from self.begin()
        pose = Pose(self, self.t, self.stand(), *self.ENTRIES)
        self.spawn(self.swung(pose))
        yield
        yield from self.ready(pose)
        yield
        stood = self.t
        table, count = self.OPENING
        opening = self.particles(_at(self.rom, '<I', table + 4 * v)[0], count,
                                 lift=-self.LIFT)
        script = self.script(_at(self.rom, '<I', self.FLASHES + 4 * v)[0])
        self.song(0x0839CA38)
        yield
        yield from self.until(opening)
        self.freed(opening)
        yield from self.until(script)
        model = _at(self.rom, '<I', self.MODELS + 4 * v)[0]
        base = _at(self.rom, '<H', self.BASES + 2 * v)[0]
        picture = Turned(self.t, [self.affine_cell(model, c, base)
                                  for c, n in self.model_steps(model)
                                  for _ in range(n)])
        self.turned.append(picture)
        self.turn(picture, ONCE)
        blend = self.blend(0x0894D9E4)
        yield
        yield from self.wait(self.HOLD - 1)
        scales = _at(self.rom, '<%dh' % (self.LAST + 1), self.TURNS)
        for scale in scales + tuple(-s for s in reversed(scales)):
            self.turn(picture, scale)
            yield
        yield from self.wait(self.WAIT)
        for down in (_ramp(0, -self.RISE, self.RISING)
                     + _ramp(-self.RISE, self.FALL, self.FALLING)):
            self.turn(picture, -ONCE, down)
            yield
        objects = self.particles(*self.PARTICLES)
        self.reacted(self.t, self.REACTIONS + 20 * v, self.DELAY, stood)
        self.song(0x0839CA40)
        yield
        yield from self.until(pose, blend, picture)
        picture.end = self.t
        yield from self.until(objects)


class Sidewinder(Wyrmkiller):
    ANIMATION = 184
    VARIANT = 1


class FarFist(Skill):
    ANIMATION = 106
    LOADER = 0x0839BD08, 5
    STANCE = Num(0x080F7C34, what='attacker pose')
    FIST = 0x0839BD74, Num(0x080F7CA4, what='particles count')
    CHILD = 0x0839BD44, Num(0x080F7A80, what='particles count')
    STEP = Num(0x080F7D2E, what='frames before the picture')
    TIMER = Num(0x080F7E00, what='frames before the targets')
    FLASH = 0x0894ABF0
    NUMBER = Num(0x080DCA74, what='frames the damage number takes')
    COLOURS = ()

    REACTION = 0x0839BD8C, Num(0x080F7AC2,
                               what='frames before the reaction', least=0)
    def load(self):
        super().load()
        for block, first, obj, row in self.COLOURS:
            self.colour_row(block, first,
                            self.obj_base if obj else self.bg_base, row)

    def routine(self):
        yield from self.begin()
        pose = Pose(self, self.t, self.STANCE, 0x0839BDB4, 1, CASTER())
        yield
        yield from self.ready(pose)
        objects = self.particles(*self.FIST)
        self.song(0x0839BDBC)
        yield
        yield from self.until(objects)
        pose.resume(self.t, 0x0839BDB8)
        yield
        yield from self.ready(pose)
        yield
        yield from self.wait(self.STEP - 1)
        picture = self.sprite(0x088EF44C, 0x39D)
        blend = self.blend(0x0894D91C)
        script = self.script(self.FLASH)
        self.song(0x0839BDC4)
        yield
        yield from self.wait(self.TIMER - 1)
        child = self.spawn(self.reaction(*self.CHILD, 0x0839BDCC))
        yield
        yield from self.until(child, picture, blend, script, pose)


    def reaction(self, table, count, sound):
        """This child ends with the target's reaction (0x080DCFE4), not with
        its objects: with the damage number, the last of it to end."""
        self.reacted(self.t, *self.REACTION)
        self.particles(table, count)
        self.song(sound)
        yield from self.wait(self.REACTION[1] + self.NUMBER)


class BreathOfGod(FarFist):
    ANIMATION = 327
    FLASH = 0x0894AC40
    COLOURS = ((0x088EA7F0, 6, True, 6), (0x088EA81C, 1, True, 7),
               (0x088EA7F0, 6, True, 8), (0x088EAB24, 2, False, 6))
    REACTION = 0x0839BDA0, FarFist.REACTION[1]


class AirBlast(Skill):
    ANIMATION = 107
    SEQUENCES, COUNTS = 0x0839BE74, 0x0839BE7C
    MODELS, BASES = 0x0839BEB0, 0x0839BEB8
    DELAY = Num(0x080F8106, what='palette script delay')
    CHILD = 0x0839BE80, Num(0x080F7F1A, what='particles count')
    WAIT = Num(0x08149D5D, code='B', what='frames before one target')
    POSE = Num(0x080F8076, what='attacker pose')

    REACTION = 0x0839BEBC, Num(0x080F8284,
                               what='frames before the reaction', least=0)
    def load(self):
        self.load_sequence(_at(self.rom, '<I', self.SEQUENCES + 4)[0],
                           _at(self.rom, '<B', self.COUNTS + 1)[0])

    def routine(self):
        yield from self.begin()
        pose = Pose(self, self.t, self.POSE, 0x0839BED0, 1)
        yield
        yield from self.ready(pose)
        picture = self.sprite(_at(self.rom, '<I', self.MODELS + 4)[0],
                              _at(self.rom, '<H', self.BASES + 2)[0])
        first = self.script(0x0894A370)
        second = self.script(0x0894ACE0, self.DELAY)
        blend = self.blend(0x0894D69C)
        self.song(0x0839BED4)
        child = self.spawn(self.child(*self.CHILD, 0x0839BEDC, self.WAIT,
                                      reacts=False))
        began = self.t
        yield
        yield from self.until(picture)
        self.off(2)
        yield from self.until(blend, first, second, child)
        yield
        self.reacted(self.t, *self.REACTION, began)
        yield
        yield from self.until(pose)


class WildSwing(Skill):
    ANIMATION = 110
    LOADER = 0x0839C030, 6
    PARTICLES = 0x0839C078, Num(0x080F87E0, what='particles count')
    SOUNDS = Num(0x080F8814, what='sound count')
    INDEX = Num(0x080F8820, what='frames before the picture')
    CHILD = 0x0839C0C0, Num(0x080F8650, what='particles count')
    POSE = Num(0x080F87B0, what='attacker pose')

    REACTION = 0x0839C0F0, Num(0x080F8688,
                               what='frames before the reaction', least=0)
    def routine(self):
        yield from self.begin()
        pose = Pose(self, self.t, self.POSE, 0x0839C104, 1)
        yield
        yield from self.ready(pose)
        objects = self.particles(*self.PARTICLES)
        self.song(0x0839C108, self.SOUNDS)
        yield
        yield from self.wait(self.INDEX - 1)
        self.box(0x088F58BC)
        first = self.script(0x0894A130)
        second = self.script(0x0894ABF0)
        blend = self.blend(0x0894D92C)
        yield
        yield from self.until(pose)
        yield
        child = self.spawn(self.child(*self.CHILD, 0x0839C118))
        yield
        yield from self.until(objects, blend)
        self.off(2)
        yield from self.until(first, second, child)


class Warcry(Skill):
    ANIMATION = 117
    LOADER = 0x0839C3E0, 4
    STANCE = Num(0x080F9228, what='attacker pose')
    DELAY = Num(0x080F92AC, what='palette script delay')
    INDEX = Num(0x080F92CE, what='frames before the targets')
    CHILD = 0x0839C410, Num(0x080F90E8, what='particles count')
    GLOW = Num(0x080F9254, what='effect id of the attacker\'s flash')

    REACTION = 0x0839C428, Num(0x080F9124,
                               what='frames before the reaction', least=0)
    def routine(self):
        yield from self.begin()
        pose = Pose(self, self.t, self.STANCE, 0x0839C43C, 2, CASTER())
        yield
        yield from self.ready(pose)
        self.flashed(self.t, self.GLOW)
        yield
        yield from self.ready(pose, 1)
        self.box(0x088F58BC)
        first = self.script(0x08949AFC)
        second = self.script(0x08949CB8)
        third = self.script(0x0894ABF0, self.DELAY)
        blend = self.blend(0x0894D690)
        self.song(0x0839C444)
        yield
        yield from self.wait(self.INDEX - 1)
        yield from self.until(third)
        yield
        child = self.spawn(self.child(*self.CHILD))
        yield
        yield from self.until(pose, blend)
        self.off(2)
        yield from self.until(first, second, child)


class BangaaCry(Skill):
    ANIMATION = 128
    LOADER = 0x0839CA84, 4
    STANCE = Num(0x080FAE7A, what='attacker pose')
    PARTICLES = 0x0839CAFC, Num(0x080FAEE2, what='particles count')
    DELAY = Num(0x080FAF10, what='palette script delay')
    CHILD = 0x0839CB44, Num(0x080FAD52, what='particles count')
    WAIT = Num(0x08149D71, code='B', what='frames before one target')

    REACTION = 0x0839CB74, Num(0x080FB02E,
                               what='frames before the reaction', least=0)
    def routine(self):
        yield from self.begin()
        pose = Pose(self, self.t, self.STANCE, 0x0839CB88, 1, CASTER())
        yield
        yield from self.ready(pose)
        objects = self.particles(*self.PARTICLES)
        script = self.script(0x0894ABF0, self.DELAY)
        child = self.spawn(self.child(*self.CHILD, 0x0839CB94, self.WAIT,
                                      reacts=False))
        began = self.t
        self.song(0x0839CB8C)
        yield
        yield from self.until(objects, script, child)
        yield
        self.reacted(self.t, *self.REACTION, began)
        yield
        yield from self.until(pose)


class Swallowtail(Skill):
    ANIMATION = 141
    LOADER = 0x0839D1C8, 6
    FIRST = 0x0839D210, Num(0x080FC290, what='particles count')
    SECOND = 0x0839D258, Num(0x080FC31A, what='particles count')
    SOUNDS = Num(0x080FC2CC, what='sound count')
    INDEX = Num(0x080FC2D8, what='frames before the swallows')
    CHILD = 0x0839D288, Num(0x080FC0A0, what='particles count')
    POSE = Num(0x080FC1FC, what='attacker pose')

    REACTION = 0x0839D2B8, Num(0x080FC0D8,
                               what='frames before the reaction', least=0)
    def routine(self):
        yield from self.begin()
        pose = Pose(self, self.t, self.POSE, 0x0839D2CC, 1)
        yield
        yield from self.ready(pose)
        picture = self.sprite(0x088EDB7C, 0x3C6, loop=True)
        blend = self.blend(0x0894D7BC)
        looping = len(self.lines)
        self.script(0x08949554, until=NEVER)
        self.script(0x08949564, until=NEVER)
        first = self.particles(*self.FIRST)
        self.song(0x0839D2D0, self.SOUNDS)
        yield
        yield from self.wait(self.INDEX - 1)
        second = self.particles(*self.SECOND)
        yield
        yield from self.until(blend)
        self.stop_scripts(looping)
        picture.close(self.t)
        self.off(2)
        yield from self.until(first, second)
        yield
        child = self.spawn(self.child(*self.CHILD, 0x0839D2E0))
        yield
        yield from self.until(pose, child)


class Piercethrough(Skill):
    """A picture flies from the caster along its facing."""
    ANIMATION = 143
    SEQUENCES, COUNTS = 0x0839D388, 0x0839D390
    MODELS, BASES = 0x0839D3C4, 0x0839D3CC
    ACROSS, DOWN = 0x08149D80, 0x08149D84
    INDEX = Num(0x080FC5EE, what='frames before the picture')
    FLIGHT = Num(0x080FC6FC, what='frames flying')
    TIMER = Num(0x080FC722, what='frames before the targets')
    CHILD = 0x0839D394, Num(0x080FC48C, what='particles count')

    REACTION = 0x0839D3D0, Num(0x080FC4C6,
                               what='frames before the reaction', least=0)
    def load(self):
        self.load_sequence(_at(self.rom, '<I', self.SEQUENCES + 4)[0],
                           _at(self.rom, '<B', self.COUNTS + 1)[0])

    def routine(self):
        yield from self.begin()
        pose = Pose(self, self.t, ATTACKER[1](), 0x0839D3E4, 1)
        yield
        yield from self.ready(pose)
        self.songs.append((self.t + 1, SWING()))
        yield from self.wait(self.INDEX - 1)
        begun = self.t
        path = [_ramp(a, a + _at(self.rom, '<b', table + 1)[0], self.FLIGHT)
                for a, table in ((self.x, self.ACROSS), (self.y, self.DOWN))]

        def place(t):
            k = min(t - begun - 2, self.FLIGHT - 1)
            return (path[0][k], path[1][k]) if k >= 0 else (self.x, self.y)

        picture = self.sprite(_at(self.rom, '<I', self.MODELS + 4)[0],
                              _at(self.rom, '<H', self.BASES + 2)[0],
                              loop=True, place=place)
        blend = self.blend(0x0894DA90)
        self.song(0x0839D3E8)
        yield
        yield from self.wait(self.TIMER - 1)
        child = self.spawn(self.child(*self.CHILD))
        yield
        yield from self.until(child, blend)
        self.off(2)
        picture.close(self.t)
