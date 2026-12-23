"""`clip 32` of a scene (effect 392, routine 0x0811DBCC): a light comes down
on the place of the clip's record with sparks, bursts, and both units of the
record are there.

Frames count from the `clip` instruction; `arrival.lead` is the loader's.
"""
from ffta.gfx.spell import Frame, _ramp
from ffta.scene import effectfiles, numbers
from ffta.scene import effectparts as parts

NAME = 'arrival'
CLIPS = (32,)
FALLING, BURST = 0x5000, 0x5800         # VRAM offsets of the two maps
_RISE, _STAR = 0x0850341C, 0x0850804C  # object resources

PARTS = (
    parts.cue(32),
    parts.entries(0x083A711C + 12, 4),
    parts.loads(0x083A70EC, 4),
    parts.colouring(0x083A70CC, 3),
    parts.layout('layout', 0x083A710C),
    parts.head('head', 0x088F668C),
    parts.Grid('map', 0x088F668C, 'the light that comes down'),
    parts.layout('layout_burst', 0x083A7114),
    parts.head('head_burst', 0x088F46F0),
    parts.Grid('map_burst', 0x088F46F0, 'the burst, a quarter of it'),
    parts.particles('sparks', 0x083A7170, 6),
    parts.Cells('pictures', _RISE, range(1, 34), 'the pieces of the sparks\' '
                'pictures'),
    parts.Steps('steps', _RISE, (1, 2, 3, 4, 5), 'picture and frames of each '
                'step of the sparks'),
    parts.particles('star', 0x083A7200, 1),
    parts.Cells('star_pictures', _STAR, (0, 1), 'the pieces of the star\'s '
                'pictures'),
    parts.Steps('star_steps', _STAR, (0,), 'picture and frames of each step '
                'of the star'),
    parts.Script('script', 0x0894CB14, 'the burst\'s colours over time'),
    parts.Blend('blend', 0x0894DDD0, 'the weights of the light coming down'),
    parts.Blend('blend_burst', 0x0894D690, 'the burst\'s weights'),
    parts.songs(0x083A7218, 1),
)


class Light(parts.Played):
    """The clip on the unit at (x, y) of the screen."""

    def __init__(self, found, loaded, n, x=120, y=96, palette=None):
        self.loaded_data, self.n = loaded, n
        super().__init__(found, x, y, palette)

    def load(self):
        tiles, colours = self.loaded_data
        self.load_tiles(tiles)
        self.load_colours(colours)
        for offset, tail in ((FALLING, ''), (BURST, '_burst')):
            (base, row), = self.found['layout' + tail]
            self.layer(offset, self.found['map' + tail],
                       self.found['head' + tail][0], base, row)
        self.use_cells(_RISE, self.found['pictures'])
        self.use_cells(_STAR, self.found['star_pictures'])

    def frames(self):
        n, found = self.n, self.found
        lead = n.arrival_lead
        # it comes down from `drop` above, the game's ramp from the next frame
        fall = [-n.arrival_drop] + _ramp(-n.arrival_drop, 0, n.arrival_fall)
        control, weights = self.weights(found['blend'])
        sparks = self.particle_frames(_RISE, found['sparks'], found['steps'],
                                      (self.x, self.y), lead)
        burst = lead + max(len(weights), len(fall),
                           max(sparks, default=lead) - lead + 1) + 1
        burst_control, burst_weights = self.weights(found['blend_burst'])
        colours_at = self.palette_frames(found['script'])
        star = self.particle_frames(_STAR, found['star'], found['star_steps'],
                                    (self.x, self.y), burst)
        end = max(burst + max(colours_at, default=0),
                  max(star, default=0), burst + n.arrival_wait) + 1
        down, out_map = self.screen_map(FALLING), self.screen_map(BURST)
        head, head_burst = found['head'][0], found['head_burst'][0]
        colours, out = list(self.bg_base), []
        for k in range(end):
            f = Frame()
            for first, new, _ in colours_at.get(k - burst, ()):
                colours[first:first + len(new)] = new
            f.bg_palette = list(colours)
            f.obj_palette = list(self.obj_base)
            if lead <= k < burst:
                i = min(k - lead, len(fall) - 1)
                f.bg_map = down
                f.scroll = (head[2] - self.x, head[3] - (self.y + fall[i]))
                f.blend = (control, weights[min(k - lead, len(weights) - 1)])
            elif k >= burst:
                f.bg_map = out_map
                f.scroll = (head_burst[2] - self.x,
                            head_burst[3] - (self.y - n.arrival_burst))
                f.blend = (burst_control, burst_weights[
                    min(k - burst, len(burst_weights) - 1)])
            f.objects = star.get(k, []) + sparks.get(k, [])
            out.append(f)
        self.burst = burst
        return out


class Show:
    def __init__(self, found, loaded, n):
        self.found, self.loaded, self.n = found, loaded, n
        (_, first, second, _), = found['cue']
        self.actors = (first, second)
        light, frames = self.player()
        self.burst, self.length = light.burst, len(frames) + 1
        self.sounds = [(n.arrival_lead + tick, song)
                       for tick, song in found['sounds']]

    def player(self, x=120, y=96, palette=None):
        light = Light(self.found, self.loaded, self.n, x, y,
                      palette or [0] * 256)
        return light, light.frames()

    def act(self, stage, units, k):
        if k == self.burst + self.n.arrival_wait:
            for unit in units:
                unit.hidden = False


def of(data, n):
    found = effectfiles.load(data, NAME)
    return found and Show(found, parts.spell_data(data, found),
                          numbers.of(data))
