"""`clip 51` of a scene (routine 0x08120724): the Grimoire's cinematic.  A
book flies down the sky (ffta.scene.grimoirebook), seals of light open over
its paper (grimoireshapes), five pages follow (grimoirepages).

Frames count from the `clip` instruction; `grimoire.lead` is the loader's.
The map's layers are off while it plays: the sky stays behind.
"""
from ffta.scene import effectfiles, numbers, ppu
from ffta.scene import effectparts as parts
from ffta.scene import grimoirebook
from ffta.scene import grimoirepages
from ffta.scene import grimoireshapes

CLIPS = (51,)
# one module a part of the clip
_PARTS = (grimoirebook, grimoireshapes, grimoirepages)


class _Tools(parts.Played):
    """The spell player's palette scripts and weights on values of parts."""

    def load(self):
        pass


class Screen:
    """What one frame puts on the screen; the parts of the clip fill it."""

    def __init__(self, clip, k):
        self.clip, self.k = clip, k
        self.layers = []            # (priority, bg, colour numbers)
        self.objects = []           # OAM entries, the first in front
        self.scales = {}            # of the affine ones: ppu.objects
        self.windows = []           # (mask of pixels, bits), the first wins
        self.outside = None         # window bits outside them
        self.control, self.weights, self.light = 0, 0, 0

    def text(self, bg, priority, entries, wide, block, hofs=0, vofs=0):
        """A text layer: its map, `wide` tiles a row, over the 4bpp tiles of
        character block `block`."""
        picture = ppu.text_map(entries, wide, self.clip.chars(
            self.k, block * 0x4000, 4))
        self.layers.append((priority, bg, ppu.scrolled(picture, hofs, vofs)))

    def window(self, mask, bits, outside=0x3F):
        self.windows.append((mask, bits))
        self.outside = outside

    def blend(self, control, weights):
        self.control, self.weights = control, weights


class Clip:
    """The clip of the parts' values, `compose` draws a frame of it."""

    def __init__(self, n, found, loaded, sines, palette=None):
        self.n, self.sines = n, sines
        self.start = list(palette or [0] * 256)[:256]
        self.start += [0] * (512 - len(self.start))
        self.loads, self.scripts, self._events = [], [], None
        self.writes = []            # (frame, VRAM offset, bytes)
        self._vram = None
        self.parts = [module.Part(self, found[module.NAME],
                                  loaded[module.NAME]) for module in _PARTS]

    # ---- what the parts set up ---------------------------------------------

    def load(self, found, loaded, frame=0):
        """A loader's tiles and colours, up from `frame` on."""
        tiles, colours = loaded
        for pixels, (_, value), (_, _, size, _, dest) in zip(
                tiles, found['loads'], found['entries']):
            if size == len(pixels):     # 8bpp: the row of colours it draws by
                add = (value >> 8) * 16
                data = bytes(p and p + add for p in pixels)
            else:
                add = value & 0xFF      # 1-bit tiles name their colour
                if add and max(pixels) == 1:
                    pixels = [p and add for p in pixels]
                data = bytes(a | b << 4 for a, b in
                             zip(pixels[::2], pixels[1::2]))[:size]
            self.write(frame, dest - 0x06000000, data)
        for (_, row, bank, _, _), rows in zip(found['colouring'], colours):
            for j, line in enumerate(rows):
                at = 256 * bool(bank) + (row + j) * 16 + 1
                self.loads.append((frame, at, list(line)))

    def write(self, frame, at, data):
        self.writes.append((frame, at, bytes(data)))
        self._vram = None

    def script(self, values, start, late=()):
        """A palette script started on frame `start`; `late` the frames from
        each of which on its colours show a frame later."""
        self.scripts.append((start, values, late))
        self._events = None

    def duration(self, values):
        """Frames a palette script takes."""
        tools = _Tools({})
        tools.bg_base, tools.obj_base = [0] * 256, [0] * 256
        return max(tools.palette_frames(values), default=0)

    def weights(self, blend):
        """(BLDCNT, [BLDALPHA]) of a blend part."""
        return _Tools({}).weights(blend)

    # ---- video memory and colours -------------------------------------------

    def vram(self, k):
        """(version, the video memory on frame `k`)."""
        if self._vram is None:
            self.writes.sort(key=lambda w: w[0])
            self._vram = [0, bytearray(0x18000)]
            self._chars = {}
        done, memory = self._vram
        if done and self.writes[done - 1][0] > k:
            done, memory = 0, bytearray(0x18000)
        while done < len(self.writes) and self.writes[done][0] <= k:
            _, at, data = self.writes[done]
            memory[at:at + len(data)] = data
            done += 1
        self._vram = [done, memory]
        return done, memory

    def chars(self, k, at, bits):
        """ppu.tiles of the video memory from `at` on."""
        version, memory = self.vram(k)
        key = version, at, bits
        if key not in self._chars:
            end = 0x18000 if at >= 0x10000 else 0x10000
            self._chars[key] = ppu.tiles(memory[at:end], bits)
        return self._chars[key]

    def _colour_events(self):
        events = {}
        for frame, at, line in self.loads:
            events.setdefault(frame, []).append((at, line))
        for start, values, late in sorted(self.scripts, key=lambda s: s[0]):
            colours = self._apply(list(self.start), events, start)
            tools = _Tools({})
            tools.bg_base, tools.obj_base = colours[:256], colours[256:]
            for t, changes in tools.palette_frames(values).items():
                for first, new, _ in changes:
                    at = start + t + sum(start + t >= f for f in late)
                    events.setdefault(at, []).append((first, new))
        return events

    @staticmethod
    def _apply(colours, events, frame):
        for k in sorted(events):
            if k > frame:
                break
            for first, new in events[k]:
                colours[first:first + len(new)] = new
        return colours

    def palette(self, k):
        if self._events is None:
            self._events = self._colour_events()
            self._at = None
        if self._at is None or k < self._at[0]:
            self._at = -1, list(self.start)
        done, colours = self._at
        for t in sorted(f for f in self._events if done < f <= k):
            for first, new in self._events[t]:
                colours[first:first + len(new)] = new
        self._at = k, colours
        return colours

    # ---- drawing ------------------------------------------------------------

    def screen(self, k):
        screen = Screen(self, k)
        for part in self.parts:
            part.frame(self, k, screen)
        return screen

    def compose(self, k, background):
        """240x160 RGB bytes of frame `k` over a picture's rows."""
        screen = self.screen(k)
        palette = self.palette(k)
        layers = [(priority, bg, ppu.coloured(numbers_, palette[:256]))
                  for priority, bg, numbers_ in screen.layers]
        objs, window = ppu.objects(screen.objects,
                                   self.chars(k, 0x10000, 4), palette[256:],
                                   screen.scales)
        enable = None
        if screen.outside is not None:
            enable = ppu.np.full((160, 240), screen.outside)
            for mask, bits in reversed(screen.windows):
                enable[window if mask is None else mask] = bits
        eva, evb = screen.weights & 31, screen.weights >> 8 & 31
        return ppu.compose(ppu.under(background), layers, objs, enable,
                           screen.control, eva, evb, screen.light)


class Show:
    actors = ()
    own_light = True        # the scene's fade is not on the clip's picture
    off = 12                # frames until the map's layers are off

    def __init__(self, found, loaded, n, sines):
        self.found, self.loaded, self.n = found, loaded, n
        self.sines = sines
        self.length = n.clip[51]
        self.sounds = []
        self.were = None

    def player(self, x=120, y=96, palette=None):
        clip = Clip(self.n, self.found, self.loaded, self.sines, palette)
        return clip, range(self.length)

    def act(self, stage, units, k):
        if k == self.off:
            self.were = stage.layers, stage.blank
            stage.layers = False
            # after `leave_scene` the sky left is a layer too: black behind it
            stage.blank = stage.blank or stage.flat_sky is not None
        if k >= self.length and self.were:
            stage.layers, stage.blank = self.were


def of(data, n):
    found, loaded = {}, {}
    for module in _PARTS:
        values = effectfiles.load(data, module.NAME)
        if not values:
            return None
        found[module.NAME] = values
        loaded[module.NAME] = parts.spell_data(data, values)
    return Show(found, loaded, numbers.of(data), data.sines())
