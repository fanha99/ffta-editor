#!/usr/bin/env python3
"""The story dialogue archive as a *relocatable* structure.

`messages.py` and `dialogue.py` read this archive and edit messages in place.
In place is a hard ceiling: a message's bytes are sliced by offsets, so a
longer line would run into the next one.  This module is what lifts that
ceiling.  It takes the archive apart into pieces that can each change size,
packs them back together, and hands the result to `build.rebuild_dialogue()`,
which drops it in free space and repoints the one literal that finds it.

    python -I tools/dlgarc.py <rom>            structure + self-proof

Layout
------
Reached through exactly one literal, `0x08009A88`, which holds `0x089C1484`.
Two levels, and **both** are self-relative - every offset is measured from the
structure that holds it, which is the whole reason a relocation needs no more
than that one literal patched:

    bank  = base + u32[base + bank_no * 4]        63 bank slots
    entry = bank + u16[bank + slot_no * 2]        per-bank slot table

Counts are implied, not stored: the number of slots in a table is its
*smallest* offset divided by the offset width, because every offset has to
clear the table itself.  Inside a bank slot 0 happens to be that smallest
offset, so `u16[bank] / 2` works there - but at the top level it does not, and
taking the shortcut yields 49,757 bank slots instead of 63.  The archive runs from `base` to the event directory at
`0x08A19970`, which is the next structure in address order.

Four things in here will break a naive rebuild
----------------------------------------------
Each was measured on the shipped ROM, and each is preserved exactly rather
than normalised away:

1. **Bank slots share banks.**  63 slots, **54 distinct addresses**.  Slots 0
   and 60 are the same bank; slots 36, 40, 41, 43, 54, 56, 57, 58 and 59 are
   one other.  Give them separate copies and the archive grows by 9 banks for
   no reason; worse, a later edit to "bank 40" would silently stop being an
   edit to bank 41.
2. **Entry slots share entries.**  4,894 slots over 2,258 distinct offsets -
   **1,469 slots repeat an offset** already used.  The repeats are not junk:
   an id in a script names a *slot*, so two slots sharing an entry is how two
   events show the same line.
3. **`0xFFFF` marks an unused slot.**  56 of them, and 53 of the 54 banks end
   with one.  It is kept verbatim: it is not an offset to be recomputed.
4. **Bank 61 is not a message bank.**  It is reached as one - 20 dialogue
   instructions resolve into it - but read as a u16 slot table it yields 240
   decode errors in its first 400 slots, and its "offsets" are plainly u32
   values with a high half that counts 3, 3, 3, 4, 4 as you walk it.  Its
   1,744-slot reading is also where `docs/formats/text.md` got "one bank has 288
   bytes of headroom" from.  **That obstacle was an artifact.**  The largest
   offset in any bank that decodes cleanly is bank 1's `0x4104`, so a real
   message bank has roughly 48 KB of room, not 288 bytes.

Point 4 is why banks are **copied verbatim by default** and only taken apart
when something inside one actually changes.  A structure nobody has decoded
cannot be rebuilt correctly, and it does not need to be: its offsets are
relative to its own base, so moving the bytes is enough.

The self-proof
--------------
`rebuild()` with no edits must reproduce the archive's bytes *exactly* - all
361,708 of them, the top table included.  That is checkable without running
anything, and it is the same bar `raw_scripts()` has to clear for the cutscene
archive.  It only holds because the pieces tile the region with no gaps: the
top table ends at `0xFC` and the first bank begins there.

Alignment: bank offsets in the original are 2-aligned but **not** 4-aligned,
and one entry offset out of 2,258 is odd.  So 2 is the real requirement and
`rebuild()` pads to it.
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from messages import _implied_count               # noqa: E402

B = 0x08000000
BASE = 0x089C1484
BASE_LITERAL = 0x08009A88
END = 0x08A19970            # the event directory; the next structure up
SENTINEL = 0xFFFF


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


def rebuild(rom, base=None, end=END, edits=None):
    """The whole archive as one block, with per-entry edits applied.

    `edits` is {(bank_slot, entry_slot): bytes} - an entry's stored bytes,
    flags word included, of any length.  Only the banks named are taken
    apart; the rest are copied verbatim.  Returns (block, report).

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
    for (bslot, eslot), data in sorted(edits.items()):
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
        if pos % 2:
            body += b'\x00'
            pos += 1
        moved[off] = pos
        body += out[off]
        pos += len(out[off])
    block = (b''.join(struct.pack('<I', moved[o]) for o in top) + bytes(body))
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
