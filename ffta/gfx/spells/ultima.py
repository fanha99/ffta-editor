"""The Ultima attacks (animations 23, 116, 136, 159, 183) and Omega (315, the
plasma in other colours): routine 0x08115D74,
its children 0x08115B6C (the target), 0x08115CE4 and 0x081160E4 (the dome).

The caster takes a pose with particles on itself; then a dome grows over the
target: two windows cut out a flat disc (BG3, one tile) and a plasma (BG2, one
6x6 block of tiles that scrolls and turns its colours) line by line, the screen
goes white and clears, and particles fall.  The poses, the target's own white
flash and the darkening are not drawn.
"""
from ffta.gfx.spell import ATTACKER, Frame, Spell, _at, _ramp, boxed
from ffta.gfx.spells.water import _ellipse
from ffta.gfx.spells.numbers import Num

SEQUENCE = 0x083A3D6C               # palettes, plasma and disc tiles, objects
LOADED = 4
DISC = 7 << 12 | 986                # the disc's one map entry
PLASMA = 0x088F02F0                 # a sprite object's data: a 32x32 map
PLASMA_AT = 6 << 12 | 987           # added to it
POSE = 0x083A3DEC                   # the caster's pose entries
GATHER, FALL = 0x083A3DC0, 0x083A3DA8       # one particle object each
GATHER_SOUND, DOME_SOUND = 0x083A3E04, 0x083A3DF4
MAP_COLOURS = 0x0894AC90            # a script over the map's palette
TURNING, FADING = 0x0894A3A4, 0x0894A3C8    # the plasma's
BLENDS = 0x0894D93C, 0x0894D94C     # alpha, then the white out
OMEGA = 315
OMEGA_ROWS = 0x088EABB8             # its second row for the plasma
RADIUS, GROW = 0x08149F60, 0x08149F66       # s16 by kind; kind 0 is this one


def _circle(x, y, radius):
    """{line: (start, end)} of 0x080D9F60."""
    out = {}
    wide, offset, decision = radius, 0, 3 - 2 * radius
    while radius and wide >= offset:
        for half, rows in ((wide, (y + offset, y - offset)),
                           (offset, (y + wide, y - wide))):
            for row in rows:
                out[row] = max(x - half, 0), min(x + half + 1, 240)
        if decision >= 0:
            wide -= 1
            decision -= 4 * wide
        offset += 1
        decision += 2 + 4 * offset
    return out


def _pixels(lines):
    return {y * 240 + x for y, (a, b) in lines.items() if 0 <= y < 160
            for x in range(a, b)}


class Ultima(Spell):
    WHITE = Num(0x08116384, what='frames of whitening')
    IDS = (23, 116, 136, 159, 183, OMEGA)

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        if animation not in (None,) + self.IDS:
            raise ValueError('animation %d is not of this routine' % animation)
        self.omega = animation == OMEGA
        super().__init__(rom, x, y, palette)

    def load(self):
        self.load_sequence(SEQUENCE, LOADED)
        if self.omega:
            line = self.colour_rows(OMEGA_ROWS)[1]
            self.bg_base[97:97 + len(line)] = line

    def _plasma(self):
        return [(v + PLASMA_AT) & 0xFFFF
                for v in self._runs(PLASMA + 8, 1024)]

    def _times(self):
        """(frame the caster's particles are made, the target's task, the
        dome's) from the start of the pose."""
        events, _ = self.pose(self.holds(POSE), (ATTACKER[0](), ATTACKER[1]()))
        gather = events[_at(self.rom, '<4B', POSE)[1]]
        target = events[3]          # the pose's end of its action
        # 16 frames of the target's fade and the two tasks' starts
        return gather, target, target + 18

    def _particle(self, address):
        return self.object_entry(address)

    def sounds(self):
        gather, target, _ = self._times()
        return [(start + tick, song)
                for start, table, count in ((0, GATHER_SOUND, 1),
                                            (target - gather, DOME_SOUND, 2))
                for tick, _, _, song, _ in
                (_at(self.rom, '<H2B2H', table + 8 * i) for i in range(count))]

    def _period(self, script):
        """Frames one pass of a looping script of turns and waits takes."""
        first, count, delay, commands = self._commands(script)
        return sum(length * (_at(self.rom, '<B', script + offset)[0]
                             if op == 10 else 1)
                   for op, _, length, offset in commands)

    def frames(self):
        """From the frame the caster's particles are made."""
        gather, target, dome = self._times()
        target, dome = target - gather, dome - gather
        alpha_control, alpha = self.blend_values(BLENDS[0])
        white_control, white = self.blend_values(BLENDS[1])
        whiten = dome + len(alpha)          # the second blend starts
        done = whiten + self.WHITE
        last_white = whiten + len(white)
        particles = self.objects([self._particle(GATHER)])
        for t, pieces in self.objects([self._particle(FALL)],
                                      begin=done + 1).items():
            particles.setdefault(t, []).extend(pieces)
        scripts = {}

        def add(at, found):
            for t, lines in found.items():
                scripts.setdefault(at + t, []).extend(lines)

        add(target + 1, self.scripts([(MAP_COLOURS, None)]))
        period, turning = self._period(TURNING), self.scripts([(TURNING,
                                                               None)])
        for at in range(dome - 1, done, period):
            add(at, turning)
        # The fade starts from the colours as they have turned by then, and
        # the turning goes on: what it writes is turned by as many steps
        _, _, _, commands = self._commands(FADING)
        start = dome + commands[0][2]
        turned, now = {}, list(self.bg_base[97:104])
        for t in range(max(scripts) + 1):
            for first, line, _ in scripts.get(t, ()):
                if first == 97:
                    now = list(line)
            turned[t] = now
        base, self.bg_base = self.bg_base, list(self.bg_base)
        self.bg_base[97:104] = turned[start]
        fading = self.scripts([(FADING, None)])
        self.bg_base = base
        for t in [t for t in scripts if t >= dome + max(fading)]:
            scripts[t] = [line for line in scripts[t] if line[0] != 97]
        for t, lines in fading.items():
            at = dome - 1 + t
            steps = next((k for k in range(7) if turned[start][-k:]
                          + turned[start][:-k] == turned.get(at)), 0)
            scripts.setdefault(at, []).extend(
                (first, line[-steps:] + line[:-steps], change)
                for first, line, change in lines)
        kind = 0
        radii = [0] + _ramp(0, _at(self.rom, '<h', RADIUS + 2 * kind)[0],
                            _at(self.rom, '<h', GROW + 2 * kind)[0])
        disc, plasma = [DISC] * 1024, self._plasma()
        sounds, sets = self.sounds(), {}
        colours, flash, out = list(self.bg_base), (0, 0, 0), []
        for t in range(max(max(particles) + 2, last_white + 1)):
            f = Frame()
            for first, line, change in scripts.get(t, ()):
                colours[first:first + len(line)] = line
                flash = change or flash
            f.bg_palette, f.flash = list(colours), flash
            f.obj_palette = list(self.obj_base)
            f.objects = particles.get(t, [])
            f.sounds = [s for when, s in sounds if when == t]
            if dome <= t < done:
                r = radii[min(t - dome, len(radii) - 1)]
                if r not in sets:
                    ground = _pixels(_ellipse(self.x, self.y - 4, r, r >> 1)
                                     if r >> 1 else {})
                    top = _circle(self.x, self.y - 4, r)
                    top = {y: v for y, v in top.items() if y < self.y - 4}
                    sets[r] = ground, ground | _pixels(top)
                ground, above = sets[r]
                f.windows = [(disc, ground),
                             (plasma, above, (0, (t - dome + 1) >> 1 & 511))]
                k = t - dome
                f.blend = alpha_control, alpha[min(k, len(alpha) - 1)]
            if whiten <= t:
                k = t - whiten
                if t <= last_white:
                    f.bright = white[min(k, len(white) - 1)] & 31
                if f.windows:
                    f.blend = white_control, 0x0010
            out.append(f)
        return out

    def parts(self):
        return [('particles %d' % (i + 1), boxed(
            [self.object_dots(e, k)
             for k in dict.fromkeys(c & 0x3F for c, _ in e['steps'])]))
            for i, e in enumerate(map(self._particle, (GATHER, FALL)))]


class Gather(Ultima):
    """The casting alone, as `clip 29` plays it (effect 391): the particles on
    the unit and their song."""

    def sounds(self):
        return self.song_events(GATHER_SOUND)

    def frames(self):
        particles, sounds, out = self.objects([self._particle(GATHER)]), \
            self.sounds(), []
        for t in range(max(particles) + 2):
            f = Frame()
            f.bg_palette = list(self.bg_base)
            f.obj_palette = list(self.obj_base)
            f.objects = particles.get(t, [])
            f.sounds = [s for when, s in sounds if when == t]
            out.append(f)
        return out

    def parts(self):
        return super().parts()[:1]

