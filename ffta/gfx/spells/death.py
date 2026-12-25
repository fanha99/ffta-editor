"""Death: a reaper over the target, the target's soul rising from it as a
background, and the target's reaction.

Animation and routine: 61 0x080EFAB0, its tasks 0x080EF484 (the reaper),
0x080EF638 (the soul) and 0x080EF970 (the hit).

The routine is a generator written as skills.py's are.  `KILLED` is the
game's answer to 0x080DD670: the soul breaks up, else there is no soul and
the target only flinches.  A target without bit 7 of its +0xC, whose soul
goes back, is not drawn.  The reaper's lines and the soul's are moved one by
one as the game's line interrupt does; the unit's fall (0x080DF8E8) is not
drawn.
"""
import struct

from ffta.gfx import sprites
from ffta.gfx.spell import ATTACKER, BLANK, _at, _ramp
from ffta.gfx.spells.numbers import Num, Own
from ffta.gfx.spells.skills import Map, Skill, Task
from ffta.gfx.spells.units import Units

BLENDS = 0x0894D804, 0x0894D810
MODEL = 0x088ED8CC
SONGS = 0x08399B2C, 0x08399B34
RECORDS = 0x08399B04
PARTICLES = 0x08399ABC, 3
DELAYS = 0x08149D0C
SOUL_TILES = 0xEE40
SOUL_MAP_ORIGIN = 16, 48
SOUL_ROW = 7
VISIBLE = 160
PALETTE_LATE = Own('death.soul.colours', 5,
                   'frames from the conversion to the colours of the soul')
POSE = Own('death.soul.pose', 30, 'animation the soul is taken from')
STEP = Own('death.soul.step', 1, 'frame of that animation it is taken from',
           least=0)


class Sheared(list):
    """A map whose screen lines each show another row of it, moved sideways
    by `dx`: `lines` is (map row, dx) of each screen line."""

    def __init__(self, entries, vofs, dx, dy):
        super().__init__(entries)
        self.vofs = vofs + dy[0]
        self.lines = tuple(((r + vofs + dy[r]) % 256, dx[r])
                           for r in range(VISIBLE))


class Death(Skill):
    ANIMATION = 61
    LOADER = 0x08399A98, 3
    TILE = 0x3A2
    KILLED = True

    REAPER_MOTION = Num(0x080EF50C, what='frames the reaper rises')
    REAPER_RISE = Num(0x080EF506, what='pixels the reaper rises', taken=True)
    REAPER_WAIT = Num(0x080EF568, what='frames before the reaper goes')
    REAPER_LINES = Num(0x080EF5F4, what='lines of the reaper taken apart',
                       code='B')
    SOUL_WAIT = Num(0x080EF6A2, what='frames before the soul is made'), \
        Num(0x080EF6CE, what='frames before the soul is shown')
    SOUL_RISE = Num(0x080EF76A, what='pixels the soul rises', taken=True)
    SOUL_MOTION = Num(0x080EF770, what='frames the soul rises')
    SOUL_PAUSE = Num(0x080EF7CE, what='frames before the soul breaks up')
    MISS_SOUND = Num(0x080EFA18, what='frames before the sound of a miss')
    BREAK_FRAMES = Num(0x080EF83A, what='frames the soul breaks up')
    BREAK_COUNT = Num(0x080EF840, what='half lines of the first break')
    BREAK_TOP = Num(0x080EF890, what='lines of the break above the soul')

    def _cached_pixels(self, entries):
        found = super()._cached_pixels(entries)
        if not isinstance(entries, Sheared):
            return found
        rows = {}
        for x, y, colour in found:
            rows.setdefault(y, []).append((x, colour))
        return [(x - dx, r + entries.vofs, colour)
                for r, (row, dx) in enumerate(entries.lines)
                for x, colour in rows.get(row, ())]

    def soul(self):
        """The target's frame as a background (0x080DB00C): its map, its
        tiles in VRAM and, a few frames later, its colours."""
        units = Units(self)
        number = ATTACKER[0]()
        steps = [s for s in self.anim_steps(number, POSE(), 0) if s[3]]
        record = steps[STEP()][3] - 0x08000000
        tiles, oam = struct.unpack_from('<2I', self.rom, record)
        tiles += units.bases['tiles'] - 0x08000000
        dx, dy = struct.unpack_from('<2h', self.rom, record + 0x0C)
        mirror = self.rom[record + 0x11]
        entries, used = [BLANK] * 1024, 0
        for x, y, w, h, tile in sprites.frame_sprites(
                self.rom, units.bases['oam'] + oam):
            y = y - 256 if y >= 128 else y
            if mirror:
                x = -x - w
            wide = w // 8
            for i in range(wide * h // 8):
                data = tiles + 32 * (tile + i)
                at = SOUL_TILES + 32 * used
                self.vram[at:at + 32] = self.rom[data:data + 32]
                column = wide - 1 - i % wide if mirror else i % wide
                c = 2 + (x + dx + 8 * column) // 8
                r = 6 + (y + dy + 8 * (i // wide)) // 8
                entries[r % 32 * 32 + c % 32] = (
                    (at - 0x8000) // 32 | (0x400 if mirror else 0)
                    | SOUL_ROW << 12)
                used += 1
        self.lines.append([{self.t + PALETTE_LATE(): [
            (16 * SOUL_ROW, list(units.body_palette(number)), None)]}, None])
        return entries

    def soul_task(self):
        began = self.t
        yield from self.wait(self.SOUL_WAIT[0])
        entries = self.soul()
        shown_at = began + sum(self.SOUL_WAIT) - 1
        motion, pause = self.SOUL_MOTION, self.SOUL_PAUSE
        rise = [0] + _ramp(0, -self.SOUL_RISE, motion)
        breaking = shown_at + motion + pause + 1
        end = breaking + self.BREAK_FRAMES - 1
        left = SOUL_MAP_ORIGIN[0] - self.x
        dx = [0] * VISIBLE
        moved = {}
        top = self.y - self.SOUL_RISE - self.BREAK_TOP
        count = self.BREAK_COUNT
        for t in range(breaking + 1, end + 1):
            for i in range(min(count >> 1, 0x37) + 1):
                if 0 <= top + i < VISIBLE:
                    dx[top + i] += 1 if i & 1 else -1
            count += 2
            moved[t] = tuple(dx)

        def shown(t):
            m = min(max(t - shown_at - 1, 0), motion)
            vofs = (SOUL_MAP_ORIGIN[1] - self.y - rise[m]) & 511
            scroll = left & 511, vofs
            if t not in moved:
                return entries, scroll
            return Sheared(entries, vofs, moved[t], [0] * VISIBLE), scroll

        yield from self.wait(shown_at - self.t)
        self.blend(BLENDS[1])
        self.solid = self.t
        self.maps.append(Map(self.t, 2, shown, end - self.t))
        self.maps[-1].close(end)
        yield from self.wait(end - self.t)

    def reaper(self):
        """The frames of the reaper on the third background."""
        steps = self.steps(MODEL + _at(self.rom, '<H', MODEL + 2)[0])
        cells = [c for c, n in steps for _ in range(n)]
        motion = self.REAPER_MOTION
        rise = _ramp(0, -self.REAPER_RISE, motion)
        wipe = self.began + motion + self.REAPER_WAIT + 3
        shown, dy = {}, [0] * VISIBLE
        j, t = 0, self.began + 1
        while True:
            k = t - self.began - 1
            entries, ax, ay = self.map_cell(
                MODEL, cells[min(k, len(cells) - 1)], self.TILE, self.ROW)
            vofs = (ay - self.y - rise[min(k, motion - 1)]) & 511
            if t >= wipe:
                if 2 * j >= self.REAPER_LINES:
                    return shown
                for i in range(min(2 * j, VISIBLE)):
                    dy[i] += 2
                j += 1
                entries = Sheared(entries, vofs, [0] * VISIBLE, dy)
                vofs = entries.vofs & 511
            shown[t] = entries, ((ax - self.x) & 511, vofs)
            t += 1

    def routine(self):
        yield from self.begin()
        self.began, self.solid = self.t, None
        killed = self.KILLED
        self.blend(BLENDS[0])
        self.song(SONGS[0])
        delay = _at(self.rom, '<H', DELAYS + 2 * (not killed))[0]
        self.reacted(self.t, RECORDS + 20 * (not killed), delay)
        tasks = [Task(max(self.reaper()) + 1), Task(self.t + delay)]
        if killed:
            tasks.append(self.spawn(self.soul_task()))
        else:
            tasks.append(self.particles(*PARTICLES))
            song, = self.song_events(SONGS[1])
            self.songs.append((self.t + self.MISS_SOUND - 1, song[1]))
        yield
        yield from self.until(*tasks)

    def frames(self):
        out = super().frames()
        reaper = self.reaper()
        for t, f in enumerate(out):
            if t in reaper:
                entries, scroll = reaper[t]
                solid = self.solid is not None and t > self.solid
                f.bg3 = entries, scroll, None, solid
        return out


class Level5Death(Death):
    """LV5 Death: 61's effect started on each target in turn; the player has
    one.

    Animation and routine: 279 0x0810A4B0.
    """

    ANIMATION = 279

    def routine(self):
        yield
        yield from super().routine()
