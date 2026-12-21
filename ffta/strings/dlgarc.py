#!/usr/bin/env python3
"""The story dialogue archive as a *relocatable* structure.

`messages.py` and `dialogue.py` edit messages in place, which cannot grow one.
This module takes the archive apart into pieces that can each change size, packs
them back together, and hands the result to `build.rebuild_dialogue()`.

    python -m ffta.strings.dlgarc <rom>            structure + self-proof

Layout and the rules a rebuild must keep: docs/formats/text.md.  Banks are
copied verbatim unless something inside one changes, and `rebuild()` with no
edits must reproduce the archive's bytes exactly.
"""
import os
import struct
import sys


from ffta.strings.messages import _implied_count               # noqa: E402

B = 0x08000000
BASE = 0x089C1484
BASE_LITERAL = 0x08009A88
END = 0x08A19970            # the event directory; the next structure up
SENTINEL = 0xFFFF
# bank slot 61 is not a bank but a directory: 26 u32 offsets, from the start of
# the archive, to u16 banks that lie behind it in the same block
GENERIC = 61
GENERIC_BANKS = 26


def archive_base(rom):
    """Follow the literal, so a relocated ROM reads the way the game reads."""
    return struct.unpack_from('<I', rom, BASE_LITERAL - B)[0]


def _u16(rom, a):
    return struct.unpack_from('<H', rom, a - B)[0]


def _u32(rom, a):
    return struct.unpack_from('<I', rom, a - B)[0]


def bank_offsets(rom, base=None):
    """The 63 top-level offsets, duplicates and all, in slot order.

    The count comes from the *smallest* offset, not from slot 0.  Slot 0 is
    bank 0, which sits at +0x30974 - two thirds of the way into the archive -
    so `u32[base] / 4` gives 49,757 bank slots and nonsense from there on.
    Inside a bank slot 0 really is the lowest offset, which is why that level
    can take the shortcut and this one cannot.

    `align=2`, not 4: nine of the shipped bank offsets are even but not
    4-aligned, and the engine does not care - it loads the offset as a u32
    from the *table*, which is aligned, and what the offset points at only
    ever needs u16 alignment.  Demanding 4 here made the reader stricter than
    the ROM, and a relocated archive is where that shows.
    """
    base = archive_base(rom) if base is None else base
    return [_u32(rom, base + i * 4)
            for i in range(_implied_count(rom, base, 4, align=2))]


def banks(rom, base=None, end=END):
    """Distinct bank blocks, as (offset, bytes), sliced by extent.

    Extent, not length: a bank's own tables say nothing about where it stops,
    so it runs to the next distinct bank in address order and the last one
    runs to `end`.  This is the same rule the map, unit and script archives
    need, and for the same reason - nothing in this ROM stores a size.
    """
    base = archive_base(rom) if base is None else base
    offs = sorted(set(bank_offsets(rom, base)))
    if end - base <= offs[-1]:
        # Same trap as cutscenes.raw_scripts(): END is where the archive stops
        # in the shipped ROM, so on a relocated one it is below the last bank
        # and the slice came out empty - a bank that silently read as zero
        # bytes instead of an error.
        raise ValueError(
            'end 0x%08X is inside this archive, whose last bank starts at '
            '0x%08X - a relocated archive needs its end passed in'
            % (end, base + offs[-1]))
    stops = offs[1:] + [end - base]
    return [(o, bytes(rom[base - B + o: base - B + s]))
            for o, s in zip(offs, stops)]


def slots(blob):
    """One bank's slot table, verbatim.  Count is implied by slot 0."""
    n = struct.unpack_from('<H', blob, 0)[0] // 2
    return [struct.unpack_from('<H', blob, k * 2)[0] for k in range(n)]


def entries(blob):
    """Split one bank into (slot_table, {offset: bytes}) by extent.

    Offsets below the table's own size are *not* entries - bank 61 has 872
    slots holding 3, pointing into its own table - so they are left in the
    slot table as the raw numbers they are and never sliced.  Same for
    `0xFFFF`.
    """
    sl = slots(blob)
    table = 2 * len(sl)
    real = sorted({s for s in sl if s != SENTINEL and s >= table})
    stops = real[1:] + [len(blob)]
    return sl, {o: blob[o:s] for o, s in zip(real, stops)}


def generic_banks(rom, base=None):
    """The 26 banks of the generic battles' lines, as ROM addresses."""
    base = archive_base(rom) if base is None else base
    at = base + bank_offsets(rom, base)[GENERIC]
    return [base + _u32(rom, at + 4 * k) for k in range(GENERIC_BANKS)]


def _pack_directory(blob, old, new, want):
    """Bank 61's block, moved from offset `old` to `new`.

    `want` is {(sub_bank, entry_slot): bytes}.  Every one of the 26 offsets
    counts from the start of the archive, so all of them change when the block
    moves, edited or not.
    """
    table = 4 * GENERIC_BANKS
    starts = [v - old for v in struct.unpack_from('<%dI' % GENERIC_BANKS, blob)]
    if starts[0] != table or starts != sorted(starts) or starts[-1] >= len(blob):
        raise ValueError('the generic-battle directory is not as expected')
    parts = [blob[a:b] for a, b in zip(starts, starts[1:] + [len(blob)])]
    for k in sorted({sub for sub, _ in want}):
        if not 0 <= k < GENERIC_BANKS:
            raise ValueError('generic bank %d out of range' % k)
        sl, ent = entries(parts[k])
        changed = dict(ent)
        for (sub, eslot), data in want.items():
            if sub != k:
                continue
            if not (0 <= eslot < len(sl) and sl[eslot] in ent):
                raise ValueError('generic bank %d has no entry slot %d'
                                 % (k, eslot))
            changed[sl[eslot]] = bytes(data)
        parts[k] = _pack_bank(sl, ent, changed)
        parts[k] += b'\x00' * (len(parts[k]) % 2)
    offs, pos = [], new + table
    for part in parts:
        offs.append(pos)
        pos += len(part)
    return struct.pack('<%dI' % GENERIC_BANKS, *offs) + b''.join(parts)


def rebuild(rom, base=None, end=END, edits=None, new_banks=None):
    """The whole archive as one block, with per-entry edits applied.

    `edits` is {(bank_slot, entry_slot): bytes} - an entry's stored bytes,
    flags word included, of any length.  A line of the generic battles is
    named (61, sub_bank, entry_slot).  Only the banks named are taken apart;
    the rest are copied verbatim, except that bank 61's offsets follow the
    block.  Returns (block, report).

    An entry slot past a story bank's last adds a message to it.

    `new_banks` is {bank_slot: [entry bytes]}: a bank of its own, appended, for
    a slot that shared another's.

    Bank slots that share a bank share the edit: naming slot 40 edits the one
    bank that slots 36, 40, 41, 43, 54, 56, 57, 58 and 59 all reach, because
    that is what the game would see.
    """
    base = archive_base(rom) if base is None else base
    edits = edits or {}
    top = bank_offsets(rom, base)
    blocks = dict(banks(rom, base, end))

    # which distinct bank each edit lands in, keyed by the bank's old offset
    by_bank, by_who = {}, {}
    generic = {k[1:]: v for k, v in edits.items() if len(k) == 3}
    if any(k[0] != GENERIC for k in edits if len(k) == 3):
        raise ValueError('only bank %d holds banks of its own' % GENERIC)
    directory = top[GENERIC] if len(top) > GENERIC else None
    for (bslot, eslot), data in sorted(
            (k, v) for k, v in edits.items() if len(k) == 2):
        if bslot == GENERIC:
            raise ValueError('bank 61 is a directory; name its lines '
                             '(61, sub_bank, entry_slot)')
        if not 0 <= bslot < len(top):
            raise ValueError('bank slot %d out of range 0..%d'
                             % (bslot, len(top) - 1))
        off = top[bslot]
        seen = by_bank.setdefault(off, {})
        if eslot in seen and seen[eslot] != bytes(data):
            # Nine of the 63 bank slots are aliases for one block, so two
            # edits can name "different banks" and mean the same bytes.  The
            # game would see only one of them; silently picking one is how an
            # edit to bank 40 stops being an edit to bank 41.
            raise ValueError(
                'bank slots %s are all the one bank at +0x%X, and this edit '
                'gives entry slot %d two different payloads (via slot %d and '
                'slot %d)'
                % (', '.join(str(i) for i, o in enumerate(top) if o == off),
                   off, eslot, by_who[(off, eslot)], bslot))
        seen[eslot] = bytes(data)
        by_who[(off, eslot)] = bslot

    report = {'banks': len(blocks), 'bank_slots': len(top),
              'rebuilt': [], 'grew': 0, 'entry_slots': 0}
    out = {}
    for off, blob in blocks.items():
        want = by_bank.get(off)
        if want is None:
            out[off] = blob
            continue
        sl, ent = entries(blob)
        report['entry_slots'] += len(sl)
        # slots past the last are new messages, appended to the bank
        added = sorted(e for e in want if e >= len(sl))
        if added != list(range(len(sl), len(sl) + len(added))):
            raise ValueError('new messages of the bank at +0x%X must be '
                             'numbered from %d without gaps, not %s'
                             % (off, len(sl), added))
        for n, eslot in enumerate(added):
            sl.append(len(blob) + n)        # a key no entry has; _pack_bank
            ent[sl[eslot]] = b''            # puts it after the others
        for eslot in want:
            if not 0 <= eslot < len(sl):
                raise ValueError('entry slot %d out of range 0..%d in the '
                                 'bank at +0x%X' % (eslot, len(sl) - 1, off))
            if sl[eslot] == SENTINEL or sl[eslot] not in ent:
                raise ValueError('entry slot %d of the bank at +0x%X is 0x%04X,'
                                 ' not an entry' % (eslot, off, sl[eslot]))
        # one new payload per *entry*, so slots that share an entry still do
        new = dict(ent)
        for eslot, data in want.items():
            new[sl[eslot]] = bytes(data)
        out[off] = _pack_bank(sl, ent, new)
        report['rebuilt'].append(off)
        report['grew'] += len(out[off]) - len(blob)

    # pack: top table, then the banks in their original address order
    order = sorted(blocks)
    tbl = 4 * len(top)
    pos, body, moved = tbl, bytearray(), {}
    for off in order:
        # bank 61 opens with u32 offsets, which the game cannot load from a
        # halfword boundary
        while pos % (4 if off == directory else 2):
            body += b'\x00'
            pos += 1
        moved[off] = pos
        if off == directory:
            out[off] = _pack_directory(blocks[off], off, pos, generic)
            if generic:
                report['rebuilt'].append(off)
                report['grew'] += len(out[off]) - len(blocks[off])
        body += out[off]
        pos += len(out[off])
    offsets = [moved[o] for o in top]
    for bslot, lines in sorted((new_banks or {}).items()):
        if not 0 <= bslot < len(top) or bslot == GENERIC or top.count(
                top[bslot]) < 2:
            raise ValueError('bank slot %d does not share a bank' % bslot)
        if pos % 2:
            body += b'\x00'
            pos += 1
        blob = _new_bank(lines)
        offsets[bslot] = pos
        body += blob
        pos += len(blob)
    block = b''.join(struct.pack('<I', o) for o in offsets) + bytes(body)
    report['size'] = len(block)
    report['moved'] = moved
    return block, report


def _pack_bank(sl, old, new):
    """One bank's bytes from its slot table and its entry payloads."""
    table = 2 * len(sl)
    pos, body, moved = table, bytearray(), {}
    for o in sorted(old):
        if pos % 2:
            body += b'\x00'
            pos += 1
        moved[o] = pos
        body += new[o]
        pos += len(new[o])
    if pos > 0x10000:
        raise ValueError('this bank would be %d bytes; its slot offsets are '
                         'u16, so a bank cannot exceed 65,536' % pos)
    out = bytearray()
    for s in sl:
        # 0xFFFF and the offsets that point into the table are raw numbers,
        # not relocatable offsets: they are kept as they were.
        out += struct.pack('<H', moved.get(s, s))
    return bytes(out) + bytes(body)


def _new_bank(lines):
    """A bank of `lines`, slot n holding line n."""
    keys = [2 * len(lines) + k for k in range(len(lines))]
    return _pack_bank(keys, {}.fromkeys(keys), dict(zip(keys, lines)))


def verbatim(rom, base=None, end=END):
    """The archive's bytes as they sit in the ROM, for comparison."""
    base = archive_base(rom) if base is None else base
    return bytes(rom[base - B:end - B])


def main(path):
    rom = open(path, 'rb').read()
    base = archive_base(rom)
    print('literal 0x%08X -> archive 0x%08X, running to 0x%08X (%d bytes)'
          % (BASE_LITERAL, base, END, END - base))
    top = bank_offsets(rom, base)
    bl = banks(rom, base)
    print('%d bank slots over %d distinct banks' % (len(top), len(bl)))

    tot = dup = sent = low = 0
    biggest = (0, None)
    for off, blob in bl:
        sl, ent = entries(blob)
        tot += len(sl)
        sent += sum(1 for s in sl if s == SENTINEL)
        low += sum(1 for s in sl if s != SENTINEL and s < 2 * len(sl))
        dup += len(sl) - len({s for s in sl})
        m = max(ent) if ent else 0
        if m > biggest[0]:
            biggest = (m, off)
    print('%d entry slots, %d repeating an offset, %d sentinels, %d into the '
          'table' % (tot, dup, sent, low))
    print('largest entry offset 0x%04X, in the bank at +0x%X'
          % (biggest[0], biggest[1]))

    fail = []

    def check(label, got, want):
        ok = got == want
        if not ok:
            fail.append(label)
        print('    %-56s %s' % (label + ':',
                                'ok' if ok else 'FAIL %r != %r' % (got, want)))

    print('\n[1] an unedited rebuild must reproduce the archive exactly')
    block, rep = rebuild(rom, base)
    want = verbatim(rom, base)
    check('rebuilt size', len(block), len(want))
    check('rebuilt bytes', block == want, True)
    check('no bank was taken apart', rep['rebuilt'], [])

    print('\n[2] taking a bank apart and putting it back changes nothing')
    # bank slot 1 holds the opening dialogue; re-pack it with its own bytes
    sl, ent = entries(dict(bl)[top[1]])
    same = {(1, k): ent[sl[k]] for k in range(len(sl))
            if sl[k] != SENTINEL and sl[k] in ent}
    block2, rep2 = rebuild(rom, base, edits=same)
    check('%d entry slot(s) re-packed' % len(same), len(rep2['rebuilt']), 1)
    check('rebuilt bytes still identical', block2 == want, True)

    print('\n[3] a longer entry grows the archive and nothing else')
    grow = {(1, 5): ent[sl[5]] + b'\x80\xb0' * 8}
    block3, rep3 = rebuild(rom, base, edits=grow)
    check('archive grew by the 16 bytes added', len(block3) - len(want), 16)
    check('one bank rebuilt', len(rep3['rebuilt']), 1)
    newtop = [struct.unpack_from('<I', block3, i * 4)[0] for i in range(len(top))]
    check('the top table still has %d slots' % len(top),
          min(newtop) // 4, len(top))
    # every bank at or above the grown one shifts by exactly 16
    shift = {n - o for n, o in zip(newtop, top) if o > top[1]}
    check('every later bank shifted by 16', shift, {16})
    check('earlier banks did not move',
          [n for n, o in zip(newtop, top) if o < top[1]],
          [o for o in top if o < top[1]])

    print('\n' + '=' * 64)
    if fail:
        print('FAILED %d check(s): %s' % (len(fail), ', '.join(fail)))
        return 1
    print('The archive takes apart and packs back byte for byte, and a longer')
    print('entry moves only what has to move.')
    return 0


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
