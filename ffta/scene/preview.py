#!/usr/bin/env python3
"""A ROM image whose New Game plays one scene, to look at it without playing
up to it.

    python -m ffta.scene.preview EVENT out.gba [--rom ROM]

The directory entry of event 1, which New Game plays, is pointed at the
scene.  A scene from the middle of a story takes the battle, the map and its
units as they stand, so lines that set them up are put before its script.
They are an approximation: units stand where the encounter starts them and
story flags are not set.

Format: docs/formats/scripts.md, "Playing one scene".
"""
import struct
import sys

from ffta.battle import actors
from ffta.core.build import B
from ffta.core.rompath import take_rom
from ffta.scene import cutscenes as cs
from ffta.scene import scriptasm

OPENING = 1
ENTRIES, ENTRY, ENTRY_COUNT = 0x08563A70, 12, 256
ROM_BYTES = 0x1000000
LONGEST = 0x8000                # a script's position is a signed 16-bit number


def entry_of(image, event):
    """(group, script, bank) of an event."""
    at = cs.events_base(image) - B + event * 4
    group, script, bank, zero = image[at:at + 4]
    if event < 1 or group < 1 or zero:
        raise ValueError('there is no event %d' % event)
    return group, script, bank


def battle_events(image):
    """The events the battle table names with an encounter."""
    out = set()
    for i in range(ENTRY_COUNT):
        _, event, encounter = struct.unpack_from(
            '<BBH', image, ENTRIES - B + i * ENTRY)
        if event and encounter:
            out.add(event)
    return out


def battle_for(data, event):
    """The event whose battle the scene belongs to: its own, else the nearest
    one before it in its group, else after it, else the opening's."""
    group, script, _ = data.entry(event)
    near = []
    for other in data.battle_events():
        try:
            g, s, _ = data.entry(other)
        except (ValueError, IndexError):
            continue
        if g == group:
            near.append(((s > script, abs(s - script), other != event), other))
    return min(near)[1] if near else OPENING


def script_bytes(image, address):
    """A script from `address` to the next thing the archive points at."""
    base = cs.archive_base(image)
    stops = [a for _, _, a in cs.slots(image, base)] + cs.groups(image, base)
    end = min((a for a in stops if a > address), default=address + LONGEST)
    return image[address - B:min(end, address + LONGEST) - B]


# the first of these a script runs says whether it loads its own map
NEEDS_MAP = ('message', 'camera', 'camera_on', 'place', 'place5',
             'leave_scene', 'setmap')
CLAN = (2, 8, 9, 10)       # actor ids of members of the player's clan


def clan_places(data, battle, code):
    """`place` lines for the clan members the script names that the battle's
    encounter has no unit for, because the player deploys them: one each on
    the deployment tiles."""
    lengths = data.lens
    first = {}          # clan member -> the first opcode that names it
    at = 0
    while at < len(code) and code[at] < len(lengths) and lengths[code[at]]:
        op, args = code[at], code[at + 1:at + lengths[code[at]]]
        for k in actors.ACTOR_OPERANDS.get(op, ()):
            if k < len(args) and args[k] in CLAN:
                first.setdefault(args[k], op)
        at += lengths[op]
    for _, event, encounter in data.battle_entries():
        if event != battle:
            continue
        found = data.encounter(encounter)
        here = {u[0] for u in found['units']} - set(actors.GENERIC)
        missing = [u for u, op in first.items()
                   if u not in here and op not in actors.PUTS]
        return ['place %d %d/%d 0 0/2 0' % (u, x, y)
                for u, (x, y) in zip(missing, found['deploy'])]
    return []


def setup(data, event, code):
    """The source lines to put before `code`.  `data` is a romdata.RomData or
    an assetdata.AssetData."""
    lines = scriptasm.dumps(code, data.lens).split('\n')
    words = [x.split()[1:] for x in lines if not x.startswith('@')]
    words = [w for w in words if w]
    out = ['set_flag 1408 1', 'set_flag 2 1']
    own = [int(w[1], 0) for w in words if w[0] == 'set_battle']
    battle = own[0] if own else battle_for(data, event)
    if not own:
        out.append('set_battle %d' % battle)
    first = next((w[0] for w in words if w[0] in NEEDS_MAP), None)
    fades_in = any(w[:2] == ['brightness', '19'] for w in words)
    if first != 'setmap':
        out += ['setmap scene', 'maptype 1', 'load_units']
        out += clan_places(data, battle, code)
        out.append('brightness 19 60 100')
    elif not fades_in:
        out.append('brightness 19 60 100')
    return out


def image_of(image, event):
    """A copy of `image` in which New Game plays `event`."""
    group, script, bank = entry_of(image, event)
    base = cs.archive_base(image)
    table = cs.groups(image, base)[group - 1]
    slot = table - B + script * 4
    address = table + struct.unpack_from('<I', image, slot)[0]
    code = script_bytes(image, address)
    from ffta.scene import romdata          # it imports this module
    before = setup(romdata.RomData(image), event, code)
    body = scriptasm.loads('\n'.join(before), scriptasm.lengths(image)) + code

    out = bytearray(image)
    out += b'\xFF' * (max(ROM_BYTES, len(out) + 3 & ~3) - len(out))
    struct.pack_into('<I', out, slot, B + len(out) - table)
    out += body
    at = cs.events_base(image) - B + OPENING * 4
    out[at:at + 4] = bytes([group, script, bank, 0])
    return bytes(out)


def workspace_scene(ws, scene):
    """Build a workspace; (the image, the event number) of one of its scenes:
    an event number, or the name of a new scene."""
    b, _, _ = ws.build()
    if isinstance(scene, str):
        new = getattr(b, 'scenes', {})
        if scene not in new:
            raise ValueError('the build has no scene called %r' % scene)
        scene = new[scene]
    return b.result(), scene


def workspace_scene_data(ws, scene):
    """(what our player reads, the event number) of a scene of a workspace as
    its files are now, without a build: an event number, or the name of a new
    scene."""
    from ffta.scene import wsdata           # it imports romdata, which imports this
    data = wsdata.WsData(ws)
    if isinstance(scene, str):
        if scene not in data.scenes:
            raise ValueError('there is no new scene called %r' % scene)
        scene = data.scenes[scene]
    return data, scene


def workspace_image(ws, scene):
    """The image that plays a scene of a workspace from New Game."""
    return image_of(*workspace_scene(ws, scene))


def main(argv):
    rom_path, argv = take_rom(argv)
    if len(argv) != 2:
        print(__doc__)
        return 2
    with open(rom_path, 'rb') as f:
        rom = f.read()
    with open(argv[1], 'wb') as f:
        f.write(image_of(rom, int(argv[0])))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
