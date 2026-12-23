"""Judge and Judge Sword (animations 14, 334, 338; routine 0x080E5978): a
picture on a rotated background grows over the target as three particle
objects come down, turns into one on BG3, which lifts a little and drops onto
it with them; then the screen flashes and more objects burst out.

The target's reaction is not drawn.  The answer to "is the target shown"
(0x080DD580) is the captured unit's, yes.
"""
from ffta.gfx.spell import Frame, Spell, _at, _ramp, bg_affine, boxed
from ffta.gfx.spells.numbers import Num, Own

JUDGE = 14
ANIMATIONS = (14, 334, 338)
SEQUENCE, ENTRIES = 0x083970F0, 8
GROWN, PICTURE = 0x5800, 0x5000     # the VRAM of the two maps
ANCHORS = 0x088F5514, 0x088F54E0    # u8 wide, high, anchor x, anchor y
SCALES = 0x083971C8                 # s16 BgAffineSet scale of each frame
FALLING = 0x08397150                # three particle objects
BURSTS = 0x08397198, 0x083971B0     # every Judge's, then the Sword's
BLEND = 0x0894D8A8
SCRIPTS = 0x08949820, 0x08949808, 0x08949F18
SOUNDS = 0x08397218, 0x08397230     # three sounds each
STEPS = 20                          # scales the table holds


class Judge(Spell):
    WAIT = Num(0x080E5AAC)          # frames before the picture
    RISE = Num(0x080E5C54, 0x080E5C7A, 0x080E5D58, taken=True,
               what='pixels up')
    RISE_TIME = Num(0x080E5C5A, 0x080E5C80, what='frames up')
    DROP = Num(0x080E5D34, what='objects, pixels down')
    LAND = Num(0x080E5D5E, what='picture, pixels down')
    DROP_TIME = Num(0x080E5D3A, 0x080E5D64, what='frames down')
    # the task's steps, seen in mGBA
    LIFT_LAG = Own('lag.judge_lift', 1, '14, 334, 338: frames from the '
                   'picture\'s turn to its lift')
    FLASH_LEAD = Own('lead.judge_flash', 1, '14, 334, 338: frames the flash '
                     'comes before the landing')

    def __init__(self, rom, animation=None, x=120, y=96, palette=None):
        animation = JUDGE if animation is None else animation
        if animation not in ANIMATIONS:
            raise ValueError('animation %d is not of this routine' % animation)
        self.sword = animation != JUDGE
        super().__init__(rom, x, y, palette)

    def load(self):
        self.load_sequence(SEQUENCE, ENTRIES)

    def _entries(self, table, count):
        return [self.object_entry(table + 24 * i) for i in range(count)]

    def _particles(self):
        out = self._entries(FALLING, 3) + self._entries(BURSTS[0], 1)
        return out + self._entries(BURSTS[1], 1) if self.sword else out

    def sounds(self):
        table = SOUNDS[self.sword]
        return [(1 + t, song) for i in range(3)
                for t, song in self.song_events(table + 8 * i)]

    def _anchor(self, i):
        return _at(self.rom, '<4B', ANCHORS[i])[2:]

    def _grown(self, k):
        scale = _at(self.rom, '<h', SCALES + 2 * k)[0]
        return bg_affine(self._anchor(0), (self.x, self.y), (scale, scale), 0)

    def _script(self, i, at):
        """The frames of script `i` started at frame `at`."""
        return {at + t: line
                for t, line in self.scripts([(SCRIPTS[i], None)]).items()}

    def frames(self):
        grow = self._script(0, self.WAIT)
        shown = max(grow)               # the last frame of BG2
        white = 6 * 16          # row 6 is filled white as it starts
        base = self.bg_base     # so the picture's script fades from it
        self.bg_base = base[:white] + [0x7FFF] * 16 + base[white + 16:]
        turn = self._script(1, shown)
        self.bg_base = base
        fall = max(turn) + 1
        # how far down the picture and the objects are at each frame
        rise = _ramp(0, -self.RISE, self.RISE_TIME)
        down = self.DROP - self.RISE    # where the objects and the picture
        low = self.LAND                 # end, from where they were
        move = [(v, v) for v in rise] + list(zip(
            _ramp(-self.RISE, down, self.DROP_TIME),
            _ramp(-self.RISE, low, self.DROP_TIME)))
        lift = fall + self.LIFT_LAG
        drop = {lift + i: pair for i, pair in enumerate(move)}
        at = lift + len(move)
        landed = at - 1
        flash = self._script(2, landed - self.FLASH_LEAD)
        burst = landed + shown - self.WAIT      # the count of the growth
        falling = self.objects(self._entries(FALLING, 3))
        particles = {}
        for t, pieces in falling.items():
            dy = drop.get(t, (down, low) if t > landed else (0, 0))[0]
            particles[t] = [((a0 & 0xFF00) | (a0 + dy) & 0xFF, a1, a2)
                            for a0, a1, a2 in pieces]
        for t, pieces in self.objects(self._entries(BURSTS[0], 1),
                                      begin=burst).items():
            particles.setdefault(t, []).extend(pieces)
        if self.sword:          # in front of the others (0x080D620C)
            for t, pieces in self.objects(self._entries(BURSTS[1], 1),
                                          begin=burst).items():
                particles[t] = pieces + particles.get(t, [])
        control, alpha = self.blend_values(BLEND)
        end = max(max(particles) + 1, len(alpha))       # then BG3 goes off
        scripts = {}
        for part in (grow, turn, flash):
            for t, lines in part.items():
                scripts.setdefault(t, []).extend(lines)
        sounds = self.sounds()
        grown, picture = self.affine_screen(GROWN), self.screen_map(PICTURE)
        ax, ay = self._anchor(1)
        bg, flashed, out = list(self.bg_base), (0, 0, 0), []
        for t in range(max(end, max(flash)) + 2):
            f = Frame()
            if t == 1:          # CpuFill16, 0x080E5A70
                bg[white:white + 16] = [0x7FFF] * 16
            for first, colours, add in scripts.get(t, ()):
                bg[first:first + len(colours)] = colours
                flashed = add or flashed
            f.bg_palette, f.flash = list(bg), flashed
            f.obj_palette = list(self.obj_base)
            f.blend = control, alpha[min(max(t - 1, 0), len(alpha) - 1)]
            if self.WAIT < t <= shown:
                f.affine = grown, self._grown(
                    min(t - self.WAIT - 1, STEPS - 1))
            elif shown < t <= end:
                f.bg_map, f.layer = picture, 3
                dy = drop.get(t, (down, low) if t > landed else (0, 0))[1]
                f.scroll = (ax - self.x) & 511, (ay - self.y - dy) & 511
            f.objects = particles.get(t, [])
            f.sounds = [s for when, s in sounds if when == t]
            out.append(f)
        return out

    def parts(self):
        image = self.affine_map(self.affine_screen(GROWN))
        ax, ay = self._anchor(0)
        dots = {(x - ax, y - ay): self.bg_base[c]
                for y, row in enumerate(image)
                for x, c in enumerate(row) if c}
        bx, by = self._anchor(1)
        return [('grown', boxed([dots])),
                ('falling', boxed([self.map_dots(
                    (self.screen_map(PICTURE), bx, by))]))] + [
            ('particles %d' % (i + 1), boxed(
                [self.object_dots(e, k)
                 for k in dict.fromkeys(c & 0x3F for c, _ in e['steps'])]))
            for i, e in enumerate(self._particles())]
