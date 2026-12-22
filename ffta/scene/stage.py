#!/usr/bin/env python3
"""A scene run in Python, frame by frame, without drawing it.

    python -m ffta.scene.stage EVENT [--frames N]

`Stage` holds what the scene has set up: the map, the actors, the camera, the
message box, the brightness and the story flags.  `step()` is one frame.

The scheduling is the game's (docs/formats/scripts.md, "Running a script"):
a script runs instructions until one that waits, a child starts on the next
frame, `wait n` takes n + 1 frames.  How long an action takes (a walk, a fade)
is in DURATIONS; what is only approximated there is counted in `estimated`,
and an instruction with no effect here in `skipped`.
"""
import collections
import math
import struct
import sys

from ffta.battle import actors as battle_actors
from ffta.battle import encounters
from ffta.core.build import B, DEF_REC, DEFS, ENC_REC, UNIT
from ffta.core.rompath import take_rom
from ffta.field import terrain
from ffta.gfx import portraits, sprites
from ffta.scene import boxtext
from ffta.scene import cutscenes as cs
from ffta.scene import preview
from ffta.scene import scriptasm

SUB = 32                # position units in a tile
SPECIAL_END = 0x80      # actor ids 2 up to here are special units
SPECIALS_AT = 0x080CB74C        # literal: the special units' records
NO_SPRITE = 0xFFFF
SELECTORS = 128         # actors from here up are units of the encounter
CHILDREN = 16
ANY, UNNAMED = 0xFF, 0x80       # kinds several scripts may share

# what a script is waiting for
RUN, TIMER, JOB, KIND, KEY = 'run', 'timer', 'job', 'kind', 'key'


class Script:
    def __init__(self, pos, kind=None, counted=False, born=0):
        self.pos, self.kind, self.counted, self.born = pos, kind, counted, born
        self.state, self.left = RUN, 0


class Actor:
    def __init__(self, ident, x=0, y=0, facing=0, height=0):
        self.id, self.x, self.y = ident, x, y       # x, y in subunits
        self.facing, self.height = facing, height
        self.job = None                 # of a unit the encounter brought
        self.since = 0                  # the frame it was put on the map
        self.hidden, self.blend = False, False
        self.pose = None                # Pose; None: standing still
        self.motion = None              # Motion, while on the way

    @property
    def tile(self):
        return self.x // SUB, self.y // SUB


class Pose:
    """What `animate` and `set_animation` leave an actor doing: animation `n`
    since the frame `begin`, run 'once', in a 'loop', or held 'still' at
    picture `start`."""

    def __init__(self, n, begin, start=0, kind='once'):
        self.n, self.begin, self.start, self.kind = n, begin, start, kind


def action_of(n, facing):
    """The action of a sprite set that shows animation `n`; facing 2 and 3
    are drawn mirrored."""
    return 2 * n + (0, 1, 1, 0)[facing & 3]


class Motion:
    """An actor on its way: straight lines through `points` of (x, y,
    height), `frames` long from the frame `begin`."""

    def __init__(self, begin, frames, points, walk, hold, after, paced=False):
        self.begin, self.frames, self.points = begin, frames, points
        self.paced = paced      # its legs move though it does not walk
        self.walk = walk        # it goes through the walking action
        self.hold = hold        # frames of every picture; 0: the action's own
        self.after = after      # the facing it ends with; None: the way it went
        self.lengths = [abs(b[0] - a[0]) + abs(b[1] - a[1])
                        for a, b in zip(points, points[1:])]

    def place(self, actor, frame):
        """Put the actor where it is on `frame`; whether it has arrived."""
        k = min(frame - self.begin + 1, self.frames)
        total, segment = sum(self.lengths), 0
        if total:
            gone = total * k            # in 1/frames of a subunit
            while gone > self.lengths[segment] * self.frames:
                gone -= self.lengths[segment] * self.frames
                segment += 1
            part, whole = gone, self.lengths[segment] * self.frames
        else:
            part, whole = k, self.frames
        start, end = self.points[segment], self.points[segment + 1]
        actor.x, actor.y, actor.height = (
            between(a, b, part, whole or 1) for a, b in zip(start, end))
        actor.facing = heading(end[0] - start[0], end[1] - start[1],
                               actor.facing)
        if k < self.frames:
            return False
        if self.after is not None:
            actor.facing = self.after
        return True


class World:
    """What the scene asks of the game it is part of.  The defaults are a
    story just started with everyone alive; change them to take the other
    branch."""
    location = 0
    var13 = 0
    first_choice = False
    none_left = False

    def unit_ok(self, unit):
        return True

    def unit_free(self, unit):
        return True

    def unit_bit(self, unit, bit):
        return False

    def hp_above(self, unit, amount):
        return True


def _u16(b, at):
    return b[at] | b[at + 1] << 8


def _s16(b, at):
    return struct.unpack_from('<h', b, at)[0]


def _s8(v):
    return v - 256 if v > 127 else v


# Frames a waiting action takes.  The formulas and tables were measured on
# mGBA over the 233 shipped events (research/scene_trace.py); what has neither
# takes ESTIMATE and is counted as estimated.
ESTIMATE = 30
FIXED = {'setmap': 15, 'leave_scene': 4, 'clip_open': 11, 'clip_close': 7,
         'fade_default': 19, 'mission_banner': 197, 'judge_entrance': 102,
         'recruit': 177, 'vanish': 73}
# frames of `clip n`, by n
CLIP = {1: 126, 2: 126, 3: 126, 4: 126, 5: 113, 6: 70, 7: 106, 8: 257, 9: 55,
        10: 226, 11: 226, 12: 132, 13: 72, 14: 179, 15: 179, 18: 179,
        19: 182, 20: 388, 21: 231, 22: 62, 23: 278, 24: 329, 25: 304,
        26: 313, 27: 294, 28: 312, 29: 80, 30: 280, 31: 495, 32: 140, 33: 161,
        34: 83, 37: 158, 38: 158, 39: 158, 40: 90, 41: 49, 42: 158, 43: 158,
        44: 158, 45: 24, 46: 24, 47: 424, 48: 57, 49: 66}
# `animate` waits until the last picture of the action is loaded: the durations
# of the others and ANIMATE_LAG frames (ANIMATE_LAG too when its mode makes it
# loop, or the set has no such action)
ANIMATE_LAG = 3
PATHS = 0x08A19D18      # offsets to the paths `path_move` and `path_load` name
PATH_LAG = 3            # frames a path command takes besides the way
CAMERA_SPEEDS = (2, 4, 6, 8)    # pixels a frame, `camera` mode 0


def between(start, end, k, n):
    """`k` of `n` steps from `start` to `end`, halves away from zero (this
    rounding is the nearest to the camera of the game, frame by frame)."""
    d = end - start
    step = (abs(d) * k * 2 + n) // (2 * n)
    return start + (step if d >= 0 else -step)


def _line(start, end):
    """The tiles from `start` to `end`, along x and then along y."""
    x, y = start
    out = [(x, y)]
    while x != end[0]:
        x += 1 if end[0] > x else -1
        out.append((x, y))
    while y != end[1]:
        y += 1 if end[1] > y else -1
        out.append((x, y))
    return out


def heading(dx, dy, facing):
    """The facing of someone who goes dx, dy."""
    if not dx and not dy:
        return facing
    if abs(dx) >= abs(dy):
        return 3 if dx > 0 else 1
    return 0 if dy > 0 else 2


def eased(start, end, divisor):
    """Where a `camera` in mode 3 is on each of its frames: it speeds up to
    the middle of the way and slows down again (func_08128708)."""
    x, y = start[0] * 256.0, start[1] * 256.0
    tx, ty = end[0] * 256, end[1] * 256
    half = max(abs(tx - x), abs(ty - y)) // 2
    path = []
    for _ in range(999):
        dx, dy = tx - x, ty - y
        far = max(abs(dx), abs(dy))
        if far < 512:
            break
        if half < far:
            speed = 2 * half - far if divisor == 4 else half
            speed = max(speed // max(divisor, 1), 512)
        else:
            speed = max(far // max(divisor, 1), 256)
        length = math.hypot(dx, dy)
        step = min(speed, length)
        x, y = x + dx * step / length, y + dy * step / length
        path.append((int(x // 256), int(y // 256)))
    return path + [tuple(end)]


class Stage:
    event = None        # whose text the box shows; set by of_event

    def __init__(self, rom, code, world=None, tap=None):
        """`code` is one script's bytes.  With `tap` a message is answered
        by itself after that many frames."""
        self.rom, self.code = rom, bytes(code)
        self.lens = scriptasm.lengths(rom)
        self.world = world or World()
        self.tap = tap
        self.frame = 0
        self.root = Script(0)
        self.scripts = [self.root]
        self.over = False
        self.error = None
        self.flags = {}
        self.battle = None              # battle entry
        self.encounter = None           # whose units are loaded
        self.ground = None              # whose map is the scene's
        self.map = None
        self.map_since = 0              # the frame it was loaded
        self.grids = {}                 # map -> terrain
        self.actors = {}                # id -> Actor
        self.extras = []                # units with no id of their own
        self.units = []                 # the encounter's, as listed
        self.camera = (0, 0)
        self.pan = None                 # (frame begun, [camera a frame])
        self.fade = (0, 1, 16, 16, False)   # begun, frames, from, to, white
        self.follow = None              # actor id the camera is on
        self.message = None             # (message, speaker, corner)
        self.page = 0                   # of the message
        self.brightness = 0
        self.music = None
        self.clip = None
        self.paths = {}                 # slot -> [tile]
        self.jobs = self.sets = None    # read when first asked for
        self.seen = []                  # (frame, position, name, operands)
        self.skipped = collections.Counter()
        self.estimated = collections.Counter()

    @classmethod
    def of_event(cls, rom, event, **how):
        """The stage the preview image starts: the set up lines
        ffta/scene/preview.py puts before a scene, then the scene."""
        image = preview.image_of(rom, event)
        group, script, _ = preview.entry_of(rom, event)
        address = _address(rom, group, script)
        # an empty slot has the address of the group table that follows it
        original = (b'' if address in cs.groups(rom, cs.archive_base(rom))
                    else preview.script_bytes(rom, address))
        before = preview.setup(rom, event, original)
        code = scriptasm.loads('\n'.join(before),
                               scriptasm.lengths(rom)) + original
        stage = cls(image, code, **how)
        stage.event = event
        return stage

    # ---- running ------------------------------------------------------------
    def step(self):
        """One frame."""
        if self.over:
            return
        self.frame += 1
        for script in list(self.scripts):
            if self.over:
                break
            if script in self.scripts and script.born < self.frame:
                self._visit(script)
        if not self.scripts:
            self.over = True
        self._advance()

    def _advance(self):
        """Move what is on its way to where it is on this frame."""
        if self.pan:
            begin, path = self.pan
            k = self.frame - begin
            self.camera = path[min(k, len(path) - 1)]
            if k >= len(path) - 1:
                self.pan = None
        for actor in [*self.extras, *self.actors.values()]:
            if actor.motion and actor.motion.place(actor, self.frame):
                actor.motion = None

    def darkness(self):
        """(white, 0..16): how far the screen is faded to black, or to
        white."""
        begin, frames, start, end, white = self.fade
        k = self.frame - begin
        span = abs(end - start)
        gone = 0 if k <= 0 or not span \
            else min(span, (span * k - 1) // max(frames, 1))
        return white, start + gone if end > start else start - gone

    def run(self, frames=20000):
        """Step until the scene ends or `frames` pass; whether it ended."""
        for _ in range(frames):
            if self.over:
                break
            self.step()
        return self.over

    def press(self):
        """A button: the box turns its page, or whatever waits goes on."""
        for script in self.scripts:
            if script.state != KEY:
                continue
            if script is self.talking and self._more_pages():
                self.page += 1
                script.left = 0
            else:
                script.state, script.left = JOB, 1

    def _visit(self, script):
        if script.state == TIMER:
            if script.left:
                script.left -= 1
            if not script.left:
                script.state = RUN
            return
        if script.state == KIND:
            if not self._busy(script.left):
                script.state = RUN
            return
        if script.state == KEY:
            script.left += 1
            if self.tap is None or script.left < self.tap:
                return
            self.press()
        if script.state == JOB:
            script.left -= 1
            if script.left > 0:
                return
            script.state = RUN
            if self.message and script is self.talking:
                self.message = None
        self._execute(script)

    talking = None

    def _more_pages(self):
        if not self.message or self.event is None:
            return False
        pages = boxtext.pages(self.rom, self.message, self.event)
        return self.page + 1 < len(pages)

    def _busy(self, kind):
        return any(s.counted and (kind == ANY or s.kind == kind)
                   for s in self.scripts)

    def _execute(self, script):
        for _ in range(10000):
            pos = script.pos
            # 0xFF pads a script to the next one
            if pos == len(self.code) or self.code[pos:pos + 1] == b'\xff':
                return self.scripts.remove(script)
            if not 0 <= pos < len(self.code):
                return self._fail('a script ran past the end')
            op = self.code[pos]
            if op >= len(self.lens) or pos + self.lens[op] > len(self.code):
                return self._fail('no instruction at %04X' % pos)
            size = self.lens[op]
            args = self.code[pos + 1:pos + size]
            name = scriptasm.OPERANDS[op][0]
            self.seen.append((self.frame, pos, name, args, script))
            handler = getattr(self, '_op_' + name, None)
            if handler is None:
                self.skipped[name] += 1
                wait = None
            else:
                wait = handler(script, args)
            script.pos += size
            if wait is not None:
                if wait == 'end':
                    self.scripts.remove(script)
                else:
                    script.state, script.left = wait
                return
        self._fail('a script loops without waiting')

    def _fail(self, why):
        self.error, self.over = why, True

    def _job(self, script, name, frames=None):
        """Wait for an action: `frames` long, or what `name` always takes."""
        if frames is None:
            frames = FIXED.get(name)
        if frames is None:
            self.estimated[name] += 1
            frames = ESTIMATE
        return JOB, max(1, frames)

    # ---- flow ---------------------------------------------------------------
    def _spawn(self, script, kind, distance):
        at = script.pos + self.lens[self.code[script.pos]] + distance
        running = [s for s in self.scripts if s.counted]
        counted = len(running) < CHILDREN and (
            kind in (ANY, UNNAMED) or all(s.kind != kind for s in running))
        self.scripts.append(Script(at, kind, counted, self.frame))

    def _op_spawn_as(self, script, a):
        self._spawn(script, a[0], _s16(a, 1))

    def _op_spawn(self, script, a):
        self._spawn(script, UNNAMED, _s16(a, 0))

    def _op_end(self, script, a):
        return 'end'

    def _op_finish(self, script, a):
        self.over = True
        return 'end'

    def _op_wait(self, script, a):
        return TIMER, a[0]

    def _op_wait_long(self, script, a):
        return TIMER, _u16(a, 0)

    def _op_wait_kind(self, script, a):
        if self._busy(a[0]):
            return KIND, a[0]

    def _op_wait_all(self, script, a):
        if self._busy(ANY):
            return KIND, ANY

    def _op_stop_children(self, script, a):
        for s in self.scripts:
            s.counted = False

    def _op_goto(self, script, a):
        script.pos += _s16(a, 0)

    def _branch(self, script, a, taken):
        if taken:
            script.pos += _s16(a, len(a) - 2)

    def _op_if_flag(self, script, a):
        self._branch(script, a, self.flags.get(_u16(a, 0), 0))

    def _op_if_unit_ok(self, script, a):
        self._branch(script, a, self.world.unit_ok(a[0]))

    def _op_if_unit_free(self, script, a):
        self._branch(script, a, self.world.unit_free(a[0]))

    def _op_if_unit_bit(self, script, a):
        self._branch(script, a, self.world.unit_bit(a[0], a[1]))

    def _op_if_hp_above(self, script, a):
        self._branch(script, a, self.world.hp_above(a[0], a[1]))

    def _op_if_above_21b4(self, script, a):
        self._branch(script, a, False)

    def _op_if_location(self, script, a):
        here = self.world.location
        self._branch(script, a, here == a[0] if a[0] else 1 <= here <= 6)

    def _op_if_var13(self, script, a):
        self._branch(script, a, self.world.var13 == 1)

    def _op_if_none_left(self, script, a):
        self._branch(script, a, self.world.none_left)

    def _op_if_first_choice(self, script, a):
        self._branch(script, a, self.world.first_choice)

    def _entry_byte(self):
        return self.rom[DEFS - B + (self.battle or 0) * DEF_REC + 8]

    def _op_if_battle_bit0(self, script, a):
        self._branch(script, a, self._entry_byte() & 1)

    def _op_unless_battle_bit1(self, script, a):
        self._branch(script, a, not self._entry_byte() & 2)

    def _op_if_no_enc22(self, script, a):
        at = self._encounter_record()
        self._branch(script, a, at is None or not self.rom[at + 0x22])

    def _op_set_flag(self, script, a):
        self.flags[_u16(a, 0)] = a[2]

    # ---- the map and who is on it -------------------------------------------
    def _encounter_record(self, number=None):
        number = self.encounter if number is None else number
        if number is None:
            return None
        return encounters.table_base(self.rom) - B + number * ENC_REC

    def _op_set_battle(self, script, a):
        # the operand is an event: the last battle entry that runs it
        for entry, event, encounter in battle_actors.battle_entries(self.rom):
            if event == _u16(a, 0):
                self.battle, self.encounter = entry, encounter
                self.ground = _u16(self.rom,
                                   DEFS - B + entry * DEF_REC + 2)

    def _op_setmap(self, script, a):
        at = self._encounter_record(self.ground)
        if a[0]:
            self.map = a[0]
        elif at is not None:
            self.map = self.rom[at + 2]
        self.actors, self.extras, self.units = {}, [], []
        self.map_since = self.frame + 20    # when it has loaded
        # the screen is black until the scene fades in
        self.fade, self.pan = (self.frame, 1, 16, 16, False), None
        return self._job(script, 'setmap')

    def _op_leave_scene(self, script, a):
        return self._job(script, 'leave_scene')

    def _op_load_units(self, script, a):
        at = self._encounter_record()
        if at is None:
            return
        count = _u16(self.rom, at)
        units = struct.unpack_from('<I', self.rom, at + 4)[0] - B
        self.units = []
        for k in range(count):
            u = self.rom[units + k * UNIT:units + (k + 1) * UNIT]
            actor = Actor(u[0], u[5] * SUB, u[6] * SUB, u[7])
            actor.job, actor.since = u[1], self.frame
            self.units.append(actor)
            if u[0] in battle_actors.GENERIC:
                self.extras.append(actor)
            else:
                self.actors[u[0]] = actor

    _op_spawn_encounter_units = _op_load_units

    def unit_job(self, ident):
        """The job of an actor of 128 and up, which is unit `ident - 128` of
        the encounter, or None."""
        at = self._encounter_record()
        number = ident - SELECTORS
        if at is None or not 0 <= number < _u16(self.rom, at):
            return None
        units = struct.unpack_from('<I', self.rom, at + 4)[0] - B
        return self.rom[units + number * UNIT + 1]

    def find(self, ident):
        """The actor a script names `ident`, or None.  128 and up name a unit
        of the loaded encounter by its place in the list."""
        found = self.actors.get(ident)
        if found is None and 0 <= ident - SELECTORS < len(self.units):
            found = self.units[ident - SELECTORS]
        return found

    def _put(self, actor):
        """An actor a scene places, with the job it is known to have."""
        before = self.find(actor.id)
        if before in self.extras:
            self.extras.remove(before)
        if 0 <= actor.id - SELECTORS < len(self.units):
            self.units[actor.id - SELECTORS] = actor
        actor.job = self.unit_job(actor.id)
        if actor.job is None and before is not None:
            actor.job = before.job
        actor.since = self.frame
        self.actors[actor.id] = actor

    def _actor(self, ident):
        """The actor, made on the spot when the scene did not place it (a
        clan unit the game would have)."""
        found = self.find(ident)
        if found is None:
            found = self.actors[ident] = Actor(ident)
            found.job = self.unit_job(ident)
        return found

    def _op_place(self, script, a):
        self._put(Actor(a[0], (a[1] & 15) * SUB, (a[1] >> 4) * SUB, a[2],
                        a[4]))

    def _op_place5(self, script, a):
        self._put(Actor(a[0], (a[1] & 15) * SUB, (a[1] >> 4) * SUB, a[2]))

    def _op_remove_actor(self, script, a):
        if a[0] == 0:
            self.actors, self.extras, self.units = {}, [], []
        else:
            gone = self.find(a[0])
            if gone in self.extras:
                self.extras.remove(gone)
            self.actors.pop(a[0], None)
        return TIMER, 1

    def _op_show(self, script, a):
        self._actor(a[0]).hidden = False
        return RUN, 0

    def _op_hide(self, script, a):
        self._actor(a[0]).hidden = True
        return RUN, 0

    def _turn(self, script, actor, facing):
        quarters = (facing - actor.facing) % 4
        actor.facing, actor.pose = facing, None
        return self._job(script, 'facing', (9, 9, 16, 9)[quarters])

    def _op_facing(self, script, a):
        return self._turn(script, self._actor(a[0]), a[1])

    def _op_set_facing(self, script, a):
        self._actor(a[0]).facing = a[1]

    def _op_lookat(self, script, a):
        who, at = self._actor(a[0]), self._actor(a[1])
        dx, dy = at.x - who.x, at.y - who.y
        # 0 is +y, 1 is -x, 2 is -y, 3 is +x
        return self._turn(script, who,
                          (3 if dx > 0 else 1) if abs(dx) > abs(dy)
                          else (0 if dy > 0 else 2))

    def _op_actor_blend(self, script, a):
        self._actor(a[0]).blend = bool(a[1])

    def sprite_set(self, actor):
        """(set number, palette bank, own palette) of an actor, or None."""
        rom = self.rom
        if 1 < actor.id < SPECIAL_END:
            at = struct.unpack_from('<I', rom, SPECIALS_AT - B)[0] - B \
                + actor.id * sprites.UNIT_REC
            number, word = struct.unpack_from('<H2xH', rom, at + 4)
            bank, own = word & 15, word >> 4 & 0xFF
        else:
            if self.jobs is None:
                self.jobs = portraits.job_records(rom)
            if actor.job is None or actor.job >= len(self.jobs):
                return None
            record = self.jobs[actor.job]
            number = record['sprite']
            bank, own = record['sprite_palette'] >> 4, 0      # the enemy's
        return None if number == NO_SPRITE else (number, bank, own)

    def pictures(self, number, action):
        """[(duration, command, record offset)] of an action of a sprite
        set; empty when the set has no such action."""
        if self.sets is None:
            self.sets = sprites.sprite_sets(self.rom,
                                            sprites.bases(self.rom))
        if number >= len(self.sets):
            return []
        actions = self.sets[number]['actions']
        if action >= len(actions) or not actions[action]:
            return []
        anim = actions[action]
        out = []
        for f in range(sprites.u16(self.rom, anim)):
            at = anim - B + 4 + sprites.FRAME_REC * f
            out.append((self.rom[at + 8], self.rom[at + 9], at))
        return out

    def _op_animate(self, script, a):
        actor = self._actor(a[0])
        n, mode = _u16(a, 1), a[3]
        # a mode other than 0 lets it loop and the script goes straight on
        actor.pose = Pose(n, self.frame, 0, 'loop' if mode else 'once')
        look = self.sprite_set(actor)
        before = 0 if look is None or mode else sum(
            d for d, _, _ in self.pictures(look[0],
                                           action_of(n, actor.facing))[:-1])
        return self._job(script, 'animate', before + ANIMATE_LAG)

    def _op_set_animation(self, script, a):
        self._actor(a[0]).pose = Pose(_u16(a, 1), self.frame, a[3], 'still')

    def _op_refresh(self, script, a):
        actor = self.find(a[0])
        if actor is not None:
            actor.pose = None

    # ---- moving -------------------------------------------------------------
    def _op_teleport(self, script, a):
        actor = self._actor(a[0])
        actor.motion = None
        if a[1] != 0xFF:
            actor.x = a[1] * SUB
        if a[2] != 0xFF:
            actor.y = a[2] * SUB

    def _op_move_by(self, script, a):
        actor = self._actor(a[0])
        actor.motion = None
        actor.x += _s16(a, 1)
        actor.y += _s16(a, 3)
        actor.height += _s16(a, 5)

    def _go(self, actor, points, frames, walk=False, hold=0, after=None,
            paced=False):
        """Send an actor through `points` of (x, y, height).  A `paced` one
        goes through its standing action, which a slide leaves alone."""
        here = actor.x, actor.y, actor.height
        points = [here] + points
        if walk:
            actor.pose = None
        actor.motion = Motion(self.frame, max(1, frames), points, walk, hold,
                              after, paced)

    def _travel(self, script, a, x, y, speed, timed, extra, **how):
        """Move to x, y.  With `timed` the last operand is the frames the way
        takes and it goes straight, else it is its speed in subunits a frame
        and it goes along x, then along y (the game's order is not known)."""
        actor = self._actor(a[0])
        far = abs(x - actor.x) + abs(y - actor.y)
        frames = speed if timed else math.ceil(far / max(speed, 1))
        h = actor.height
        points = [(x, y, h)] if timed else [(x, actor.y, h), (x, y, h)]
        self._go(actor, points, frames, **how)
        return JOB, max(1, frames + extra)

    def _walk(self, script, a, x, y, facing, route, speed):
        # without a route each picture of the walk stays 16 frames
        return self._travel(script, a, x, y, speed, route, 1, walk=True,
                            hold=0 if route else 16, after=facing)

    def _op_walk_to(self, script, a):
        return self._walk(script, a, a[1] * SUB, a[2] * SUB, a[3], a[4],
                          _u16(a, 5))

    def _op_walk_by(self, script, a):
        actor = self._actor(a[0])
        return self._walk(script, a, actor.x + _s16(a, 1),
                          actor.y + _s16(a, 3), a[5], a[6], _u16(a, 7))

    def _op_slide_to(self, script, a):
        return self._travel(script, a, _s8(a[1]) * SUB, _s8(a[2]) * SUB,
                            _u16(a, 4), a[3], 2)

    def _op_slide_by(self, script, a):
        actor = self._actor(a[0])
        # a timed slide by was seen with the walking action (events 14, 18,
        # 22), the other slides with the standing one
        return self._travel(script, a, actor.x + _s16(a, 1),
                            actor.y + _s16(a, 3), _u16(a, 6), a[5], 2,
                            walk=bool(a[5]))

    def _op_change_height(self, script, a):
        actor = self._actor(a[0])
        frames = _u16(a, 4)
        actor.motion = None
        if frames:
            facing = actor.facing
            self._go(actor, [(actor.x, actor.y, actor.height + _s16(a, 1))],
                     frames, after=facing)
        else:
            actor.height += _s16(a, 1)
        return self._job(script, 'change_height', frames + 2)

    # A path is a list of tiles, one step apart, kept in a numbered slot.
    def _op_path_line(self, script, a):
        self.paths[a[2]] = _line((a[0] & 15, a[0] >> 4),
                                 (a[1] & 15, a[1] >> 4))

    def _op_path_line_from(self, script, a):
        self.paths[a[2]] = _line(self._actor(a[0]).tile,
                                 (a[1] & 15, a[1] >> 4))

    def _op_path_join(self, script, a):
        first = self.paths.get(a[0] & 15, [])
        second = self.paths.get(a[0] >> 4, [])
        self.paths[a[1]] = first + second[1:] if first else list(second)

    def _rom_path(self, number):
        table = PATHS - B
        at = table + struct.unpack_from('<I', self.rom, table + 4 * number)[0]
        return [(self.rom[at + 2 + 2 * k], self.rom[at + 3 + 2 * k])
                for k in range(_u16(self.rom, at))]

    def _op_path_load(self, script, a):
        self.paths[a[2]] = self._rom_path(_u16(a, 0))

    def _follow(self, script, name, actor, tiles, speed):
        """Walk an actor along `tiles` at `speed` subunits a frame."""
        if len(tiles) < 2:
            return self._job(script, name)
        actor.x, actor.y = tiles[0][0] * SUB, tiles[0][1] * SUB
        actor.pose = None
        # measured: a tile in 31 frames at speed 1, in 15.5 at speed 2
        frames = math.ceil((SUB - 1) * (len(tiles) - 1) / max(speed, 1))
        self._go(actor, [(x * SUB, y * SUB, actor.height)
                         for x, y in tiles[1:]], frames, paced=True)
        return JOB, frames + PATH_LAG

    def _op_path_walk(self, script, a):
        tiles = self.paths.get(a[1] & 15, [])
        if a[2]:
            tiles = tiles[::-1]
        return self._follow(script, 'path_walk', self._actor(a[0]), tiles,
                            a[1] >> 4 & 7)

    def _op_path_walk_range(self, script, a):
        # slots lo..hi one after the other; the steps between them join up
        tiles = []
        for slot in range(a[1] & 15, (a[1] >> 4) + 1):
            more = self.paths.get(slot, [])
            tiles += more[1:] if tiles and more[:1] == tiles[-1:] else more
        return self._follow(script, 'path_walk_range', self._actor(a[0]),
                            tiles, a[2])

    def _op_path_move(self, script, a):
        tiles = self._rom_path(a[1])
        if a[3] >> 4:
            tiles = tiles[::-1]
        return self._follow(script, 'path_move', self._actor(a[0]), tiles,
                            a[3] & 15)

    # ---- the picture --------------------------------------------------------
    def level(self, actor):
        """The height of the tile an actor stands on."""
        if self.map is None:
            return 2
        if self.map not in self.grids:
            self.grids[self.map] = terrain.grid_of(self.rom, self.map - 1)
        x, y = actor.tile
        return self.grids[self.map][(y % 16 * 16 + x % 16) * 2]

    def spot(self, actor):
        """Where an actor's position is on the map picture.  One tile of x
        goes 16 right and 8 down, one of y 16 left and 8 down; one of height,
        8 up."""
        return (256 + (actor.x - actor.y) // 2,
                248 + (actor.x + actor.y) // 4 - 8 * (self.level(actor) - 2)
                - actor.height)

    def _move_camera(self, end, mode, amount):
        start, self.camera, self.pan = self.camera, end, None
        if mode == 1 and not amount:
            return None
        if mode == 3:
            path = eased(start, end, amount)
            wait = JOB, len(path)
        else:
            far = math.dist(start, end)
            if mode == 1:
                frames = amount
            elif mode == 2:
                frames = math.ceil(far / max(amount, 1))
            else:
                frames = math.ceil(far / CAMERA_SPEEDS[(amount - 1) & 3])
            steps = max(0, frames - 1) if far else 0
            path = [tuple(between(s, e, k, steps) for s, e in zip(start, end))
                    for k in range(1, steps + 1)]
            wait = TIMER, steps
        if path:
            # where it is on this frame and the following ones
            self.camera, self.pan = start, (self.frame, path)
        return wait

    def _op_camera(self, script, a):
        self.follow = None
        return self._move_camera((_s16(a, 0), _s16(a, 2)), a[4], a[5])

    def _op_camera_on(self, script, a):
        self.follow = a[0]
        actor = self.find(a[0])
        if actor is None:
            self.skipped['camera_on nobody'] += 1
            return None
        x, y = self.spot(actor)
        # the actor ends 120 right of and 100 under the screen's corner
        return self._move_camera((x - 120, y - 100), a[1], a[2])

    def _op_brightness(self, script, a):
        self.brightness = a[2]          # 100: as the picture is, 0: faded
        to = 16 * (100 - min(a[2], 100)) // 100
        # modes 35 and 50 fade from and to white, 19 and 49 black
        self.fade = (self.frame, a[1], 0 if to else 16, to, a[0] in (35, 50))
        return self._job(script, 'brightness', a[1] + 4)

    def _op_fade_default(self, script, a):
        self.fade = (self.frame - 1, 16, 16, 0, False)     # in, 1 a frame
        return self._job(script, 'fade_default')

    def _op_fade_alpha(self, script, a):
        return self._job(script, 'fade_alpha', a[2] + 2)

    def _op_blend_on(self, script, a):
        return RUN, 0

    _op_blend_off = _op_blend_on

    def _op_bgm(self, script, a):
        self.music = a[0]
        return RUN, 0

    def _op_sfx(self, script, a):
        return TIMER, 1

    def _op_volume(self, script, a):
        return self._job(script, 'volume', _u16(a, 1) + 2)

    def _op_maptype(self, script, a):
        if a[0]:                # it waits while the map loads
            return JOB, 4

    # ---- the box ------------------------------------------------------------
    def _say(self, script, message, speaker, corner):
        self.message, self.page = (message, speaker, corner), 0
        self.talking = script
        return KEY, 0

    def _op_message(self, script, a):
        return self._say(script, a[0], a[1], a[2])

    def _op_message_centered(self, script, a):
        return self._say(script, a[0], None, None)

    def _op_notice(self, script, a):
        return self._say(script, a[0], None, 'notice')

    def _op_wait_key(self, script, a):
        self.talking = script
        return KEY, 0

    def _op_mission_banner(self, script, a):
        return self._job(script, 'mission_banner')

    def _op_picture(self, script, a):
        if a[7]:                # delay, fade in, hold, fade out
            return JOB, _u16(a, 0) + a[2] + _u16(a, 4) + a[6] + 5

    def _op_clip_open(self, script, a):
        return self._job(script, 'clip_open')

    def _op_clip_close(self, script, a):
        return self._job(script, 'clip_close')

    def _op_clip(self, script, a):
        self.clip = a[0]

    def _op_clip_wait(self, script, a):
        return self._job(script, 'clip_wait', CLIP.get(self.clip))

    def _op_judge_entrance(self, script, a):
        return self._job(script, 'judge_entrance')

    def _op_vanish(self, script, a):
        self._actor(a[0]).hidden = True
        return self._job(script, 'vanish')

    def _op_recruit(self, script, a):
        return self._job(script, 'recruit')

    def _op_event(self, script, a):
        # the script goes no further: into the battle (3), 6 (unnamed; seen
        # to stay there 19 times of 19), save the game (14, the staff roll)
        if a[0] in (3, 6, 14):
            self.over = True
            return 'end'
        if a[0] in (9, 10, 11):
            return self._job(script, 'event')

    def _op_to_title(self, script, a):
        self.over = True
        return 'end'


def _address(rom, group, script):
    table = cs.groups(rom, cs.archive_base(rom))[group - 1]
    return table + struct.unpack_from('<I', rom, table - B + script * 4)[0]


def main(argv):
    rom_path, argv = take_rom(argv)
    frames = 20000
    if '--frames' in argv:
        at = argv.index('--frames')
        frames = int(argv[at + 1])
        del argv[at:at + 2]
    if len(argv) != 1:
        print(__doc__)
        return 2
    with open(rom_path, 'rb') as f:
        rom = f.read()
    stage = Stage.of_event(rom, int(argv[0]), tap=40)
    ended = stage.run(frames)
    for frame, pos, name, args, _ in stage.seen:
        words = scriptasm._render(scriptasm.OPERANDS[scriptasm.BY_NAME[name]][1],
                                  args)
        print('%5d  %04X  %s' % (frame, pos, ' '.join([name] + words)))
    print(stage.error or ('ended' if ended else 'still running'),
          'at frame %d' % stage.frame)
    for title, counts in (('estimated', stage.estimated),
                          ('skipped', stage.skipped)):
        if counts:
            print('%s: %s' % (title, ', '.join(
                '%s %d' % c for c in counts.most_common())))
    return 1 if stage.error else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
