#!/usr/bin/env python3
"""Add a scene: a new event, its script and its own lines.  Nothing shipped is
replaced.

    newscene.add(builder, script_lines, texts, edits=None) -> event id

A scene that leads into a battle must end with `BATTLE`.

`script_lines` is scriptasm source; `{0}`, `{1}` .. in it become the message
numbers of `texts`.  `edits` rewrites shipped story lines in the same move, as
dialogue.plan(rom, path, 'always')['arc']: an earlier in-place edit of that
archive would be left behind.  The event goes after the last one, its script after the
last one of the generic battles' group in the cutscene archive and its lines in bank slot 40 of the dialogue
archive, a slot no event uses.  Call once per builder, before anything else
moves those three structures.

Format: docs/formats/scripts.md, "Adding a scene".
"""
import struct

from ffta.scene import cutscenes as cs
from ffta.strings import dialogue
from ffta.scene import scriptasm
from ffta.strings import textcodec as tc
from ffta.core.build import B, EVENT_COUNT, RELOCATABLE

BANK = 40                       # an alias of another bank, used by no event
# A battle run from a group of its own hangs at the first attack, so the script
# joins the group of the generic battles.
GROUP = 61
END = '@a@c@0'

# Start the battle and settle its result, as the generic battle script (61:0)
# does, without its two lines.  With a shorter ending the battle hangs at the
# first attack.
BATTLE = [
    'mission_banner 0', 'wait 20', 'event 3', 'wait 30', 'set_flag 550 0',
    'if_battle_bit0 @won', 'set_flag 544 1', 'goto @out',
    '@won:', 'select_unit 128 0', 'if_none_left @wiped', 'select_unit 254 3',
    '@judge:', 'if_no_enc22 @free', 'goto @out',
    '@free:', 'set_flag 545 1', 'set_unit_bit 128 45 1',
    '@out:', 'wait 30', 'finish 4',
    '@wiped:', 'select_unit 255 3', 'set_flag 549 1', 'goto @judge',
]


def add(builder, script_lines, texts, edits=None):
    rom = builder.src
    lines = [struct.pack('<H', dialogue.TEXT_FLAGS)
             + dialogue.encode(t if t.endswith(END) else t + END, False)
             for t in texts]
    if len(lines) >= 0xF0:
        raise ValueError('a scene holds at most 239 lines')
    source = '\n'.join(script_lines).format(*range(len(lines)))
    script = scriptasm.loads(source, scriptasm.lengths(rom))

    groups = []
    seen = {(g, s): a for g, s, a in cs.slots(rom)}
    raw = {r['addr']: r['bytes'] for r in cs.raw_scripts(rom)}
    for group in range(1, len(cs.groups(rom)) + 1):
        groups.append([raw[a] for (g, _), a in sorted(seen.items())
                       if g == group])
    index = len(groups[GROUP - 1])
    groups[GROUP - 1].append(script)
    builder.rebuild_two_level('cutscenes', groups, width=4)

    builder.rebuild_dialogue(edits, new_banks={BANK: lines})

    base, literal = RELOCATABLE['events']
    table = rom[base - B:base - B + 4 * EVENT_COUNT]
    table += bytes([GROUP, index, BANK, 0])
    builder.repoint(literal, builder.alloc(table, align=4), expect=base)
    builder.event_count = EVENT_COUNT + 1
    return EVENT_COUNT
