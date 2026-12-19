#!/usr/bin/env python3
"""FFTA's cutscene script archive - the 114-opcode engine.

Archive, event directory, extents, opcodes and the dialogue bank rule:
docs/formats/scripts.md.
"""
import json
import os
import struct
import sys

B = 0x08000000
ARCHIVE = 0x089A5D54
EVENTS = 0x08A19970
OPCODES = 0x083A7EE4
END = 0x02
# The opcodes whose handlers end the task: 0x02 returns 0x11E and 0x17 returns
# 0x11D, and the task callback at 0x08121FB8 treats both as finished.  No other
# handler returns either (research/probe_script_end.py).
TERMINATORS = (END, 0x17)

# The one literal each base is reached through. Following these instead of the
# constants means a ROM whose archives have been relocated still reads
# correctly - and it is what the game itself does.
ARCHIVE_LITERAL = 0x081223C0
EVENTS_LITERAL = 0x08009A20


def archive_base(rom):
    return struct.unpack_from('<I', rom, ARCHIVE_LITERAL - B)[0]


def events_base(rom):
    return struct.unpack_from('<I', rom, EVENTS_LITERAL - B)[0]


def _u32(rom, a):
    return struct.unpack_from('<I', rom, a - B)[0]


def opcode_lengths(rom, base=OPCODES):
    """Opcode lengths, with the table's extent discovered rather than assumed."""
    out = []
    while True:
        o = base - B + len(out) * 6
        length = struct.unpack_from('<H', rom, o)[0]
        handler = struct.unpack_from('<I', rom, o + 2)[0]
        if not (1 <= length <= 32 and handler & 1
                and 0x08000000 <= handler < 0x08200000):
            return out
        out.append(length)


def groups(rom, base=ARCHIVE):
    """Group base addresses. Count is implied by the first offset."""
    return [base + _u32(rom, base + g * 4) for g in range(_u32(rom, base) // 4)]


def slots(rom, base=ARCHIVE):
    """Every (group_no, script_no, address) in the archive, in order."""
    out = []
    for gi, gb in enumerate(groups(rom, base), start=1):
        for k in range(_u32(rom, gb) // 4):
            out.append((gi, k, gb + _u32(rom, gb + k * 4)))
    return out


def events(rom, base=None, n_groups=None, counts=None):
    """The event directory, skipping the dummy at index 0."""
    if base is None:
        base = events_base(rom)
    out = []
    i = 1
    while True:
        a = base - B + i * 4
        g, s, bank, zero = rom[a], rom[a + 1], rom[a + 2], rom[a + 3]
        if n_groups is not None and not (1 <= g <= n_groups
                                         and s < counts[g - 1]):
            break
        out.append({'event': i, 'group': g, 'script': s, 'bank': bank})
        i += 1
    return out


def disassemble(rom, addr, lengths, end=None):
    """Walk one script. Returns (instructions, ok).

    `end` is the end of the script's extent (extent_ends()).  The walk covers
    the whole extent, not just the part before the first terminator: what
    follows is usually sub-scripts that 0x00/0x01 jump into.  Up to three
    0xFF bytes at the end are alignment padding and are left out.  ok means
    every other byte decoded and at least one instruction ends a task, or that
    there was nothing to decode (an empty slot).

    With `end` None - the last extent of a relocated archive, whose size
    nothing records - the walk stops at the first terminator instead.
    """
    out = []
    p = addr - B
    stop = len(rom) if end is None else end - B
    ended = False
    while p < stop:
        if end is not None and stop - p <= 3 and rom[p:stop] == b'\xFF' * (stop - p):
            break
        op = rom[p]
        if op >= len(lengths) or p + lengths[op] > stop:
            return out, False
        n = lengths[op]
        out.append({'addr': '0x%08X' % (B + p), 'op': op,
                    'operands': rom[p + 1:p + n].hex()})
        p += n
        if op in TERMINATORS:
            ended = True
            if end is None:
                break
    return out, ended or not out


# The archive block ends where the story dialogue archive begins.
ARCHIVE_END = 0x089C1484


def raw_scripts(rom, base=None, end=ARCHIVE_END):
    """Every slot with its script bytes taken verbatim, by extent.

    A script does **not** end at its first 0x02: for 229 of the 232 consecutive pairs in
    the original that address is well short of where the next script starts -
    45,868 bytes, 41% of the archive, lie past those terminators.  Anything
    that rebuilds the archive from disassembled instructions therefore drops
    them, and the game stalls on the first script that needs what was cut.

    So extents come from the pointers, the same way they do everywhere else in
    this ROM: a script runs to the next distinct script address in address
    order, and the last one runs to `end`.  Slots that share an address (and
    8 + 3 + 1 of them do) share the bytes.

    The group tables are interleaved with the scripts, not gathered at the
    front, so they are stop addresses too.  Leaving them out makes the last
    script of each group swallow the next group's table - 900 bytes across
    this archive, and 61 of the 233 scripts wrong.
    """
    base = base if base is not None else archive_base(rom)
    sl = slots(rom, base)
    inside = {a for _, _, a in sl} | set(groups(rom, base))
    if end <= max(inside):
        # `end` defaults to where the archive ends in the shipped ROM.  Follow
        # the literal into a *relocated* archive and that default is below the
        # whole structure, which used to come out as a KeyError three frames
        # deep.  Nothing stores an archive's size, so the caller has to say.
        raise ValueError(
            'end 0x%08X is inside this archive, whose highest pointer is '
            '0x%08X - a relocated archive needs its end passed in, because '
            'nothing in the ROM records where one stops' % (end, max(inside)))
    stops = sorted(inside | {end})
    nxt = {a: stops[i + 1] for i, a in enumerate(stops[:-1])}
    out = []
    for g, k, a in sl:
        out.append({'group': g, 'script': k, 'addr': a,
                    'bytes': bytes(rom[a - B:nxt[a] - B])})
    return out


def extent_ends(rom, base=None):
    """{script address: end of its extent}.

    Pointers give every end but the last one.  That one is ARCHIVE_END in the
    shipped archive and None in a relocated one, where nothing records it.

    A slot that points at a group's table is empty: its offset is the end of
    its own group.  Its end is its own address.  (raw_scripts() still hands
    such a slot the table's bytes, so that a rebuild stays as boot-tested.)
    """
    base = base if base is not None else archive_base(rom)
    addrs = {a for _, _, a in slots(rom, base)}
    tables = set(groups(rom, base))
    stops = sorted(addrs | tables)
    nxt = dict(zip(stops, stops[1:]))
    last = ARCHIVE_END if base == ARCHIVE else None
    return {a: a if a in tables else nxt.get(a, last) for a in addrs}


SHARED_EVENT = 0xAA
DIALOGUE = 0x0F


def bank_of_group(rom, evts):
    """group -> dialogue bank, from the event directory's third byte."""
    out = {}
    for e in evts:
        out.setdefault(e['group'], e['bank'])
    return out


def resolve_message(rom, group_bank, shared_bank, msg_id):
    """(bank, index) for a dialogue opcode's message id - func_08009A24/90."""
    if msg_id >= 0xF0:
        return shared_bank, (msg_id - 0xF0) & 0xFF
    return group_bank, msg_id


def read_archive(rom, base=None):
    if base is None:
        base = archive_base(rom)
    lengths = opcode_lengths(rom)
    gs = groups(rom, base)
    counts = [_u32(rom, gb) // 4 for gb in gs]
    out = []
    ends = extent_ends(rom, base)
    for gi, k, addr in slots(rom, base):
        ins, ok = disassemble(rom, addr, lengths, ends[addr])
        out.append({'group': gi, 'script': k, 'addr': '0x%08X' % addr,
                    'ok': ok, 'instructions': ins})
    evts = events(rom, n_groups=len(gs), counts=counts)
    g2b = bank_of_group(rom, evts)
    shared = rom[events_base(rom) - B + SHARED_EVENT * 4 + 2]
    for s in out:
        for i in s['instructions']:
            if i['op'] == DIALOGUE:
                o = bytes.fromhex(i['operands'])
                b, idx = resolve_message(rom, g2b.get(s['group'], 0), shared, o[0])
                i['message'] = {'bank': b, 'index': idx,
                                'speaker': o[1], 'offsets': o[2]}
    return {'groups': len(gs), 'counts': counts, 'opcodes': len(lengths),
            'shared_bank': shared, 'group_banks': g2b, 'scripts': out,
            'events': evts}


if __name__ == '__main__':
    rom = open(sys.argv[1], 'rb').read()
    arc = read_archive(rom)
    good = [s for s in arc['scripts'] if s['ok']]
    print('opcode table 0x%08X: %d opcodes' % (OPCODES, arc['opcodes']))
    print('archive 0x%08X: %d groups, %d slots, %d walk cleanly'
          % (archive_base(rom), arc['groups'], len(arc['scripts']), len(good)))
    print('event directory 0x%08X: %d entries'
          % (events_base(rom), len(arc['events'])))
    maps = {}
    for s in good:
        for i in s['instructions']:
            if i['op'] == 0x0C:
                v = int(i['operands'][:2], 16)
                maps[v] = maps.get(v, 0) + 1
    print('opcode 0x0C (select map): %d uses, operands %d..%d, %d are 0'
          % (sum(maps.values()), min(maps), max(maps), maps.get(0, 0)))
    dlg = [i for s in good for i in s['instructions'] if i['op'] == DIALOGUE]
    print('opcode 0x0F (dialogue): %d uses, %d resolving to the shared bank %d'
          % (len(dlg), sum(1 for i in dlg if i['message']['bank'] == arc['shared_bank']),
             arc['shared_bank']))
    os.makedirs('assets/scripts', exist_ok=True)
    json.dump(arc, open('assets/scripts/cutscenes.json', 'w'), indent=1)
    print('-> assets/scripts/cutscenes.json')
