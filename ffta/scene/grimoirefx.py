"""`clip 51` of a scene (routine 0x08120724): the Grimoire's cinematic.  A
book flies down the sky (ffta.scene.grimoirebook).

Frames count from the `clip` instruction; `grimoire.lead` is the loader's.
The map's layers are off while it plays: the sky stays behind.
"""
from ffta.scene import effectfiles, numbers, ppu
from ffta.scene import effectparts as parts
from ffta.scene import grimoirebook

CLIPS = (51,)
_PARTS = (grimoirebook,)            # one module a part of the clip


class _Tools(parts.Played):
    """The spell player's palette scripts and weights on values of parts."""

    def load(self):
        pass


class Screen:
    """What one frame puts on the screen; the parts of the clip fill it."""

    def __init__(self):
        self.backgrounds = []       # (bg, priority, map, wide, chars, scroll)
        self.objects = []           # OAM entries, the first in front
        self.windows = []           # ((left, right, top, bottom), bits)
        self.outside = None         # window bits outside them
        self.control, self.weights, self.light = 0, 0, 0
        self.vram = None

    def text(self, bg, priority, entries, wide, chars, hofs, vofs):
        """A text layer: its map, `wide` tiles a row, over the tiles of
        character block `chars`."""
        self.backgrounds.append((bg, priority, entries, wide, chars,
                                 (hofs, vofs)))

    def window(self, left, right, top, bottom, bits, outside):
        self.windows.append(((left, right, top, bottom), bits))
        self.outside = outside

    def blend(self, control, weights):
        self.control, self.weights = control, weights


class Clip:
    """The clip of the parts' values, `compose` draws a frame of it."""

    def __init__(self, n, found, loaded, palette=None):
        self.n = n
        self.start = list(palette or [0] * 256)[:256]
        self.start += [0] * (512 - len(self.start))
        self.loads, self.scripts, self._events = [], [], None
        self.vrams = {}
        self.parts = [module.Book(self, found[module.NAME],
                                  loaded[module.NAME]) for module in _PARTS]

    # ---- what the parts set up ---------------------------------------------

    def load(self, found, loaded, frame=0):
        """A loader's tiles (into the VRAM of this part) and colours."""
        tiles, colours = loaded
        vram = bytearray(0x18000)
        for pixels, (_, _, size, _, dest) in zip(tiles, found['entries']):
            data = bytes(a | b << 4 for a, b in
                         zip(pixels[::2], pixels[1::2]))[:size]
            at = dest - 0x06000000
            vram[at:at + len(data)] = data
        for (_, row, bank, _, _), rows in zip(found['colouring'], colours):
            for j, line in enumerate(rows):
                at = 256 * bool(bank) + (row + j) * 16 + 1
                self.loads.append((frame, at, list(line)))
        self.vrams[len(self.vrams)] = vram
        return vram

    def script(self, values, start):
        """A palette script started on frame `start`."""
        self.scripts.append((start, values))
        self._events = None

    def weights(self, blend):
        """(BLDCNT, [BLDALPHA]) of a blend part."""
        return _Tools({}).weights(blend)

    # ---- the colours --------------------------------------------------------

    def _colour_events(self):
        events = {}
        for frame, at, line in self.loads:
            events.setdefault(frame, []).append((at, line))
        for start, values in sorted(self.scripts, key=lambda s: s[0]):
            colours = self._apply(list(self.start), events, start)
            tools = _Tools({})
            tools.bg_base, tools.obj_base = colours[:256], colours[256:]
            for t, changes in tools.palette_frames(values).items():
                for first, new, _ in changes:
                    events.setdefault(start + t, []).append((first, new))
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
        screen = Screen()
        for vram, part in zip(self.vrams.values(), self.parts):
            screen.vram = vram
            part.frame(self, k, screen)
        return screen

    def compose(self, k, background):
        """240x160 RGB bytes of frame `k` over a picture's rows."""
        screen = self.screen(k)
        behind = ppu.under(background)
        if screen.vram is None:
            screen.vram = next(iter(self.vrams.values()))
        palette = self.palette(k)
        layers = []
        for bg, priority, entries, wide, chars, scroll in screen.backgrounds:
            tiles = ppu.tiles(screen.vram[chars * 0x4000:0x10000], 4)
            picture = ppu.text_map(entries, wide, tiles)
            numbers_ = ppu.scrolled(picture, *scroll)
            layers.append((priority, bg, ppu.coloured(numbers_, palette[:256])))
        objs, window = ppu.objects(
            screen.objects, ppu.tiles(screen.vram[0x10000:], 4),
            palette[256:])
        enable = None
        if screen.outside is not None:
            enable = ppu.np.full((160, 240), screen.outside)
            for box, bits in reversed(screen.windows):
                enable[ppu.inside(*box)] = bits
        eva, evb = screen.weights & 31, screen.weights >> 8 & 31
        return ppu.compose(behind, layers, objs, enable, screen.control, eva,
                           evb, screen.light)


class Show:
    actors = ()
    own_light = True        # the scene's fade is not on the clip's picture
    off = 12                # frames until the map's layers are off

    def __init__(self, found, loaded, n):
        self.found, self.loaded, self.n = found, loaded, n
        self.length = n.clip[51]
        self.sounds = []
        self.were = None

    def player(self, x=120, y=96, palette=None):
        clip = Clip(self.n, self.found, self.loaded, palette)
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
    return Show(found, loaded, numbers.of(data))
