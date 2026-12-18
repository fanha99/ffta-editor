#!/usr/bin/env python3
"""FFTA's cutscene script archive - the 114-opcode engine.

Two engines exist, both with `{u16 length, u32 handler}` opcode tables. The
small one (17 opcodes at 0x0836D5A4, archive 0x08A1A908) is a side show. This
module handles the real one.

    opcode table     0x083A7EE4   114 entries
    archive          0x089A5D54   62 groups, 233 slots, 199 real scripts
    event directory  0x08A19970   234 entries of 4 bytes, index 0 a dummy

Archive layout
--------------
Two levels, u32 offsets at both, and group numbers are **1-based**:

    group  = base + u32[base + (group_no - 1) * 4]
    script = group + u32[group + script_no * 4]

A group's script count is implied by its first offset divided by 4, the same
self-relative trick the map and text archives use. Scripts terminate on
**opcode 0x02**, not on 0 - opcode 0x00 is a valid jump here.

Event directory
---------------
`{u8 group; u8 script; u8 bank; u8 zero}` per entry, index 0 a dummy because
groups are 1-based. It enumerates every (group, script) pair in archive order.
The third byte is constant within a group and usually equals the group number,
and it stays inside the 63-bank range of the story dialogue archive, so it is
probably that group's dialogue bank - **but that is a lead, not a fact.**

How this was validated
----------------------
Three independent checks, none of them a curve fit:

1. All 227 operands of opcode 0x0C (select map) across the 199 real scripts
   land in 0..162, the exact map count, with 0 - "use the encounter record's
   map" - the most common single value. For random bytes the chance of that is
   (163/256)^227, which is zero to any precision worth printing.
2. 199 of 233 slots terminate on opcode 0x02. Of the 34 that do not, 32 walk
   into 0xFF filler (unused slots, exactly as the dialogue archive has 1,471),
   and the other 2 are group 59, whose table is [8, 8] - eight bytes pointing
   just past itself into group 60. The archive is fully accounted for.
3. The event directory's 233 entries reproduce the 233 (group, script) pairs
   derived from the two-level walk exactly and in order. Two unrelated
   structures agreeing pair for pair.

A wrong turn worth recording: scanning the whole ROM for byte runs that parse
under this opcode table pointed confidently at a 396 KB block around
0x08433000, which fftadecomp labels `asset_gfx`. It is 4bpp tile graphics -
only 17 distinct byte values, every nibble in 0..3. With 114 of 256 bytes being
valid opcodes, "it parses" is nearly vacuous; a shuffle control showed the
lift came from runs of transparent zeros, not from code. The archive was found
instead by reading the loader, func_0812237C.

Dialogue
--------
**Opcode 0x0F, length 4, is the dialogue opcode:**

    [0x0F, message, speaker, offsets]

The engine does not call the text system; it spawns a task, which is why a
plain BL call graph shows no connection. func_0812638C queues func_08125A5C
with a 0xB4-byte payload whose descriptor is the instruction itself, so the
three operands are read straight off the bytecode:

    message   -> the message id (see the two-bank rule below)
    speaker   -> actor id; func_08125578 resolves it, and ids 2..0x80 that are
                 not live actors fall back to g_table_085273D8[speaker]
    offsets   -> bubble position, x = -(offsets & 7), y = -((offsets >> 3) & 7)

func_08125A5C calls func_0801174C(window, 3, message, ...) and that 3 is the
`kind` argument of func_08018028, whose case 3 is the story-archive branch.

The two-bank rule, from func_08009A24 and func_08009A90:

    id <  0xF0 : bank = event directory field_02 for this script's group
                 index = id
    id >= 0xF0 : bank = event directory field_02 of event 0xAA (bank 60)
                 index = id - 0xF0

Bank 60 is a shared bank of generic lines reused by many events, which is why
ids in the 0xF0 range appear all over the archive.

Opcode 0x13 (length 1) spawns a task the same way, via func_0812640C.

Caveat: func_08125A5C adjusts the id with `message += func_08125994(object)`
when the speaker is a live actor. Every id we resolved came out coherent, so
that adjustment is 0 in the common case, but it means the mapping here is the
static one, not necessarily what renders at runtime.

Opcodes identified so far
-------------------------
    0x00  4  jump, target = length + i16(operand[1..2]), condition operand[0]
    0x01  3  spawn a sub-script at length + i16(operand[0..1])
    0x02  1  end (frees context+8)
    0x0C  2  select battle map: 0 = encounter record +0x02, else literal
    0x0F  4  show a dialogue bubble: [message, speaker, offsets]
    0x13  1  spawns a task via func_0812640C (closes/advances the bubble)
    0x15  2  wait, operand in frames (0x3C = 60); the most common opcode
    0x20  5  place an actor (id, position, facing) - inferred from usage
    0x47  7  two u16 fields, a mode and an amount; indexes 0x083A8190
    0x49  2  decompresses a resource with the FFTA LZSS codec

Validating the dialogue mapping
------------------------------
The code trace was not taken on trust. The exact rule above predicts, for
every one of the 2,432 uses of opcode 0x0F, which bank the id resolves in and
whether its index exists there. **It is never out of range.**  (While the walk
stopped at the first 0x02 there were 1,201 uses and one exception.)

The baseline matters, because an earlier version of this test had no power.
Permuting the group-to-bank assignment gives 11.4% violations on average, and
the best of 500 permutations still had 31. Checking only "the id fits in the
group's own bank", without the 0xF0 rule, gives 24.6% against a 36.1%
permuted baseline - better than chance but nowhere near an invariant, which is
what sent us looking for the second bank.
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
# handler returns either (tools/probe_script_end.py).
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
