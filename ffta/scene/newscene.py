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
    return add_all(builder, [(script_lines, texts)], edits)[0]


def encode(scenes, lens):
    """[(script_lines, texts)] -> (the bytes of every message, in the order
    of their numbers in bank BANK; the bytes of every script)."""
    lines, scripts = [], []
    for script_lines, texts in scenes:
        first = len(lines)
        lines += [dialogue.encode(t if t.endswith(END) else t + END, False)
                  for t in texts]
        source = '\n'.join(script_lines).format(*range(first, len(lines)))
        scripts.append(scriptasm.loads(source, lens))
    if len(lines) >= 0xF0:
        raise ValueError('the new scenes hold at most 239 lines')
    return lines, scripts


def add_all(builder, scenes, edits=None):
    """[(script_lines, texts)] -> their event ids.  All scenes go in one
    call: they share one bank of at most 239 lines."""
    rom = builder.src
    lines, scripts = encode(scenes, scriptasm.lengths(rom))
    lines = [struct.pack('<H', dialogue.TEXT_FLAGS) + t for t in lines]

    # the archive as it is now: an earlier step may have edited or moved it
    now = bytes(builder.buf)
    shipped, literal = RELOCATABLE['cutscenes']
    base = builder.u32(literal)
    end = cs.ARCHIVE_END
    if base != shipped:
        end = base + next(e[3] for e in reversed(builder.log)
                          if e[:2] == ('archive', 'cutscenes'))
    groups = []
    seen = {(g, s): a for g, s, a in cs.slots(now, base)}
    raw = {r['addr']: r['bytes'] for r in cs.raw_scripts(now, base, end)}
    for group in range(1, len(cs.groups(now, base)) + 1):
        groups.append([raw[a] for (g, _), a in sorted(seen.items())
                       if g == group])
    index = len(groups[GROUP - 1])
    groups[GROUP - 1] += scripts
    builder.rebuild_two_level('cutscenes', groups, width=4, expect=base)

    builder.rebuild_dialogue(edits, new_banks={BANK: lines})

    at, literal = RELOCATABLE['events']
    table = bytearray(rom[at - B:at - B + 4 * EVENT_COUNT])
    for n in range(len(scripts)):
        table += bytes([GROUP, index + n, BANK, 0])
    builder.repoint(literal, builder.alloc(bytes(table), align=4), expect=at)
    builder.event_count = EVENT_COUNT + len(scripts)
    return [EVENT_COUNT + n for n in range(len(scripts))]
