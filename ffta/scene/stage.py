#!/usr/bin/env python3
"""A scene run in Python, frame by frame, without drawing it.

    python -m ffta.scene.stage EVENT [--frames N]
    python -m ffta.scene.stage --all        what is skipped or estimated,
                                            over every shipped scene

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
from ffta.core.rompath import take_rom
from ffta.scene import boxtext
from ffta.scene import cards
from ffta.scene import castfx
from ffta.scene import clipfx
from ffta.scene import flyfx
from ffta.scene import gleamfx
from ffta.scene import beamfx
from ffta.scene import shows
from ffta.scene import greyfx
from ffta.scene import usefx
from ffta.scene import numbers
from ffta.gfx.spells.casting import Casting
from ffta.scene import portalfx
from ffta.scene import preview
from ffta.scene import romdata
from ffta.scene import swipefx
from ffta.scene import unitfx
from ffta.gfx.spells import scene as unit_effects
from ffta.scene import changefx
from ffta.scene import clan as clans
from ffta.scene import scriptasm

SUB = 32                # position units in a tile
SPECIAL_END = 0x80      # actor ids 2 up to here are special units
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
        self.z = None                   # as the game's, 16 a level; None:
                                        # that of the tile under the actor
        self.job = None                 # of a unit the encounter brought
        self.side = 0                   # its flags, unit record +0x2A
        self.since = 0                  # the frame it was put on the map
        self.ghost = False              # named by a script, never placed
        self.bare = False               # no shadow apart (`actor_flags`)
        self.hidden, self.blend = False, False
        self.glow = None                # (eva, evb) while drawn blended
        self.pose = None                # Pose; None: standing still
        self.motion = None              # Motion, while on the way
        self.form = None                # sprite set `clip` 40, 41 gave it
        self.made = 0                   # its place among the map's objects
        self.kind = None                # the unit id its sprite goes by,
                                        # when a script names it otherwise
        self.member = None              # of the clan, when it has no id
        self.unturned = None            # (`set_facing`'s way, the one before)

    @property
    def tile(self):
        """The tile under the actor: a position is its tile's middle, so
        one short of it by less than half a tile is still on it."""
        return (self.x + SUB // 2) // SUB, (self.y + SUB // 2) // SUB


class Pose:
    """What `animate` and `set_animation` leave an actor doing: animation `n`
    since the frame `begin`, run 'once', in a 'loop', or held 'still' at
    picture `start`."""

    prop = False            # it holds the thing of PROP_SET
    held = None             # (ticks, frames): it stands there that long
    weapon = None           # (sprite set, palette, animation) swung along

    def __init__(self, n, begin, start=0, kind='once'):
        self.n, self.begin, self.start, self.kind = n, begin, start, kind


def action_of(n, facing):
    """The action of a sprite set that shows animation `n`; facing 2 and 3
    are drawn mirrored."""
    return 2 * n + (0, 1, 1, 0)[facing & 3]


class Motion:
    """An actor on its way: where it is on each frame from `begin` on, as
    (x, y, facing, z, picture)."""

    def __init__(self, begin, track, walk=False, paced=False, hold=0):
        self.begin, self.track = begin, track
        self.walk = walk        # it goes through the walking action
        self.paced = paced      # its legs move though it does not walk
        self.hold = hold        # frames of every picture; 0: the action's own
        self.picture = None     # of the walking action, when the way says it

    def place(self, actor, frame):
        """Put the actor where it is on `frame`; whether it has arrived."""
        k = max(0, min(frame - self.begin, len(self.track) - 1))
        actor.x, actor.y, actor.facing, actor.z, self.picture = self.track[k]
        return k == len(self.track) - 1


# `judge_entrance` (func_0812BA08): the judge, encounter JUDGES' unit number
# `judge` of the battle's encounter, comes down DROP height units onto the
# encounter's `judge_spot`, or onto `entrance_tile` with story flag SPOT_FLAG
JUDGES, JUDGE_SIDE, SPOT_FLAG = 29, 0x1000, 595
AUTO_FLAG = 594          # story flag: boxes turn their own pages
# the sprite animations its actions 3, 4 and 8 start (func_0809836C)
FALLING, LANDING, SALUTE = 18, 17, 14


def entrance_fall(drop):
    """[(height above the tile, eva, evb)] of the judge coming down, one a
    frame: an eighth of the way each frame, at least 1, while every second
    frame first eva rises to 16 and then evb drops to 0."""
    out, above, eva, evb, k = [], drop, 0, 16, 0
    while True:
        k += 1
        done = False
        if not k % 2:
            if eva < 16:
                eva += 1
            elif evb:
                evb -= 1
            else:
                done = True
        step = above // 8 or (above > 0)
        above -= step
        out.append((above, eva, evb))
        if not step and done:
            return out


class Entrance:
    """The judge on its way in from the frame `begin` on: the way down, then
    a turn through facings 1, 2, 3 and 0, `judge.turn` frames each."""
    walk = paced = False

    def __init__(self, begin, ground, n):
        self.begin, self.ground = begin, ground
        self.drop, self.turn = n.judge_drop, n.judge_turn
        self.fall = entrance_fall(self.drop)
        self.landed = next(k for k, (above, _, _) in enumerate(self.fall)
                           if not above)
        self.end = len(self.fall) + 4 * self.turn

    def place(self, actor, frame):
        k = frame - self.begin          # 0: the frame it appears
        if k < 0:
            return False
        if not k:
            actor.hidden, actor.glow = False, (0, 16)
            actor.z = self.ground + self.drop
            actor.pose = Pose(FALLING, frame)
        elif k <= len(self.fall):
            above, eva, evb = self.fall[k - 1]
            actor.z = self.ground + above
            actor.glow = None if k == len(self.fall) else (eva, evb)
            if k - 1 == self.landed:
                actor.pose = Pose(LANDING, frame)
        else:
            turn, part = divmod(k - len(self.fall), self.turn)
            if not part and turn:
                actor.facing = turn % 4
                actor.pose = Pose(SALUTE, frame) if turn == 4 else None
        if k < self.end:
            return False
        actor.z = None
        return True


# `vanish` (func_0812B7F0): the actor's hidden bit flips VANISH_FLIPS times, a
# frame each, and stays set.  VANISH_LOAD (its effect loading) and VANISH_DRAIN
# (the sparks dying, which we do not draw) are measured


class Vanishing:
    """An actor flickering out from the frame `begin` on."""
    walk = paced = False

    def __init__(self, begin, flips):
        self.begin, self.flips = begin, flips

    def place(self, actor, frame):
        k = frame - self.begin
        if k >= 0:
            actor.hidden = k >= self.flips - 1 or not k % 2
        return k >= self.flips - 1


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
# `leave_scene` (action 12 of func_08121A48) plays its sound and ends the sky's
# gradient; the sky changes SKY_OFF frames on (seen on event 80)
CHOSEN, MARCHE = 255, 2     # actor 255 is the flagged unit (func_081255C8)
# frames of `clip n`, by n
# `animate` waits until the last picture of the action is loaded: the durations
# of the others and ANIMATE_LAG frames (ANIMATE_LAG too when its mode makes it
# loop, or the set has no such action)
# `auto_advance n` with this story flag set: the next box turns its own pages.
# A page shows 2 frames a letter (func_08012950, the slowest speed) and stays n
# frames (func_080120F0, `@a` and `@p`).  Opening and closing were measured:
# within 2 frames on the 52 such boxes of events 101..105.
CAMERA_SPEEDS = (2, 4, 6, 8)    # pixels a frame, `camera` mode 0
NOBODY_AT = (-376, 676)     # where `camera_on` takes a unit that is not there
# animations whose pictures hold the shadow, and the actors without one
OWN_SHADOW, NO_SHADOW = (0, 3, 4, 32), {0x1F, *range(0x40, 0x47)}
# seen with the wider shadow: monsters by job, Totema by sprite set
# `animate 9` of these actors is another pose with a thing in the hands
# (func_08126D34, func_0809836C action 13)
PROP_ACTORS, PROP_ANIMATION, PROP_SET, PROP_PALETTE = range(20, 24), 12, 185, 1
# actors and jobs that go through their standing pictures (func_08124710)
LIVELY_ACTORS = {0x1E, *range(0x39, 0x40)}
LIVELY_JOBS = {0x31, 0x32, 0x45, 0x46, 0x47}
# unit flags of `units_pose` groups 1 and 2 (func_080C8240, func_080C8260);
# group 0 is who has neither these nor OTHER_SIDE (func_080C8298), and a group
# past 2 is everyone
SIDES, OTHER_SIDE = (0, 0x8000, 0x2000), 0x1000


def arc(z0, z1, p):
    """The height `p` subunits into a step from height `z0` to `z1`
    (func_0809B218): the natural cubic spline through z0, the higher of the
    two half way, and half a level over z1."""
    mid, end = max(z0, z1), z1 + 8
    half = SUB // 2
    d1, d2 = (mid - z0) / half, (end - mid) / half
    m = 6 * (d2 - d1) / (4 * half)          # the curve at the middle knot
    if p <= half:
        a, t, slope = z0, p, d1 - m * half / 6
    else:
        a, t, slope = end, SUB - p, -(d2 + m * half / 6)
    return math.floor(a + slope * t + m * t ** 3 / (6 * half))


def between(start, end, k, n):
    """Where the game's line from `start` to `end` in `n` steps is after `k`
    of them (func_080076A0, func_080076F4)."""
    if n <= 0 or k >= n:
        return end
    d = end - start
    step = (k * abs(d) + (n - n // 2 if n > 1 else 0)) // n
    return start + (step if d >= 0 else -step)


def next_picture(picture, x, y, tile):
    """The picture of a walk: it goes on by one 8 and 24 subunits from the
    middle of the tile being walked into (func_08127380)."""
    far = max(abs(x - (tile[0] * SUB + SUB // 2)),
              abs(y - (tile[1] * SUB + SUB // 2)))
    return ({1: 2, 3: 0} if 8 <= far < 24 else {0: 1, 2: 3}).get(picture,
                                                               picture)


def hop(h0, h1, speed, at):
    """The height `at` of the 32 subunits of a hop from h0 to h1, `speed` in
    16.16 subunits a frame: a natural spline through three heights
    (func_081277C8)."""
    if speed > 0x10000:
        p1 = h1 + 8 if h0 < h1 else h0 + 8
    else:
        p1 = max(h0, h1)
    p0, p2 = h0, h1 + 8
    x = at / 65536
    end, t = (p0, x / 16) if x <= 16 else (p2, (32 - x) / 16)
    return math.floor(end + (p1 - end) * t + (p2 - 2 * p1 + p0)
                      * (t ** 3 - t) / 4)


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


def eased(sines, start, end, divisor):
    """Where a `camera` in mode 3 is on each of its frames: it speeds up to
    the middle of the way, slows down again and stops within a pixel of the
    end (func_08128708, func_08007AD0).  `sines` is the game's table, 256
    steps a turn and 256 for one."""
    x, y = start[0] * 256, start[1] * 256
    tx, ty = end[0] * 256, end[1] * 256
    half = max(abs(tx - x), abs(ty - y)) // 2
    path = []
    for _ in range(999):
        if abs((x >> 8) - end[0]) <= 1 and abs((y >> 8) - end[1]) <= 1:
            break
        far = max(abs(tx - x), abs(ty - y))
        if half == 0:
            speed = 256
        elif half < far:
            speed = 2 * half - far if divisor == 4 else half
            speed = max(int(speed / max(divisor, 1)), 512)
        else:
            speed = max(far // max(divisor, 1), 256)
        turn = math.atan2((ty - y) >> 8, (tx - x) >> 8) / math.tau
        angle = int(turn % 1 * 65536) >> 8
        x += sines[angle + 64] * speed >> 8
        y += sines[angle] * speed >> 8
        path.append((x >> 8, y >> 8))
    return path


class Stage:
    event = None        # whose text the box shows; set by of_event

    def __init__(self, source, code, world=None, tap=None, clan=None):
        """`source` is a ROM image or a romdata.RomData; `code` is one
        script's bytes.  With `tap` a message is answered by itself after that
        many frames."""
        self.data, self.code = romdata.of(source), bytes(code)
        self.n = numbers.of(self.data)
        self.lens = self.data.lens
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
        self.layers = True              # `show_bg01`: the map is drawn
        self.actors = {}                # id -> Actor
        self.extras = []                # units with no id of their own
        # the player's: New Game's unless a save's is given (clan.from_save)
        self.clan = clan or clans.new_game(self.data)
        self.picked, self.bound = {}, {}    # `select_unit`, `bind_selected`
        self.generic = None             # actor of a member with no id
        self.units = []                 # the encounter's, as listed
        self.objects_made = 0
        self.camera = (0, 0)
        self.pan = None                 # (frame begun, [camera a frame])
        self.fade = (0, 1, 16, 16, False)   # begun, frames, from, to, white
        self.follow = None              # actor id the camera is on
        self.message = None             # (message, speaker, corner)
        self.page = 0                   # of the message
        self.auto = 0                   # `auto_advance`: frames a page stays
        self.turns = None               # of the box: frames of each page
        self.brightness = 0
        self.music = None
        self.bgm_on = False             # the music's channel plays something
        self.clip = None
        self.card = None                # `picture`: (frame, page, times)
        self.blank = False              # `reset_view`: black behind units
        self.clip_target = None         # `clip_actor`
        self.effect = None              # (actor, frame begun, it appears)
        self.entrance = (0, 0)          # `entrance_tile`
        self.flat_sky = None            # frame from which it has one colour
        self.recoloured = False         # the map, by `clip 6`
        self.cleared = ()               # cells of its props, by `clip 1..4`
        self.painted = {}               # colours of the map `clip 5` set
        self.filled = ()                # its ground painted over, by `clip 5`
        self.filled_at = None           # the camera then, until it moves
        self.portal = None              # (`clip` 12 or 13, frame it shows)
        self.swipe = None               # (`clip` 35..44, first step, camera x)
        self.black = 0                  # what it left on map and sky
        self.slid = None                # `map_since` of a map it took away
        self.change = None              # `clip` 40, 41: (n, tick 0, actors)
        self.flight = None              # `clip` 14, 15, 18: (actor, frame
                                        # begun, from, to), on the screen
        self.gleam = None               # `clip` 22: (actor, frame of it)
        self.seal = None                # `clip` 24..28: (frame of it,
                                        # caster, units, ready, Timeline)
        self.clip_length = None         # of `clip n` computed, not CLIP's
        self.spell = None               # `clip` 29, 33, 34: (frame its
                                        # pictures begin, unit, n, frames)
        self.beam = None                # `clip` 19: (frame of it, unit)
        self.show = None                # ffta.scene.shows: (frame, Show, units)
        self.cast = None                # `clip` 47: (frame of it, caster,
                                        # targets, pose's first event)
        self.use = None                 # `clip` 50: (frame of it, unit,
                                        # usefx.Timeline)
        self.sounds = []                # effects no instruction names
        self.paths = {}                 # slot -> [tile]
        self.seen = []                  # (frame, position, name, operands)
        self.skipped = collections.Counter()
        self.estimated = collections.Counter()

    @classmethod
    def of_event(cls, source, event, **how):
        """The stage the preview image starts: the set up lines
        ffta/scene/preview.py puts before a scene, then the scene."""
        data = romdata.of(source)
        original = data.script(event)
        before = preview.setup(data, event, original)
        code = scriptasm.loads('\n'.join(before), data.lens) + original
        stage = cls(data, code, **how)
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
        if self.effect:
            actor, begin, appear = self.effect
            k = self.frame - begin
            if k <= self.n.clipfx_swap:
                actor.hidden = (k < self.n.clipfx_swap) == appear
        if self.change:
            self._changing()
        if self.gleam:
            self._gleaming()
        if self.cast:
            self._casting()
        if self.use:
            self._using()
        if self.seal:
            self._sealing()
        if self.spell:
            self._spelling()
        if self.beam:
            self._beaming()
        if self.show:
            self._showing()
        if self.filled_at and tuple(self.camera) != self.filled_at:
            # the screen's maps are made from the map's layers anew only as
            # the camera moves (0x08019E84)
            self.filled_at = None
        if self.flight:
            actor, begin = self.flight[:2]
            if self.frame >= begin + flyfx.of(self.data).length:
                self.flight, actor.hidden = None, False
        if self.portal:
            n, begin = self.portal
            if self.frame >= begin + len(portalfx.radii(self.n, n)):
                self.portal = None
                if n == 13:                 # the screen stays black
                    self.fade = (self.frame, 1, 16, 16, False)
        if self.swipe:
            n, begin, _ = self.swipe
            waits = swipefx.of(self.data).waits[n in swipefx.IN]
            if self.frame == begin - 1 + waits:     # its BLDCNT takes over
                self.fade = (self.frame, 1, 0, 0, False)
        if self.swipe and self.frame >= self.swipe[1] + self.n.swipe_length:
            if self.swipe[0] in swipefx.OUT:
                self.slid = self.map_since
            else:
                self.slid = None
            self.black, self.swipe = self.curtain(), None
        if self.pan:
            begin, path = self.pan
            k = self.frame - begin
            self.camera = path[min(k, len(path) - 1)]
            if k >= len(path) - 1:
                self.pan = None
        for actor in [*self.extras, *self.actors.values()]:
            move = actor.motion
            if move and move.place(actor, self.frame):
                actor.motion = None
                if move.walk:           # it stays at the walk's last picture
                    actor.pose = Pose(1, self.frame, move.picture, 'still')

    def curtain(self):
        """Sixteenths of black `clip` 35..44 have on the map and the sky."""
        if self.swipe:
            n, begin, _ = self.swipe
            level = swipefx.of(self.data).level(n in swipefx.IN,
                                                self.frame - begin)
            if level is not None:
                return level
        return self.black

    def darkness(self):
        """(white, 0..16): how far the screen is faded to black, or to
        white."""
        if self.portal and self.portal[0] == 13:
            made = portalfx.of(self.data)
            k = self.frame - self.portal[1]
            if made and k >= 0:     # `clip 13` darkens by its own steps
                return False, made.fade[min(k + 1, len(made.fade) - 1)]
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
            if script.state != KEY or script is self.talking and self.turns:
                continue                # a box that turns itself takes none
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
            if script is self.talking and self.turns:
                if script.left >= self.turns[self.page]:
                    self._turn_page(script)
                return
            if self.tap is None or script.left < self.tap:
                return
            self.press()
            if script.state == KEY:     # its box turned a page
                return
        if script.state == JOB:
            script.left -= 1
            if script.left > 0:
                return
            script.state = RUN
            if self.message and script is self.talking:
                self.message = None
        self._execute(script)

    talking = None

    def _turn_page(self, script):
        """The next page of a box that turns itself, or its end."""
        if self.page + 1 < len(self.turns):
            self.page += 1
            script.left = 0
            return
        script.state, script.left = JOB, self.n.auto_close
        self.turns, self.auto = None, 0
        self.flags[AUTO_FLAG] = 0

    def _more_pages(self):
        if not self.message or self.event is None:
            return False
        pages = boxtext.pages(self.data, self.message, self.event)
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
            frames = self.n.wait.get(name)
        if frames is None:
            self.estimated[name] += 1
            frames = self.n.estimate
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
        return self.data.battle(self.battle or 0)['flags']

    def _op_if_battle_bit0(self, script, a):
        self._branch(script, a, self._entry_byte() & 1)

    def _op_unless_battle_bit1(self, script, a):
        self._branch(script, a, not self._entry_byte() & 2)

    def _op_if_no_enc22(self, script, a):
        found = self._encounter()
        self._branch(script, a, found is None or not found['objective'])

    def _op_set_flag(self, script, a):
        self.flags[_u16(a, 0)] = a[2]

    # ---- the map and who is on it -------------------------------------------
    def _encounter(self, number=None):
        number = self.encounter if number is None else number
        return None if number is None else self.data.encounter(number)

    def _op_set_battle(self, script, a):
        # the operand is an event: the last battle entry that runs it
        for entry, event, encounter in self.data.battle_entries():
            if event == _u16(a, 0):
                self.battle, self.encounter = entry, encounter
                self.ground = self.data.battle(entry)['encounter']

    def _op_setmap(self, script, a):
        found = self._encounter(self.ground)
        if a[0]:
            self.map = a[0]
        elif found is not None:
            self.map = found['map']
        self.actors, self.extras, self.units = {}, [], []
        self.map_since = self.frame + 20    # when it has loaded
        self.effect = self.portal = self.swipe = None
        self.card = None
        self.blank = False
        self.flat_sky = None
        self.recoloured = False
        self.cleared = ()
        self.painted, self.filled, self.filled_at = {}, (), None
        # the screen is black until the scene fades in
        self.fade, self.pan = (self.frame, 1, 16, 16, False), None
        return self._job(script, 'setmap')

    def _op_leave_scene(self, script, a):
        self.flat_sky = self.frame + self.n.sky_off
        self.sounds.append((self.frame, self.n.leave_sfx))
        return self._job(script, 'leave_scene')

    def _op_load_units(self, script, a):
        found = self._encounter()
        if found is None:
            return
        self.units = []
        for ident, job, x, y, facing, side in found['units']:
            actor = Actor(ident, x * SUB, y * SUB, facing)
            actor.job, actor.side, actor.since = job, side, self.frame
            actor.made = self._made()
            self.units.append(actor)
            if ident in battle_actors.GENERIC:
                self.extras.append(actor)
            else:
                self.actors[ident] = actor

    _op_spawn_encounter_units = _op_load_units

    def unit_job(self, ident):
        """The job of an actor of 128 and up, which is the encounter's unit
        `ident - 128` of the other side (func_08124CE8), or None."""
        found = self._encounter()
        number = ident - SELECTORS
        if found is None:
            return None
        units = [u for u in found['units'] if u[5] & SIDES[1]]
        return units[number][1] if 0 <= number < len(units) else None

    def _unit(self, ident):
        """Where in `units` the loaded unit is that `ident` of 128 and up
        names, or None."""
        found = [i for i, u in enumerate(self.units) if u.side & SIDES[1]]
        number = ident - SELECTORS
        return found[number] if 0 <= number < len(found) else None

    def find(self, ident):
        """The actor a script names `ident`, or None.  128 and up name a unit
        of the other side of the loaded encounter by its place among them,
        255 the unit `select_unit` flagged."""
        if ident in self.bound:
            return self.bound[ident]
        if ident == CHOSEN:
            # a scene run alone has not run the `select_unit` before it
            member = self.clan.flagged() or self.clan.by_special(MARCHE)
            if member is None:
                return None
            if member.actor is None:
                return self._generic(member)
            ident = member.actor
        found = self.actors.get(ident)
        if found is None and self._unit(ident) is not None:
            found = self.units[self._unit(ident)]
        return found

    def _generic(self, member):
        if self.generic is None or self.generic.member is not member:
            self.generic = Actor(CHOSEN)
            self.generic.member, self.generic.job = member, member.job
            self.generic.ghost = True
        return self.generic

    def _made(self):
        """A number for a new object of the map, in the order of creation."""
        self.objects_made += 1
        return self.objects_made

    def _put(self, actor, job=0):
        """An actor a scene places, with the job it is known to have, or the
        one the instruction gives (above 1)."""
        before = self.find(actor.id)
        if before in self.extras:
            self.extras.remove(before)
        # the same unit under another name: 128 and up, loaded under its own
        for name, other in list(self.actors.items()):
            if other is before and name != actor.id:
                del self.actors[name]
        slot = self._unit(actor.id)
        # the instruction's job is for a unit it makes (func_081242A0)
        if job > 1 and (before is None or before.ghost) \
                and actor.id not in self.bound:
            actor.job = job
        else:
            actor.job = self.unit_job(actor.id)
        if actor.job is None and before is not None:
            actor.job = before.job
        if before is not None:          # the same unit, on another tile
            actor.side = before.side
            actor.made = before.made
            if before.id != actor.id:       # it still looks as it did
                actor.kind = before.kind or before.id
        else:
            actor.made = self._made()
        if slot is not None:
            self.units[slot] = actor
        actor.since = self.frame
        self.actors[actor.id] = actor

    def _actor(self, ident):
        """The actor, made on the spot when the scene did not place it (a
        clan unit the game would have)."""
        found = self.find(ident)
        if found is None:
            if ident == CHOSEN:     # Marche, or whoever was flagged
                member = self.clan.flagged() or self.clan.by_special(MARCHE)
                ident = member.actor if member else ident
            found = self.actors[ident] = Actor(ident)
            found.ghost = True
            found.job = self.unit_job(ident)
        return found

    def _op_place(self, script, a):
        """`place actor x/y facing nibbles job` (func_081242A0)."""
        self._put(self._bare(Actor(a[0], (a[1] & 15) * SUB,
                                   (a[1] >> 4) * SUB, a[2])), a[4])

    def _bare(self, actor):
        """`actor`, without a shadow apart when its id says so: the flag
        `actor_flags` sets, given by func_081242A0 (`place`, `spawn_actor`;
        not `place5`)."""
        first = self.n.shadow_first
        actor.bare = first <= actor.id < first + self.n.shadow_count
        return actor

    def _op_place5(self, script, a):
        """`place5 actor x/y facing shown` (func_08124480): a last byte of 0
        leaves the unit hidden, until `show` or an effect."""
        actor = Actor(a[0], (a[1] & 15) * SUB, (a[1] >> 4) * SUB, a[2])
        actor.hidden = not a[3] & 15
        self._put(actor)

    def _op_spawn_actor(self, script, a):
        """A new actor on the first of three tiles that nobody stands on,
        facing another one (func_08125444)."""
        taken = {actor.tile for actor in (*self.actors.values(), *self.extras)}
        spots = [(a[k], a[k + 1]) for k in (2, 4, 6)]
        x, y = next((spot for spot in spots if spot not in taken), (0, 0))
        other = self.find(a[1])
        facing = heading(other.tile[0] - x, other.tile[1] - y, 0) \
            if other else 0
        self._put(self._bare(Actor(a[0], x * SUB, y * SUB, facing)))

    def _op_actor_to_spot(self, script, a):
        """`actor_to_spot actor n` (func_08124560): a unit that is not on the
        map appears on the encounter's deploy tile n, counted from 1, facing
        the first enemy (func_08124238)."""
        ident, spot = a[0], a[1] - 1
        actor = self.find(ident)
        if actor is None or actor.ghost:
            found = self._encounter()
            tiles = found['deploy'] if found else []
            if ident >= SELECTORS or not 0 <= spot < len(tiles):
                # 128 and up name a unit the player chose: there is none here
                self.skipped['actor_to_spot nobody'] += 1
                return
            x, y = tiles[spot]
            enemy = next((u for u in [*self.actors.values(), *self.extras]
                          if u.side & SIDES[1]), None)
            facing = heading(enemy.tile[0] - x, enemy.tile[1] - y, 0) \
                if enemy else 0
            self._put(Actor(ident, x * SUB, y * SUB, facing))
        elif not self._lively(actor):
            actor.pose = None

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
        old = actor.facing
        if actor.unturned and actor.unturned[0] == old:
            old = actor.unturned[1]
        quarters = (facing - old) % 4
        actor.facing, actor.pose, actor.unturned = facing, None, None
        return self._job(script, 'facing', (9, 9, 16, 9)[quarters])

    def _op_facing(self, script, a):
        return self._turn(script, self._actor(a[0]), a[1])

    def _op_set_facing(self, script, a):
        # it turns the picture only (unit +0x1F): `facing` still turns from
        # the way before (func_08126BFC reads the scene record)
        actor = self._actor(a[0])
        way = actor.facing
        if actor.unturned and actor.unturned[0] == way:
            way = actor.unturned[1]
        actor.facing, actor.unturned = a[1], (a[1], way)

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
        if actor.member is not None and actor.form is None:
            return clans.sprite(self.data, actor.member)
        ident = actor.kind or actor.id
        if 1 < ident < SPECIAL_END:
            number, bank, own = self.data.special(ident)
        else:
            job = None if actor.job is None else self.data.job(actor.job)
            if job is None:
                return None
            number, bank, own = job['sprite'], job['bank'], 0   # the enemy's
        if actor.form is not None:          # `clip` 40, 41
            number, own = actor.form, 0
        return None if number == NO_SPRITE else (number, bank, own)

    def pictures(self, number, action):
        """[(command, duration, ...)] of an action of a sprite set; empty
        when the set has no such action."""
        if number >= self.data.set_count():
            return []
        actions = self.data.actions(number)
        if action >= len(actions):
            return []
        return actions[action] or []

    def _op_animate(self, script, a):
        actor = self._actor(a[0])
        n, mode = _u16(a, 1), a[3]
        # a mode other than 0 lets it loop and the script goes straight on
        prop = n == 9 and actor.id in PROP_ACTORS
        if prop:
            n = PROP_ANIMATION          # what they do in its place
        actor.pose = Pose(n, self.frame, 0, 'loop' if mode else 'once')
        actor.pose.prop = prop
        look = self.sprite_set(actor)
        before = 0 if look is None or mode else sum(
            frame[1] for frame in self.pictures(
                look[0], action_of(n, actor.facing))[:-1])
        return self._job(script, 'animate', before + self.n.animate_lag)

    def _op_set_animation(self, script, a):
        self._actor(a[0]).pose = Pose(_u16(a, 1), self.frame, a[3], 'still')

    def _op_actor_flags(self, script, a):
        """Kind 0: whether the shadow drawn apart goes with the actor."""
        if a[1] == 0:
            self._actor(a[0]).bare = not a[2]

    def _op_refresh(self, script, a):
        actor = self.find(a[0])
        if actor is not None:
            actor.pose = None

    def _lively(self, actor):
        """Whether it goes through its standing pictures on its own."""
        return actor.id in LIVELY_ACTORS or actor.job in LIVELY_JOBS

    def _op_units_pose(self, script, a):
        """`units_pose group update` (func_081247B4, func_08124850).  With
        `update` the units of the group march in place, as in a battle; without
        it those of them that are not lively stop.  A turn, a walk or an
        animation ends the marching too."""
        group, update = a[0], a[1]
        for actor in [*self.extras, *self.actors.values()]:
            if group < len(SIDES):
                flags = actor.side & (SIDES[1] | SIDES[2] | OTHER_SIDE)
                if (flags if group == 0 else not actor.side & SIDES[group]):
                    continue
            if update:
                actor.pose = Pose(0, self.frame, 0, 'loop')
            elif actor.pose and actor.pose.kind == 'loop' \
                    and not self._lively(actor):
                actor.pose = None

    # What the drawing reads from `seen` (ffta/ui/stagefx.py); none waits.
    def _op_actor_palette(self, script, a):
        return None

    _op_actor_palette_set = _op_reset_palette = _op_weather = _op_actor_palette
    _op_shake = _op_shake_off = _op_actor_palette

    # ---- moving -------------------------------------------------------------
    def _op_teleport(self, script, a):
        actor = self._actor(a[0])
        actor.motion, actor.z = None, None
        if a[1] != 0xFF:
            actor.x = a[1] * SUB
        if a[2] != 0xFF:
            actor.y = a[2] * SUB

    def _ground(self, tx, ty):
        """The height of a tile, as the game holds an actor's."""
        if self.map is None:
            return 32
        grid = self.data.terrain(self.map)
        return grid[(ty % 16 * 16 + tx % 16) * 2] * 16

    def _height(self, actor):
        return self._ground(*actor.tile) if actor.z is None else actor.z

    def _op_move_by(self, script, a):
        actor = self._actor(a[0])
        actor.motion, z = None, self._height(actor)
        actor.x += _s16(a, 1)
        actor.y += _s16(a, 3)
        actor.z = z + _s16(a, 5)

    def _go(self, actor, track, **how):
        """Send an actor along `track`."""
        actor.motion = Motion(self.frame, track, **how)

    def _walk_track(self, actor, x, y, facing, value, timed):
        """The frames of a walk to x, y (func_08127458, func_08127594): both
        axes at once, the height that of the tile ahead, reached by a hop."""
        half = SUB // 2                 # the game's x is the tile's middle
        x0, y0 = actor.x + half, actor.y + half
        x1, y1 = x + half, y + half
        far = math.isqrt((x1 - x0) ** 2 + (y1 - y0) ** 2)
        frames = value if timed else far // max(value, 1)
        speed = (far << 16) // max(value, 1) if timed else value << 16
        ahead = (-15 if x1 < x0 else 15, -15 if y1 < y0 else 15)
        z, picture, rising = self._height(actor), 0, None
        px, py, track = x0, y0, []
        for k in range(1, max(frames, 1) + 1):
            qx, qy = between(x0, x1, k, frames), between(y0, y1, k, frames)
            if rising is None:
                dx = 0 if px >> 5 == x1 >> 5 else qx - px + ahead[0]
                dy = 0 if py >> 5 == y1 >> 5 else qy - py + ahead[1]
                tile = max(0, px + dx >> 5), max(0, py + dy >> 5)
                height = self._ground(*tile)
                picture = next_picture(picture, qx, qy, tile)
                if z != height and speed:
                    rising = [z, height, speed, tile]
                    z = hop(z, height, speed, min(speed, SUB << 16))
                    picture = 2 if picture < 2 else 0
            else:
                h0, h1, at, tile = rising
                at = min(at + speed, SUB << 16)
                z = hop(h0, h1, speed, at)
                rising[2] = at
                if at == SUB << 16:
                    z, rising = self._ground(qx >> 5, qy >> 5), None
                    picture = next_picture(max(0, picture - 1), qx, qy, tile)
            track.append((qx - half, qy - half, facing, z, picture))
            px, py = qx, qy
        track[-1] = track[-1][:3] + (None, track[-1][4])
        return track

    def _walk(self, script, actor, x, y, facing, route, value):
        facing = facing if facing < 4 else actor.facing
        track = self._walk_track(actor, x, y, facing, value, route == 1)
        actor.pose, actor.facing = None, facing
        self._go(actor, track, walk=True)
        return JOB, len(track) + 1

    def _op_walk_to(self, script, a):
        actor = self._actor(a[0])
        return self._walk(script, actor,
                          actor.x if a[1] >= 128 else a[1] * SUB,
                          actor.y if a[2] >= 128 else a[2] * SUB,
                          a[3], a[4], _u16(a, 5))

    def _op_walk_by(self, script, a):
        actor = self._actor(a[0])
        return self._walk(script, actor, actor.x + _s16(a, 1),
                          actor.y + _s16(a, 3), a[5], a[6], _u16(a, 7))

    def _slide(self, actor, x, y, mode, value):
        """A straight line that changes neither facing, pose nor height
        (func_08127228).  It sets off a frame after the instruction."""
        dx, dy = x - actor.x, y - actor.y
        frames = value if mode else math.isqrt(dx * dx + dy * dy) \
            // max(value, 1)
        actor.z = z = self._height(actor)
        x0, y0, facing = actor.x, actor.y, actor.facing
        track = [(x0, y0, facing, z, None)]
        track += [(between(x0, x, k, frames), between(y0, y, k, frames),
                   facing, z, None) for k in range(1, max(frames, 1) + 1)]
        self._go(actor, track)
        return JOB, max(1, frames + 2)

    def _op_slide_to(self, script, a):
        actor = self._actor(a[0])
        return self._slide(actor, actor.x if a[1] >= 128 else a[1] * SUB,
                           actor.y if a[2] >= 128 else a[2] * SUB,
                           a[3], _u16(a, 4))

    def _op_slide_by(self, script, a):
        actor = self._actor(a[0])
        return self._slide(actor, actor.x + _s16(a, 1),
                           actor.y + _s16(a, 3), a[5], _u16(a, 6))

    def _op_change_height(self, script, a):
        actor = self._actor(a[0])
        rise, value = _s16(a, 1), _u16(a, 4)
        frames = value if a[3] else abs(rise) // max(value, 1)
        actor.motion, z = None, self._height(actor)
        actor.z = z
        track = [(actor.x, actor.y, actor.facing, z, None)]
        track += [(actor.x, actor.y, actor.facing,
                   between(z, z + rise, k, frames), None)
                  for k in range(1, max(frames, 1) + 1)]
        self._go(actor, track)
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

    def _op_path_load(self, script, a):
        self.paths[a[2]] = self.data.path(_u16(a, 0))

    def _follow(self, script, name, actor, tiles, speed):
        """Walk an actor along `tiles` at `speed` subunits a frame
        (func_0809B88C).  It sets off from where the actor stands, along the
        axis of each step, towards the next tile; a step between heights goes
        through an arc, and a climb or drop of two levels or more has a crouch
        before it, a climb one after it too."""
        if len(tiles) < 2:
            return self._job(script, name)
        speed = max(speed, 1)
        x, y, legs = actor.x, actor.y, []
        for (ax, ay), (bx, by) in zip(tiles, tiles[1:]):
            to = (bx * SUB if bx != ax else x, by * SUB if by != ay else y)
            legs.append((((x, y), to), abs(to[0] - x) + abs(to[1] - y),
                         (bx - ax, by - ay),
                         self._ground(ax, ay), self._ground(bx, by)))
            x, y = to
        far = sum(leg[1] for leg in legs)
        # a tile takes 31 frames at speed 1: the frame that ends a step
        # begins the next one
        frames = max(1, math.ceil((far - len(legs)) / speed))
        track, facing = [], actor.facing

        def rest(leg, end):
            """The crouch at an end of a jump of two levels or more."""
            (a, b), _, _, z0, z1 = legs[leg][0], *legs[leg][1:]
            if abs(z1 - z0) > 16 and (not end or z1 > z0):
                x, y = b if end else a
                track.extend([(x, y, facing, z1 if end else z0, None)]
                             * self.n.path_crouch)

        at, done = 0, 0
        for k in range(1, frames + 1):
            s = far if k == frames else k * far // frames
            if k == 1:
                facing = heading(*legs[0][2], facing)
                rest(0, False)
            while at < len(legs) - 1 and s - done >= legs[at][1]:
                rest(at, True)
                done, at = done + legs[at][1], at + 1
                facing = heading(*legs[at][2], facing)
                rest(at, False)
            ((ax, ay), (bx, by)), d, _, z0, z1 = legs[at]
            p = min(s - done, d)
            z = arc(z0, z1, p) if z0 != z1 and p < SUB else z1
            track.append((between(ax, bx, p, d), between(ay, by, p, d),
                          facing, z, None))
        rest(at, True)
        track[-1] = track[-1][:3] + (None, None)
        actor.pose, actor.z = None, None
        self._go(actor, track, paced=True)
        return JOB, len(track) + self.n.path_lag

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
        tiles = self.data.path(a[1])
        if a[3] >> 4:
            tiles = tiles[::-1]
        return self._follow(script, 'path_move', self._actor(a[0]), tiles,
                            a[3] & 15)

    # ---- the picture --------------------------------------------------------
    def level(self, actor):
        """The height of the tile an actor stands on."""
        if self.map is None:
            return 2
        x, y = actor.tile
        return self.data.terrain(self.map)[(y % 16 * 16 + x % 16) * 2]

    def animation(self, actor):
        """The animation the game has `actor` in: walking is 1, standing 0."""
        if actor.motion is not None and (actor.motion.walk
                                         or actor.motion.paced
                                         and not actor.pose):
            return 1
        return actor.pose.n if actor.pose else 0

    def shadow(self, actor):
        """(x, y on the map picture, level) of the shadow drawn apart from
        an actor, or None where the pictures hold it (func_08097F04).  It
        stays on the ground of the tile under someone in the air."""
        if actor.bare or actor.id in NO_SHADOW \
                or self.animation(actor) in OWN_SHADOW:
            return None
        ground = self.level(actor)
        under = [self._height(other) for other in self.actors.values()
                 if other is not actor and not other.hidden
                 and other.tile == actor.tile]
        if under and self._height(actor) > min(under) + 0x30:
            ground = (min(under) + 0x30) >> 4
        x, y = self.spot(actor)
        return (x, y + actor.height + self._height(actor) // 2 - ground * 8,
                ground)

    def large_shadow(self, actor):
        """Whether it casts the wider shadow (tiles 297 and 298), as far as
        the game has been watched."""
        found = self.sprite_set(actor)
        return actor.job in self.n.shadow_jobs \
            or found is not None and found[0] in self.n.shadow_sets

    def spot(self, actor):
        """Where an actor's position is on the map picture.  One tile of x
        goes 16 right and 8 down, one of y 16 left and 8 down; one of height,
        8 up."""
        return (256 + (actor.x - actor.y) // 2,
                264 + (actor.x + actor.y) // 4 - self._height(actor) // 2
                - actor.height)

    def _move_camera(self, end, mode, amount, extra):
        """Start the camera towards `end`.  `extra` is what the wait takes
        besides the steps: `camera_on` one frame more than `camera`."""
        start, self.camera, self.pan = self.camera, end, None
        if mode == 1 and not amount:
            return (TIMER, 0) if extra else None
        if mode == 3:
            path = eased(self.data.sines(), start, end, amount)
            self.camera = path[-1] if path else start
            wait = JOB, len(path) + 1
        else:
            far = math.isqrt((end[0] - start[0]) ** 2
                             + (end[1] - start[1]) ** 2)
            if mode == 1:
                frames = amount
            else:
                speed = amount if mode == 2 \
                    else CAMERA_SPEEDS[(amount - 1) & 3]
                frames = math.ceil(far / max(speed, 1))
            steps = max(0, frames - 1)
            path = [tuple(between(s, e, k, steps) for s, e in zip(start, end))
                    for k in range(1, steps + 1)] if far else []
            wait = TIMER, (steps if far else 0) + (extra if far else 0)
        if path:
            # where it is on this frame and the following ones
            self.camera, self.pan = start, (self.frame, path)
        return wait

    def _op_camera(self, script, a):
        self.follow = None
        return self._move_camera((_s16(a, 0), _s16(a, 2)), a[4], a[5], 0)

    def _op_camera_on(self, script, a):
        self.follow = a[0]
        actor = self.find(a[0])
        if actor is None or actor.ghost and not (actor.x or actor.y):
            self.skipped['camera_on nobody'] += 1
            if a[0] not in PROP_ACTORS:     # the stage may lack someone
                return None
            # the game reads a unit that is not there and leaves the map
            return self._move_camera(NOBODY_AT, a[1], a[2], 1)
        # its tile counts, not where on the way it is nor how high it stands;
        # that ends 120 right of and 100 under the screen's corner
        tx, ty = actor.tile
        end = (256 + 16 * (tx - ty) - 120,
               264 + 8 * (tx + ty) - self._ground(tx, ty) // 2 - 100)
        return self._move_camera(end, a[1], a[2], 1)

    def _op_brightness(self, script, a):
        self.black = 0                  # its own BLDY takes over
        self.brightness = a[2]          # 100: as the picture is, 0: faded
        to = 16 * (100 - min(a[2], 100)) // 100
        # modes 35 and 50 fade from and to white, 19 and 49 black
        self.fade = (self.frame, a[1], 0 if to else 16, to, a[0] in (35, 50))
        return self._job(script, 'brightness', a[1] + 4)

    def _op_fade_default(self, script, a):
        self.black = 0
        self.fade = (self.frame - 1, 16, 16, 0, False)     # in, 1 a frame
        return self._job(script, 'fade_default')

    def _op_fade_alpha(self, script, a):
        return self._job(script, 'fade_alpha', a[2] + 2)

    def _op_blend_on(self, script, a):
        return RUN, 0

    _op_blend_off = _op_blend_on

    def _op_bgm(self, script, a):
        self.music, self.bgm_on = a[0], True
        return RUN, 0

    def _op_sfx(self, script, a):
        return TIMER, 1

    def _op_volume(self, script, a):
        # func_08127D0C ramps the channels that play; with the music alone
        # named and none playing it ends at once, and a ramp to 0 stops it
        level, frames, channels = a[0], _u16(a, 1), a[3]
        if channels == 1 and not self.bgm_on:
            frames = 1
        if channels & 1 and not level:
            self.bgm_on = False
        return self._job(script, 'volume', frames + 2)

    def _op_show_bg01(self, script, a):
        """Turns BG0 and BG1, the map's two layers, off and on: the sky and
        the units stay."""
        self.layers = bool(a[0])

    # They change the clan, the save or what comes after, nothing on screen.
    def _op_restore(self, script, a):
        return None

    _op_queue_scene = _op_set_byte_2190 = _op_var13_done = _op_restore
    _op_set_unit_bit = _op_clear_law_marks = _op_restore

    # `call_51` sends the battle's panel away and `restore_screen` reloads the
    # battle's graphics: a scene draws neither.  No wait in either.
    _op_call_51 = _op_restore_screen = _op_restore
    def _op_select_unit(self, script, a):
        """Flags one of the clan among the units on the map (254, 255), or
        notes the actor for `bind_selected` (func_0812260C)."""
        if a[0] >= 254:
            self.clan.select(a[0], [
                (u.id, u.side)
                # in the order the map's objects were made (func_080C7A74)
                for u in sorted([*self.actors.values(), *self.extras],
                                key=lambda u: u.made)
                if not u.ghost])
        else:
            self.picked[a[1]] = self.find(a[0])

    def _op_bind_selected(self, script, a):
        if self.picked.get(a[0]):
            self.bound[a[1]] = self.picked[a[0]]

    def _op_maptype(self, script, a):
        # type 1 takes the flags of `select_unit` off the clan (func_08123E00)
        if a[0] == 1:
            self.clan.unselect()
        if a[0]:                # it waits while the map loads
            return JOB, 4

    # ---- the box ------------------------------------------------------------
    def _say(self, script, message, speaker, corner):
        self.message, self.page = (message, speaker, corner), 0
        self.talking, self.turns = script, None
        if self.auto and self.flags.get(AUTO_FLAG) and self.event is not None:
            pages = boxtext.pages(self.data, self.message, self.event)
            self.turns = [self.n.auto_letter * page.ticks + self.auto
                          for page in pages] or None
            if self.turns:
                self.turns[0] += self.n.auto_open
        return KEY, 0

    def _op_message(self, script, a):
        return self._say(script, a[0], a[1], a[2])

    def _op_message_centered(self, script, a):
        return self._say(script, a[0], None, None)

    def _op_notice(self, script, a):
        return self._say(script, a[0], None, 'notice')

    def _op_wait_key(self, script, a):
        self.talking, self.turns = script, None
        return KEY, 0

    def _op_auto_advance(self, script, a):
        self.auto = _u16(a, 0)

    def _op_mission_banner(self, script, a):
        # func_0812803C slides it in, counts down, slides it out.  A, newly
        # pressed, ends the count once it is low enough (timed on mGBA)
        n = self.n
        count = n.banner_open + n.banner_timer      # the frame it runs out
        self.banner_out = count
        if self.tap:                # as a press every `tap` frames
            first = count - n.banner_skip + 1
            self.banner_out = min(count, -(-first // self.tap) * self.tap)
        return JOB, self.banner_out + n.banner_after

    def _op_reset_view(self, script, a):
        # func_08125938 fills the screen block of a background of the map
        # with a black tile
        self.blank = True

    def _op_picture(self, script, a):
        times = (_u16(a, 0), a[2], _u16(a, 4), a[6])
        self.card = (self.frame, a[3], times)
        if a[7]:
            return JOB, cards.length(*times)

    def _op_clip_open(self, script, a):
        return self._job(script, 'clip_open')

    def _op_clip_close(self, script, a):
        return self._job(script, 'clip_close')

    def _op_clip_actor(self, script, a):
        self.clip_target = a[0]     # whom the next battle animation is about

    def _op_clip(self, script, a):
        self.clip, self.clip_length = a[0], None
        if a[0] in (12, 13):
            made = portalfx.of(self.data)
            if made:
                begin = self.frame + self.n.portal_lead
                self.portal = a[0], begin
                tick, song = made.songs[a[0]]
                self.sounds.append((begin + tick, song))
            return
        if a[0] in swipefx.CLIPS:
            return self._swipe(a[0])
        if a[0] in flyfx.CLIPS:
            return self._fly(a[0])
        if a[0] in changefx.CLIPS:
            return self._change(a[0])
        if a[0] in gleamfx.CLIPS:
            return self._gleam()
        if a[0] in castfx.CLIPS:
            return self._cast()
        if a[0] in unitfx.CLIPS:
            return self._spell(a[0])
        if a[0] in greyfx.CLIPS:
            return self._seal(a[0])
        if a[0] in beamfx.CLIPS:
            return self._beam()
        if a[0] in usefx.CLIPS:
            return self._use()
        if a[0] in shows.CLIPS:
            return self._start_show(a[0])
        appear = clipfx.CLIPS.get(a[0])
        if appear is None or self.clip_target is None:
            return
        actor = self._actor(self.clip_target)
        begin = self.frame + self.n.clipfx_lead[a[0] - 48]
        self.effect = actor, begin, appear
        actor.hidden = appear
        # its task first has the unit stand in animation 1, whose pictures
        # hold no shadow (func_080DE278), and copies that one
        actor.pose = Pose(1, self.frame, 1, 'still')
        made = clipfx.of(self.data)
        if made:
            tick, song = made.song
            self.sounds.append((begin + tick, song))

    def _swipe(self, n):
        """The map leaves or comes back line by line."""
        made = swipefx.of(self.data)
        if not made:
            return
        begin = self.frame + self.n.swipe_lead
        self.swipe = n, begin, self.camera[0]
        tick, song = made.song
        self.sounds.append(
            (begin - 1 + made.sounds_after[n in swipefx.IN] + tick, song))

    def _change(self, n):
        """The units the game's table names take other sprite sets."""
        made = changefx.of(self.data)
        if not made:
            return
        begin = self.frame + self.n.change_lead[n - 40]
        self.change = n, begin, [self._actor(i) for i in made.units[n]]
        tick, song = made.songs[n]
        for start in made.begins if n == 40 else [0]:
            self.sounds.append((begin + start + tick, song))

    def _changing(self):
        n, begin, actors = self.change
        made, k = changefx.of(self.data), self.frame - begin
        for actor, swap, number in zip(actors, made.swaps[n], made.sets[n]):
            if actor and k == swap + self.n.change_shown[n - 40]:
                actor.form = number
                if n == 41:
                    actor.pose = Pose(changefx.ANIMATION, self.frame, 0)
                else:           # loaded anew, in pictures without a shadow
                    actor.pose = Pose(1, self.frame, 1, 'still')
        if k > made.begins[-1] + made.length and k > max(made.flash):
            self.change = None

    def _gleam(self):
        """A light turns above the unit the game's table names."""
        made = gleamfx.of(self.data)
        actor = made and self._actor(made.actor)
        if not actor:
            return
        self.gleam = actor, self.frame
        for after, (tick, song) in zip((self.n.gleam_lead, made.shown),
                                       made.songs):
            self.sounds.append((self.frame + after + tick, song))

    def _gleaming(self):
        actor, begin = self.gleam
        if self.frame == begin + self.n.gleam_lead + 1:
            # the game's first picture lasts its own duration from this
            # frame on; a pose counts from the frame after its begin
            actor.pose = Pose(gleamfx.ANIMATION, self.frame - 1, 0)
        if self.frame >= begin + gleamfx.of(self.data).length:
            self.gleam = None

    def _cast(self):
        """The unit the game's table names casts Stop on the other side."""
        rom = castfx.of(self.data)
        caster = rom and self._actor(castfx.caster_of(rom))
        look = caster and self.sprite_set(caster)
        if not look:
            return
        ready = self._ready(look[0], castfx.ANIMATION, caster.facing)
        targets = [a for a in self._opponents(caster) if not a.hidden]
        self.cast = self.frame, caster, targets, ready
        self.sounds += [(self.frame + t, song) for t, song
                        in castfx.sounds(rom, ready, len(targets), self.n)]

    def _ready(self, number, animation, facing, event=1):
        """The frame of an event of a pose, the first one by default."""
        ready = 0
        for frame in self.pictures(number, action_of(animation, facing)):
            if frame[0] == 8:
                event -= 1
                if not event:
                    break
            ready += frame[1]
        return ready

    def _opponents(self, caster):
        """Those of the other side (func_080C8240); a unit a script placed
        has no flags: the encounter's ids."""
        return [actor for n, actor in sorted(self.actors.items())
                if actor is not caster and not actor.ghost
                and (actor.side & SIDES[1] if actor.side else n >= 128)
                and not actor.side & (SIDES[2] | OTHER_SIDE)]

    def _lead(self, n):
        """The loader's frames of `clip 29`, 33 or 34."""
        return self.n.spell_lead[unitfx.CLIPS.index(n)]

    def _spell(self, n):
        """An ability's effect on the unit the game's table names."""
        rom = unitfx.image(self.data)
        if not rom:
            return
        for ident in unitfx.units(rom, n):
            unit = self.find(ident)
            if unit is not None:
                break
        else:
            unit = self._actor(ident)
        look = self.sprite_set(unit)
        if not look:
            return
        begin = self.frame + self._lead(n)
        pose, ready = unitfx.POSE.get(n), None
        if pose is not None:
            begin += self._ready(look[0], pose, unit.facing, unitfx.EVENT)
            ready = self._ready(look[0], pose, unit.facing)
        effect = unit_effects.effect(rom, n, palette=[0] * 256)
        self.sounds += [(begin + t, song) for t, song in effect.sounds()]
        self.spell = (begin, unit, n, len(effect.frames()), self.frame,
                      ready)

    def _beam(self):
        """Rays out of the unit the game's table names, then it dissolves."""
        rom = beamfx.image(self.data)
        if not rom:
            return
        ident = beamfx.record_of(rom)
        unit = self.find(ident)
        if unit is None:
            unit = self._actor(ident)
        self.sounds += [(self.frame + t, song) for t, song in
                        beamfx.Beam(rom, palette=[0] * 256, n=self.n).sounds()]
        self.beam, self.clip_length = (self.frame, unit), self.n.beam_length

    def _beaming(self):
        begin, unit = self.beam
        if self.frame == begin + self.n.beam_hide:
            unit.hidden = True
        if self.frame >= begin + self.n.beam_length:
            self.beam = None

    def animate_actor(self, actor, n, held=None):
        """`actor` runs animation `n` once, from now, standing `held`
        (ticks, frames) on the way."""
        actor.pose = Pose(n, self.frame, 0)
        actor.pose.held = held

    def pan_to(self, end, frames):
        """An effect moves the camera."""
        self.follow = None
        self._move_camera(end, 1, frames, 0)

    def still_actor(self, actor, n, picture):
        """`actor` stands at `picture` of animation `n`."""
        actor.pose = Pose(n, self.frame, picture, 'still')

    def _start_show(self, n):
        """An effect played from its files (ffta.scene.shows)."""
        show = shows.of(self.data, n)
        units = show and [self.find(i) or self._actor(i) for i in show.actors]
        if units is None or show.actors and not units[0]:
            return
        units = [u for u in units if u]
        if hasattr(show, 'start'):      # its times hang on the scene
            show = show.start(self, units)
        self.show = self.frame, show, units
        self.sounds += [(self.frame + t, song) for t, song in show.sounds]
        self.clip_length = show.length

    def map_palette(self):
        """The map's 256 colours as the scene's effects left them."""
        data = self.data.map_data(self.map)['palette']
        colours = struct.unpack('<%dH' % (len(data) // 2), data)
        # bit 15 is not shown, and a picture's colour is matched without it
        colours = [c & 0x7FFF for c in colours + (0,) * 256][:256]
        for i, colour in self.painted.items():
            colours[i] = colour
        return colours

    def paint(self, colours):
        """Set colours {number: BGR555} of the map until it is loaded
        again."""
        self.painted = {**self.painted, **colours}

    def _showing(self):
        begin, show, units = self.show
        show.act(self, units, self.frame - begin)
        if self.frame >= begin + show.length:
            self.show = None

    def _spelling(self):
        begin, unit, n, length, since, ready = self.spell
        if ready is not None and self.frame == since + self._lead(n):
            unit.pose = Pose(unitfx.POSE[n], self.frame, 0)
            unit.pose.held = ready - 1, math.inf    # until `refresh`
            unit.pose.weapon = (self.n.strike_set, self.n.strike_palette,
                                unitfx.SWING)
        if self.frame >= begin + length:
            self.spell = None

    def _seal(self, n):
        """The unit the game's table names casts; the other side's stand
        grey (ffta.scene.greyfx)."""
        made = greyfx.of(self.data)
        caster = made and self._actor(made.caster(n))
        look = caster and self.sprite_set(caster)
        if not look:
            return
        ready = self._ready(look[0], greyfx.ANIMATION, caster.facing)
        casting = Casting(self.data.effect_image(), greyfx.CASTING,
                          caster=(0, 0), ready=ready)
        units = self._opponents(caster)
        times = greyfx.Timeline(made.gaps, casting.frames(), len(units),
                                self.n)
        self.seal = self.frame, caster, units, ready, times
        self.clip_length = times.length
        self.sounds += [(self.frame + self.n.grey_lead + t, song)
                        for t, song in casting.sounds()]
        tick, song = made.song
        self.sounds.append((self.frame + times.window + tick, song))

    def _sealing(self):
        begin, caster, units, ready, times = self.seal
        k = self.frame - begin
        if k == self.n.grey_lead - 1:
            caster.pose = Pose(greyfx.ANIMATION, self.frame, 0)
            caster.pose.held = ready, Casting.hold(self.data.effect_image())
        if k == times.window:
            for actor in units:
                actor.hidden = False
                actor.pose = Pose(greyfx.KNEEL, self.frame, 0)
        for actor, start in zip(units, times.starts):
            if k == start + 1:
                actor.pose = None
        if k >= times.length:
            self.seal = None

    def _casting(self):
        begin, caster, _, ready = self.cast
        if self.frame == begin + self.n.cast_lead - 1:
            caster.pose = Pose(castfx.ANIMATION, self.frame, 0)
            caster.pose.held = ready, Casting.hold(self.data.effect_image())
        if self.frame >= begin + self.n.clip[47]:
            self.cast = None

    def _use(self):
        """The unit of `clip_actor` uses a Potion (ffta.scene.usefx)."""
        made = usefx.of(self.data)
        unit = made and self.clip_target is not None \
            and self._actor(self.clip_target)
        look = unit and self.sprite_set(unit)
        if not look:
            return
        ready = self._ready(look[0], castfx.ANIMATION, unit.facing)
        times = usefx.Timeline(made, ready, self.n)
        self.use = self.frame, unit, times
        self.clip_length = times.length
        self.sounds += [(self.frame + t, song) for t, song in times.sounds]

    def _using(self):
        begin, unit, times = self.use
        k = self.frame - begin
        if k == times.pose:
            unit.pose = Pose(castfx.ANIMATION, self.frame, 0)
            unit.pose.held = times.ready, self.n.item_hold
        if k >= times.length:
            self.use = None

    def _fly(self, n):
        """The unit the game's table names flies to where it stands."""
        made = flyfx.of(self.data)
        actor = made and self._actor(made.actors[n])
        if not actor:
            return
        begin = self.frame + self.n.fly_lead
        px, py = self.spot(actor)
        x, y = made.points[n]
        cx, cy = self.camera
        self.flight = (actor, begin, (x - cx, y - cy - self.n.fly_rise),
                       (px - cx, py - cy))
        tick, song = made.song
        self.sounds.append((begin + tick, song))

    def _op_clip_wait(self, script, a):
        return self._job(script, 'clip_wait',
                         self.clip_length or self.n.clip.get(self.clip))

    def _op_entrance_tile(self, script, a):
        self.entrance = a[0], a[1]

    def _op_judge_entrance(self, script, a):
        judge = next((u for u in [*self.actors.values(), *self.extras]
                      if u.side & JUDGE_SIDE), None)
        if judge is None:
            found = self._encounter()
            units = self.data.encounter(JUDGES)['units']
            if found is None or not 1 <= found['judge'] <= len(units):
                self.skipped['judge_entrance nobody'] += 1
                return
            ident, job, side = [units[found['judge'] - 1][k] for k in (0, 1, 5)]
            x, y = self.entrance if self.flags.get(SPOT_FLAG) \
                else found['judge_spot'][0]
            judge = Actor(ident, x * SUB, y * SUB)
            self._put(judge)
            judge.job, judge.side = job, side | JUDGE_SIDE
        judge.ghost = False
        judge.facing, judge.pose = 0, None
        judge.hidden, judge.glow = False, (0, 16)
        # its task finds the judge, then makes it, then starts the way down
        lead = self.n.judge_lead
        judge.motion = Entrance(self.frame + lead, self._ground(*judge.tile),
                                self.n)
        self.sounds.append((self.frame + lead, self.n.judge_sfx))
        return JOB, lead + judge.motion.end + 1

    def _op_vanish(self, script, a):
        actor = self._actor(a[0])
        load, flips = self.n.vanish_load, self.n.vanish_flips
        actor.motion = Vanishing(self.frame + load, flips)
        # the sound comes a frame before the first flip
        self.sounds.append((self.frame + load - 1, self.n.vanish_sfx))
        return JOB, load + flips + self.n.vanish_drain

    def _op_recruit(self, script, a):
        """The offer is accepted (A, the first answer): unit `a[0]` joins."""
        job = clans.story_job(self.data, a[0])
        if job is not None and self.clan.join(a[0], job) \
                and self.clan.flag_of(a[0]):
            self.flags[self.clan.flag_of(a[0])] = 1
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


def survey(rom):
    """Print what the shipped scenes use that the player lacks, most used
    first: instructions, and in how many events."""
    data = romdata.of(rom)
    counts = {'estimated': collections.Counter(),
              'skipped': collections.Counter()}
    events = collections.defaultdict(list)
    for event in range(1, 234):
        if not data.script(event):
            continue
        stage = Stage.of_event(data, event, tap=40)
        stage.run(40000 if event < 227 else 2000)   # 227 up loop for ever
        for title, total in counts.items():
            found = getattr(stage, title)
            total.update(found)
            for name in found:
                events[title, name].append(event)
    for title, total in counts.items():
        print(title + ':')
        for name, count in total.most_common():
            seen = events[title, name]
            print('  %-20s %5d in %3d events, first %s'
                  % (name, count, len(seen), ' '.join(map(str, seen[:6]))))


def main(argv):
    rom_path, argv = take_rom(argv)
    frames = 20000
    if '--frames' in argv:
        at = argv.index('--frames')
        frames = int(argv[at + 1])
        del argv[at:at + 2]
    if argv == ['--all']:
        with open(rom_path, 'rb') as f:
            survey(f.read())
        return 0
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
