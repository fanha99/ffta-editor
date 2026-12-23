"""`clip 50` (0x0811EA68): a unit uses a Potion on itself.

The casting task (0x080E2398) with casting effect 12 starts its child
0x080E174C: the unit takes its casting pose, and at the pose's event the item's
icon stands over its head; `item.wait` frames on, particles burst from the
unit and the icon goes `item.after` later.  Then the Potion's own effect
(animation 247, ffta.gfx.spells.potion) plays.  The frames before the pose and
between the two effects are measured (scene/numbers.tsv).

What only this effect reads is in scene/effects/use_item/; the particles'
tiles and colours are loader blocks of spells/, the icon is icons/items/.
"""
from ffta.core.build import B
from ffta.gfx import icons
from ffta.gfx.screens_gba import read_indexed
from ffta.gfx.spell import Frame, Spell
from ffta.gfx.spells import assets, potion
from ffta.scene import effectfiles
from ffta.scene.effectfiles import Table

CLIPS = (50,)
NAME = 'use_item'
ITEM = 362                      # the item the routine shows: a Potion
POTION = 247                    # the animation that follows
TILES_BLOCK = 0x08922FB8        # loader blocks, spells/ exports them
COLOUR_BLOCK, COLOUR_ROW = 0x088E9C60, 1
OBJ_COLOUR = 97                 # where they go: object row 6
ENTRY, LOADER = 0x083959D4, 0x083957E0

PARTS = (
    Table('loader', LOADER,
          (('kind', 'B'), ('_a', 'B'), ('size', 'H'), ('_source', 'I'),
           ('vram', 'I')), 1, 'the particles\' tiles: bytes and where'),
    Table('particle', ENTRY,
          (('object', 'I'), ('sequence', 'H'), ('_a', 'H'), ('x', 'h'),
           ('y', 'h'), ('_b', 'H'), ('tile', 'H'), ('palette', 'B'),
           ('_c', 'B'), ('mode', 'H'), ('priority', 'B'), ('_d', 'B'),
           ('start', 'H')), 1, 'the particle object'),
    Table('object', 0x085031D0, (('flags', 'H'), ('sequences_at', 'H')), 1,
          'its cells and sequences: where the sequences are'),
    Table('cells_at', 0x085031D4, (('offset', 'H'),), 7,
          'where each cell is, from here'),
    Table('cells', 0x085031E2,
          (('pieces', 'H'), ('attr0', 'H'), ('attr1', 'H'), ('tile', 'H')), 7,
          'a cell of one hardware object'),
    Table('sequence_at', 0x085032A4, (('offset', 'H'),), 1,
          'where the sequence is, from here'),
    Table('step_count', 0x085032A8, (('steps', 'H'),), 1,
          'steps of the sequence'),
    Table('steps', 0x085032AA, (('cell', 'B'), ('frames', 'B')), 10,
          'the sequence'),
    Table('shown_sound', 0x08395B8C,
          (('frame', 'H'), ('_a', 'H'), ('song', 'H'), ('_b', 'H')), 1,
          'the sound of the icon'),
    Table('burst_sound', 0x08395B3C,
          (('frame', 'H'), ('_a', 'H'), ('song', 'H'), ('_b', 'H')), 1,
          'the sound of the particles'),
)


class _Image:
    """What Table.put writes into."""

    def __init__(self, rom):
        self.src = self.buf = bytearray(rom)

    def write(self, address, data):
        self.buf[address - B:address - B + len(data)] = data


class Particles(Spell):
    def __init__(self, rom, tiles, vram, colours):
        self._tiles, self._vram, self._colours = tiles, vram, colours
        super().__init__(rom)

    def load(self):
        at = self._vram[2] - 0x06000000
        data = assets.pack_pixels(self._tiles, 4)[:self._vram[1]]
        self.vram[at:at + len(data)] = data
        self.loaded.append((at, len(data)))
        self.obj_base[OBJ_COLOUR:OBJ_COLOUR + len(self._colours)] \
            = self._colours

    def burst(self, x, y):
        """{frame from the burst: [(attr0, attr1, attr2)]} at (x, y)."""
        return self.objects([self.object_entry(ENTRY)], (x, y), 0)

    def frame(self, objects):
        f = Frame()
        f.bg_palette, f.obj_palette = list(self.bg_base), list(self.obj_base)
        f.objects = objects
        return f


def _icon(data):
    """(16 rows of colour numbers, [(r, g, b)]) of the item's icon."""
    if hasattr(data, 'files'):
        return read_indexed(data.files.find('icons/items/%03d.png' % ITEM))
    bank, rows = icons.load(data.rom, icons.ICONS, icons.NIBBLES)[ITEM]
    return rows, icons.banks(data.rom)


class Use:
    """Everything `clip 50` draws, but the units."""

    def __init__(self, data, found):
        image = _Image(data.effect_image())
        for part in PARTS:
            part.put(image, found[part.name])
        self.rom = bytes(image.buf)
        vram = found['loader'][0]
        self.particles = Particles(
            self.rom, effectfiles.spell_tiles(data, TILES_BLOCK), vram,
            effectfiles.spell_colours(data, COLOUR_BLOCK)[COLOUR_ROW])
        rows, palette = _icon(data)
        self.icon = [(x, y, palette[p]) for y, row in enumerate(rows)
                     for x, p in enumerate(row) if p]
        self.sounds = [found[n][0] for n in ('shown_sound', 'burst_sound')]
        self.burst_frames = max(self.particles.burst(120, 96)) + 1

    def potion(self, x, y, palette):
        return potion.Potion(self.rom, POTION, x, y, palette)

    def potion_frames(self):
        made = self.potion(120, 96, [0] * 256)
        return len(made.frames()), [(t, s) for t, s in made.sounds()]


class Timeline:
    """What happens how many frames after the instruction, for a pose whose
    event is `ready` frames in."""

    def __init__(self, made, ready, n):
        self.ready, self.pose = ready, n.item_lead
        # its task sees the pose's event two frames on
        self.shown = self.pose + ready + 2
        self.burst = self.shown + n.item_wait
        self.gone = self.burst + n.item_after
        end = max(self.burst + made.burst_frames,
                  self.shown + n.item_hold)
        self.potion = end + n.item_gap
        frames, potion_sounds = made.potion_frames()
        self.length = self.potion + frames
        # Table rows: (frame, song), the padding left out
        self.sounds = [(start + tick, song) for start, (tick, song)
                       in zip((self.shown, self.burst), made.sounds)] \
            + [(self.potion + t, song) for t, song in potion_sounds]


def item_shown(times, k):
    """Whether the icon stands on frame `k`: from the burst it blinks."""
    return times.shown <= k < times.gone \
        and (k < times.burst or (k - times.burst) & 1 == 1)


def of(data):
    """The Use of a scene's data, None when the export or its play image
    lacks what it needs."""
    def make():
        found = effectfiles.load(data, NAME, PARTS)
        if found is None or data.effect_image() is None:
            return None
        return Use(data, found)
    return data._once('use effect', make)
