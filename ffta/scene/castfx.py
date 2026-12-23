"""`clip 47` of a scene: a unit casts Stop on the other side (effect 409,
func_0811E934).  The routine runs the casting effect (0x080E2398, option
0x503) on the caster and then Stop (0x080E9920) on every target; both are the
spell player's (ffta.gfx.spells.casting, .stop).  Frames count from the `clip`
instruction.

The casting starts CAST frames on (the loader; its first frame is the first of
the caster's animation 15, which stands `HOLD` frames at its first event) and
Stop STOP frames on.  Stop plays its child at the first target after its 150
frames and at each further one NEXT frames after the last.

Not ported: the unit effect the child puts on its target (0x080DBB14).

    Cast(rom, caster, targets, ready, palette)     caster, targets: (x, y) of
                        the screen; ready: the pose's first event; palette:
                        the map's 256 colours as they are now
"""
from ffta.gfx.spell import Frame, _at
from ffta.gfx.spells.casting import Casting
from ffta.gfx.spells.stop import Stop

CUES = 0x083A8194           # 4 bytes a `clip`: kind, actors
CLIPS = (47,)
ANIMATION = 15              # the game's action 0x3C, 4 each
HOLD = Casting.HOLD
NEXT = 50                   # frames from one target to the next, in the code
# effect 409 loads the second of Stop's sequences, that of animation 313: three
# rings for the one
STOP_OF = 313
# frames from the instruction to the casting's first frame and to Stop's: the
# loaders take frames of their own; seen on event 227
CAST, STOP = 14, 124


def caster_of(rom):
    """The actor the game's table names."""
    return _at(rom, '<2B', CUES + 4 * (CLIPS[0] - 1))[1]


class Cast:
    def __init__(self, rom, caster, targets, ready, palette):
        cast = Casting(rom, x=caster[0], y=caster[1], palette=palette,
                       caster=(0, 0), ready=ready)
        # the rings stay at the screen's middle (0x080E9920); the child is at
        # its target
        stop = Stop(rom, STOP_OF, palette=palette)
        self.frames = {CAST + t: (cast, f)
                       for t, f in enumerate(cast.frames())}
        frames = stop.frames()
        for f in frames:
            f.objects = []
        for i, target in enumerate(targets):
            entries = stop._particles()
            for e in entries:
                e['start'] += NEXT * i
            objects = stop.objects(entries, target)
            while len(frames) <= max(objects):
                after = Frame()
                after.bg_palette = list(stop.bg_base)
                after.obj_palette = frames[-1].obj_palette
                frames.append(after)
            for t, found in objects.items():
                frames[t].objects = frames[t].objects + found
        # BG2 is not switched off before the last child has begun: the rings
        # stay, faint, where the spell player ends with one target
        last = max(t for t, f in enumerate(frames) if f.bg_map)
        for t in range(last + 1, stop.CALL + NEXT * (len(targets) - 1) + 2):
            while len(frames) <= t:
                after = Frame()
                after.bg_palette = list(stop.bg_base)
                after.obj_palette = frames[-1].obj_palette
                frames.append(after)
            f, held = frames[t], frames[last]
            f.bg_map, f.scroll, f.blend = held.bg_map, held.scroll, held.blend
            f.bg_palette = f.bg_palette[:96] + held.bg_palette[96:]
        self.frames.update((STOP + t, (stop, f)) for t, f in enumerate(frames))

    def compose(self, k, background):
        """The screen `k` frames after the instruction over `background`, rows
        of (r, g, b), as 240x160 RGB bytes; None when nothing is shown."""
        found = self.frames.get(k)
        return found and found[0].compose(found[1], background)


def sounds(rom, ready, targets):
    """[(frame, song id)] from the instruction on."""
    cast = Casting(rom, caster=(0, 0), ready=ready)
    stop = Stop(rom, STOP_OF)
    own = stop.sounds()         # Stop's, then its child's after CALL frames
    out = [(CAST + t, s) for t, s in cast.sounds()]
    out += [(STOP + t, s) for t, s in own if t < stop.CALL]
    out += [(STOP + NEXT * i + t, s)
            for i in range(targets) for t, s in own if t >= stop.CALL]
    return out


def of(data):
    """The image a Cast reads, None when the play image lacks it (an export
    made before it)."""
    def make():
        rom = data.effect_image()
        at = CUES + 4 * (CLIPS[0] - 1) - 0x08000000
        if rom is None or rom[at:at + 4] == b'\xff' * 4:
            return None
        return rom
    return data._once('cast effect', make)


def record(rom):
    """Read all this reads, for ffta.playdata."""
    caster_of(rom)
    Cast(rom, (120, 96), [(120, 96), (100, 90)], 15, [0] * 256)
    sounds(rom, 15, 1)
