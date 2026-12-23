"""Skills made of the same few things, each started at a fixed frame: a picture
on BG2 (a box of the loader's map at a place of its own, or a map sprite that
animates), particle objects, palette scripts, a blend and songs.  Routines
0x080F5208, 0x080FB75C, 0x08102DC0, 0x0810457C, 0x08105F64, 0x08106C04,
0x08106DA0, 0x08108D9C, 0x0810B25C, 0x0810C4D4, 0x0810D590, 0x0810E09C,
0x0811A66C.

The attacker's pose and the target's reaction are not drawn.  Where a routine
asks what kind the target is (0x080DD580) the answer is the captured unit's,
yes.
"""
from ffta.gfx.spell import ATTACKER, Frame, Spell, _at, boxed
from ffta.gfx.spells.numbers import Num

MAP = 0x5800


def _part(kind, at=0, **given):
    return dict(given, kind=kind, at=at)


def box(place, lift=0, at=0, hold=False):
    """`place`: u8, u8, the picture's anchor (0x080D7220).  It goes when
    its blend and scripts are done, or with `hold` stays to the end."""
    return _part('box', at, place=place, lift=lift, hold=hold)

def between(entries, animation):
    """From the first event a routine waits for in the attacker's pose to
    the second: {u8 type, event, repeat, delay} two at `entries`."""
    return ('pose', entries, animation)



def sprite(model, base, row=6, lift=0, at=0, wait=None, dx=0):
    """A map sprite (0x080D4B64).  Its map goes with its last step, later if
    the routine waits for it before ending the blend ('blend', a frame) or
    for the palette scripts too ('script')."""
    return _part('sprite', at, model=model, base=base, row=row, lift=lift,
                 wait=wait, dx=dx)


def pose(entries, animation, more=0):
    """`more` frames after the first event of a pose started as the routine
    begins."""
    return ('ready', entries, animation, more)

def once_done(entries, animation, more=0):
    """As `pose`, the pose started when all before it is over."""
    return ('done', entries, animation, more)

def then(frames):
    """`frames` after all before it is over."""
    return ('then', frames)

def parts_at(table, count, lift=0, at=0):
    return _part('particles', at, table=table, count=count, lift=lift)


def script(address, delay=None, at=0, held=True):
    """Without `held` the picture does not wait for the script."""
    return _part('script', at, address=address, delay=delay, held=held)


def blend(address, at=0):
    return _part('blend', at, address=address)


def sound(table, count=1, at=0):
    return _part('sound', at, table=table, count=count)


# animation: (loader sequence, entries, parts)
TABLE = {
    90: (0x0839B2AC, 4, [
        box(0x088F46F0, Num(0x080F532A)), script(0x08949F68), script(0x0894A9C8, Num(0x080F534C)),
        blend(0x0894D69C), parts_at(0x0839B2DC, Num(0x080F536A), Num(0x080F5364)), sound(0x0839B328, count=Num(0x080F5388))]),
    135: (0x0839CDD8, 6, [
        box(0x088F5A80), script(0x0894ABA0, Num(0x080FB822)), blend(0x0894DA08),
        parts_at(0x0839CE20, Num(0x080FB804)), sound(0x0839CEAC, Num(0x080FB84E)),
        parts_at(0x0839CE50, Num(0x080FB888), at='after')]),
    216: (0x0839F094, 4, [
        box(0x088F5A94, hold=True), blend(0x0894DA1C), parts_at(0x0839F0C4, Num(0x08102F18)),
        script(0x0894848C, Num(0x08102F36)), sound(0x0839F0F4, Num(0x08102F50))]),
    224: (0x0839F4F8, 4, [
        sprite(0x088F162C, 0x3D6, wait='blend'), blend(0x0894DC44),
        parts_at(0x0839F528, Num(0x0810465C)), sound(0x0839F5B4, Num(0x0810467A))]),
    250: (0x083A00B8, 6, [
        parts_at(0x083A0100, Num(0x08106006)), sound(0x083A015C, Num(0x0810603C)),
        box(0x088F4680, at=Num(0x08106048)), script(0x08948834, at=Num(0x08106048)),
        blend(0x0894D690, at=Num(0x08106048))]),
    258: (0x083A07FC, 5, [
        parts_at(0x083A0838, Num(0x08106CA6)), sound(0x083A087C, Num(0x08106CDC)),
        box(0x088F4680, Num(0x08106D16), at=Num(0x08106CE8)), script(0x08948C7C, Num(0x08106D2C), at=Num(0x08106CE8)),
        blend(0x0894D6A8, at=Num(0x08106CE8))]),
    259: (0x083A08CC, 5, [
        parts_at(0x083A0908, Num(0x08106E42)), sound(0x083A094C, Num(0x08106E78)),
        box(0x088F46AC, at=Num(0x08106E84)), script(0x08948CC4, Num(0x08106EC4), at=Num(0x08106E84)),
        blend(0x0894D69C, at=Num(0x08106E84))]),
    270: (0x083A11E0, 2, [
        sprite(0x088ED3F0, 943), blend(0x0894D6B4), sound(0x083A1224, count=Num(0x08108F0C))]),
    286: (0x083A1EC4, 3, [
        sprite(0x088F1D9C, 0x3CC), blend(0x0894D69C), sound(0x083A1F1C, count=Num(0x0810B37C)),
        parts_at(0x083A1EE8, Num(0x0810B3D2), at=between(0x083A1F14, 0x35)),
        sound(0x083A1F24, at=between(0x083A1F14, 0x35), count=Num(0x0810B408))]),
    293: (0x083A2400, 3, [
        sprite(0x088F2BF0, 889), blend(0x0894D690), script(0x0894CC1C),
        sound(0x083A24DC, count=Num(0x0810C62E)), parts_at(0x083A2424, Num(0x0810C670), at=Num(0x0810C63A)),
        sound(0x083A24E4, at=Num(0x0810C63A), count=Num(0x0810C68E))]),
    298: (0x083A275C, 4, [
        box(0x088F58BC, Num(0x0810D642)), script(0x0894CCC0), blend(0x0894D69C),
        parts_at(0x083A278C, Num(0x0810D670)), sound(0x083A27B8, Num(0x0810D6A6))]),
    302: (0x083A29B0, 3, [
        sprite(0x088F2BF0, 889), blend(0x0894D7E4), script(0x0894CC1C),
        parts_at(0x083A29D4, Num(0x0810E192)), sound(0x083A2A00, Num(0x0810E1B0))]),
    74: (0x0839A94C, 4, [
        parts_at(0x0839A97C, Num(0x080F2F58)), script(0x0894ABA0), sound(0x0839AA10, Num(0x080F2F98))]),
    111: (0x0839C168, 5, [
        sprite(0x088EF398, 0x3BF, wait='script'), blend(0x0894D90C), parts_at(0x0839C1A4, Num(0x080F8A7C)),
        script(0x0894AAB0, Num(0x080F8A9C)), sound(0x0839C208, count=Num(0x080F8AAA)),
        parts_at(0x0839C1BC, Num(0x080F8BB2), at=once_done(0x0839C200, 0x6D, Num(0x080F8B62))),
        sound(0x0839C210, at=once_done(0x0839C200, 0x6D, Num(0x080F8B62)), count=Num(0x080F8BEC))]),
    132: (0x0839CCD0, 4, [
        sprite(0x088EF398, 0x3BF, wait='script'), blend(0x0894D90C), parts_at(0x0839CD00, Num(0x080FB5B8)),
        script(0x0894AAB0, Num(0x080FB5D6)), sound(0x0839CD78, count=Num(0x080FB5E2)),
        parts_at(0x0839CD18, Num(0x080FB6D2), at=once_done(0x0839CD74, 0x6D)),
        sound(0x0839CD80, Num(0x080FB708), at=once_done(0x0839CD74, 0x6D))]),
    254: (0x083A0488, 4, [
        parts_at(0x083A04B8, Num(0x08106656)), sound(0x083A04FC, Num(0x0810668C)),
        sprite(0x088ED3F0, 0x3AF, at=Num(0x08106698)), blend(0x0894D6B4, at=Num(0x08106698))]),
    255: (0x083A054C, 5, [
        parts_at(0x083A0588, Num(0x0810681A)), sound(0x083A05E4, Num(0x08106850)),
        sprite(0x088ED4A4, 0x3DD, at=Num(0x0810685C)), blend(0x0894D6C4, at=Num(0x0810685C))]),
    256: (0x083A0634, 6, [
        parts_at(0x083A067C, Num(0x081069DE)), sound(0x083A06D8, Num(0x08106A14)),
        box(0x088F46C0, Num(0x08106A4E), at=Num(0x08106A20)), script(0x08948D00, at=Num(0x08106A20)),
        blend(0x0894D69C, at=Num(0x08106A20))]),
    304: (0x083A2A38, 4, [
        sprite(0x088F2DFC, 881), blend(0x0894D69C), script(0x0894CEC0),
        script(0x08948684, Num(0x0810E34A)), parts_at(0x083A2A68, Num(0x0810E35A)), sound(0x083A2B50, count=Num(0x0810E378))]),
    86: (0x0839B04C, 2, [
        script(0x0894848C), sound(0x0839B07C, count=Num(0x080F4534)),
        parts_at(0x0839B064, Num(0x080F45BE), at=then(Num(0x080F4570))), sound(0x0839B084, at=then(Num(0x080F4570)), count=Num(0x080F45DC))]),
    118: (0x0839C464, 2, [
        parts_at(0x0839C47C, Num(0x080F948C)), sound(0x0839C4A8, Num(0x080F94AA))]),
    140: (0x0839D0B4, 3, [
        parts_at(0x0839D0D8, Num(0x080FBFC2)), sound(0x0839D168, count=Num(0x080FC002))]),
    169: (0x0839E20C, 3, [
        parts_at(0x0839E230, Num(0x080FF22C)), sound(0x0839E274, count=Num(0x080FF24A))]),
    177: (0x0839E60C, 3, [
        parts_at(0x0839E630, Num(0x080FFFF0)), sound(0x0839E690, count=Num(0x08100012)), script(0x0894B1F0),
        sprite(0x088F06B0, 0x320, at=Num(0x08100028)), blend(0x0894DAA0, at=Num(0x08100028)),
        sound(0x0839E698, at=Num(0x08100028), count=Num(0x08100090))]),
    215: (0x0839F014, 2, [
        parts_at(0x0839F02C, Num(0x08102D06)), script(0x08949DD8), sound(0x0839F05C, count=Num(0x08102D5C))]),
    217: (0x0839F11C, 2, [
        parts_at(0x0839F134, Num(0x081030EE)), script(0x08949DD8), sound(0x0839F1A8, count=Num(0x08103132))]),
    228: (0x0839F7E4, 3, [
        parts_at(0x0839F808, Num(0x081050E6)), sound(0x0839F880, Num(0x0810511C)),
        sound(0x0839F890, at=Num(0x08105106), count=Num(0x08105138))]),
    252: (0x083A02C0, 6, [
        parts_at(0x083A0308, Num(0x08106372)), sound(0x083A0390, Num(0x081063CA)),
        box(0x088F469C, at=Num(0x081063E8)), script(0x08948C38, at=Num(0x081063E8)),
        blend(0x0894D690, at=Num(0x081063E8))]),
    271: (0x083A1254, 3, [
        sprite(0x088EF398, 0x3BF, wait='script'), blend(0x0894D90C),
        parts_at(0x083A1278, Num(0x08109100)), script(0x0894AB50, Num(0x08109120)), sound(0x083A12A4, count=Num(0x0810912E))]),
    274: (0x083A1858, 2, [
        parts_at(0x083A1870, Num(0x08109AC6)), sound(0x083A18D0, Num(0x08109B02))]),
    288: (0x083A2000, 5, [
        parts_at(0x083A203C, Num(0x0810B882)), sound(0x083A20B8, count=Num(0x0810B8AA))]),
    108: (0x0839BF2C, 6, [
        box(0x088F469C, Num(0x080F84C2)), script(0x0894A0FC),
        script(0x0894AAB0, Num(0x080F84E2), held=False), blend(0x0894D69C),
        parts_at(0x0839BF74, Num(0x080F84FC)), sound(0x0839BFE0, count=Num(0x080F851A))]),
    178: (0x0839E6D0, 3, [
        parts_at(0x0839E6F4, Num(0x08100332)), sound(0x0839E774),
        parts_at(0x0839E754, Num(0x081003FC), at=then(0)),
        sound(0x0839E784, at=then(0), count=Num(0x08100444))]),
    282: (0x0839BF2C, 6, [
        box(0x088F469C, Num(0x080F84C2)), script(0x0894A0FC),
        script(0x0894AAB0, Num(0x080F84E2), held=False), blend(0x0894D69C),
        parts_at(0x0839BF74, Num(0x080F84FC)), sound(0x0839BFE0, count=Num(0x080F851A))]),
    336: (0x083A66C8, 4, [
        box(0x088F66D4), blend(0x0894DE80), parts_at(0x083A66F8, Num(0x0811A720)),
        sound(0x083A6754, count=Num(0x0811A756))]),
}


def numbers():
    """[(Num, animation, what it is)] of TABLE."""
    out = []
    for animation, (_, _, parts) in TABLE.items():
        for p in parts:
            for key, what in (('count', 'count'), ('lift', 'lift, pixels'),
                              ('delay', 'delay, frames'),
                              ('at', 'starts after, frames')):
                value = p.get(key)
                if isinstance(value, tuple):
                    value = next((v for v in value if isinstance(v, Num)),
                                 None)
                if isinstance(value, Num):
                    out.append((value, animation,
                                '%s %s' % (p['kind'], what)))
    return out


class Timed(Spell):
    IDS = tuple(TABLE)

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        animation = self.IDS[0] if animation is None else animation
        if animation not in TABLE:
            raise ValueError('animation %d is not of this routine' % animation)
        self.sequence, self.entries, self.given = TABLE[animation]
        super().__init__(rom, x, y, palette)

    def load(self):
        self.load_sequence(self.sequence, self.entries)
        self.given = [self._numbers(p) for p in self.given]
        self.given = [dict(p, at=self._when(*p['at']))
                      if isinstance(p['at'], tuple)
                      and p['at'][0] in ('pose', 'ready')
                      else p for p in self.given]

    def _numbers(self, part):
        """The part with its numbers read from the image."""
        def read(value):
            if isinstance(value, Num):
                return value(self.rom)
            if isinstance(value, tuple):
                return tuple(map(read, value))
            return value

        return {k: read(v) for k, v in part.items()}

    def _when(self, kind, entries, animation, more=0):
        events, _ = self.pose(self.holds(entries), (ATTACKER[0](), animation))
        first, second = (events.get(_at(self.rom, '<4B',
                                        entries + 4 * i)[1], 0)
                         for i in range(2))
        return second - first if kind == 'pose' else first + more

    def _each(self, kind):
        return [p for p in self.given if p['kind'] == kind]

    def _objects(self, p):
        return [self.object_entry(p['table'] + 24 * i)
                for i in range(p['count'])]

    def _picture(self, p, cell=None):
        """(map, anchor) of a part; `cell` of a map sprite."""
        if p['kind'] == 'box':
            ax, ay = _at(self.rom, '<2B', p['place'] + 2)
            return self.screen_map(MAP), ax, ay
        return self.map_cell(p['model'], cell, p['base'], p['row'])

    def _steps(self, p):
        model = p['model']
        return self.steps(model + _at(self.rom, '<H', model + 2)[0])

    def _length(self, address, delay):
        """Frames a palette script takes."""
        _, _, own, commands = self._commands(address)
        return 1 + (own if delay is None else delay) + sum(
            length * (_at(self.rom, '<B', address + offset)[0]
                      if op in (10, 11) else 1)
            for op, _, length, offset in commands)

    def _plan(self):
        """({frame: objects}, {frame: script lines}, {frame: (map, scroll)},
        [(frame, song)], (BLDCNT, {frame: BLDALPHA}), frames)"""
        objects, lines, sounds = {}, {}, []
        ends = [0]

        def after():
            return max(objects) + 1 if objects else max(ends)

        def waits(p):
            return p['at'] == 'after' or isinstance(p['at'], tuple)

        later = [p for p in self.given if waits(p)]
        now = [p for p in self.given if not waits(p)]
        pictures = [p for p in now if p['kind'] in ('box', 'sprite')]
        alpha, control, blend_end = {}, 0, 0
        for p in self._each('blend'):
            control, values = self.blend_values(p['address'])
            alpha = {p['at'] + 1 + i: v for i, v in enumerate(values)}
            blend_end = p['at'] + len(values)
        script_end = 0
        for p in self._each('script'):
            found = self.scripts([(p['address'], p['delay'])])
            for t, more in found.items():
                lines.setdefault(p['at'] + t, []).extend(more)
            if not p['held']:
                continue
            # a script runs to the end of its last wait
            script_end = max(script_end, p['at'] + max(found),
                             p['at'] + self._length(p['address'],
                                                    p['delay']))
        # what the routine waits for before it takes the picture off
        shown = {}
        for p in pictures:
            if p['kind'] == 'sprite':
                ends_at, t = 0, p['at'] + 1
                for cell, n in self._steps(p):
                    for _ in range(n):
                        shown[t] = p, cell
                        t += 1
                off = t - 1
                if p['wait'] == 'blend':
                    off = t
                elif p['wait'] == 'script':
                    off = max(off, blend_end - 1, script_end)
                for k in range(t, off + 1):
                    shown[k] = shown[t - 1]
            else:
                off = max(blend_end, script_end)
                for k in range(p['at'] + 1, off + 1):
                    shown[k] = p, None
            ends.append(off)

        def place(p, begin):
            for t, pieces in self.objects(
                    self._objects(p), (self.x, self.y + p['lift']),
                    begin + 1).items():
                objects.setdefault(t, []).extend(pieces)

        def songs(p, begin):
            for i in range(p['count']):
                tick, _, _, song, _ = _at(self.rom, '<H2B2H',
                                          p['table'] + 8 * i)
                sounds.append((begin + tick, song))

        for p in now:
            if p['kind'] == 'particles':
                place(p, p['at'])
            elif p['kind'] == 'sound':
                songs(p, p['at'])
        if later:
            done = max(max(objects, default=0) + 1, max(ends), script_end)
            for p in later:
                if p['at'] == 'after':
                    begin = after()
                else:           # a pose first: its event and `more`
                    begin = done + (p['at'][1] if p['at'][0] == 'then'
                                    else self._when(*p['at']) + 1)
                (place if p['kind'] == 'particles' else songs)(p, begin)
        last = max(max(objects, default=0) + 1, max(lines, default=0),
                   blend_end, max(ends))
        for p in pictures:
            if p.get('hold'):
                for k in range(p['at'] + 1, last + 1):
                    shown[k] = p, None
        maps = {}
        for t, (p, cell) in shown.items():
            entries, ax, ay = self._picture(p, cell)
            maps[t] = entries, ((ax - self.x - p.get('dx', 0)) & 511,
                                (ay - self.y - p['lift']) & 511)
        return objects, lines, maps, sounds, (control, alpha), last + 1

    def sounds(self):
        return self._plan()[3]

    def frames(self):
        objects, lines, maps, sounds, (control, alpha), count = self._plan()
        colours = list(self.bg_base) + list(self.obj_base)
        flash, value, out = (0, 0, 0), 0, []
        for t in range(count):
            f = Frame()
            for first, line, change in lines.get(t, ()):
                colours[first:first + len(line)] = line
                flash = change or flash
            f.bg_palette, f.flash = colours[:256], flash
            f.obj_palette = colours[256:]
            value = alpha.get(t, value if alpha and t > min(alpha) else
                              alpha.get(min(alpha, default=0), 0))
            f.blend = control, value
            if t in maps:
                f.bg_map, f.scroll = maps[t]
            f.objects = objects.get(t, [])
            f.sounds = [s for when, s in sounds if when == t]
            out.append(f)
        return out

    def parts(self):
        out = []
        for p in self.given:
            if p['kind'] == 'box':
                entries, ax, ay = self._picture(p)
                out.append(('picture', boxed([self.map_dots(
                    (entries, ax, ay))])))
            elif p['kind'] == 'sprite':
                out.append(('picture', boxed([self.map_dots(
                    self._picture(p, k)) for k in dict.fromkeys(
                        c for c, _ in self._steps(p))])))
            elif p['kind'] == 'particles':
                for e in self._objects(p):
                    out.append(('particles %d' % len(out), boxed(
                        [self.object_dots(e, k) for k in dict.fromkeys(
                            c & 0x3F for c, _ in e['steps'])])))
        return out
