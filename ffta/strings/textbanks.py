#!/usr/bin/env python3
"""The message banks outside the two dialogue archives: shops, pub, farewells,
laws, item and ability descriptions.

Where they are and who points at them: docs/formats/text.md.  A bank has no
stored size; a longer one is packed into free space and every pointer that
names it is rewritten.
"""
import os
import struct
import sys


from ffta.strings import textcodec as tc                                    # noqa: E402
from ffta.strings import dlgarc                                             # noqa: E402
from ffta.core.ffta_lzss import decompress                          # noqa: E402
from ffta.strings.messages import entry_slots                          # noqa: E402

B = 0x08000000
TABLE = 0x0836D678          # u32 per id, 0 = none
TABLE_COUNT = 27
# banks the code names directly: the literals that hold each one's address
FIXED = (
    (0x080237F4, 0x08027484, 0x080274DC),
    (0x0803F6B8,),
    (0x08013D98, 0x08013DE0, 0x08013E34, 0x08013E98),
    (0x0812AD98, 0x0812B4DC),
    # mission descriptions: ids 1..200, then 201 on (func_08013C20, code 0x80)
    (0x08013CD8,),
    (0x08013CC0,),
)
# literals naming a bank that the table also holds, by table id
ALSO = {
    1: (0x0805493C, 0x08065C18, 0x0806DF5C),
    9: (0x0804ED3C, 0x0804FD14, 0x08050134),
}


def _u32(rom, a):
    return struct.unpack_from('<I', rom, a - B)[0]


def banks(rom):
    """[(archive, number, base, pointer sites)], each bank once.

    Followed through the pointers, so a bank that was moved is read where the
    game reads it.
    """
    out, seen = [], {}
    for i in range(TABLE_COUNT):
        base = _u32(rom, TABLE + 4 * i)
        if not base:
            continue
        sites = [TABLE + 4 * i] + list(ALSO.get(i, ()))
        if base in seen:
            seen[base].extend(sites)
            continue
        seen[base] = sites
        out.append(('table', i, base, sites))
    for n, sites in enumerate(FIXED):
        out.append(('fixed', n, _u32(rom, sites[0]), list(sites)))
    return out


def _read(rom, at):
    """(flags, payload, bytes stored after the flags word) of one entry."""
    e = at - B
    flags = struct.unpack_from('<H', rom, e)[0]
    if flags & 2:
        payload, used = decompress(rom, e + 2)
        return flags, bytes(payload), used
    if flags & 1:
        payload = rom[e + 2:rom.index(b'\xff', e + 2) + 1]
    else:
        # not up to the first NUL: an @S choice holds two of its own
        payload = rom[e + 2:e + 2 + tc.scan(rom[e + 2:e + 2 + 0x4000])[1]]
    return flags, bytes(payload), len(payload)


def entries(rom):
    """Every entry of every bank, in the form dialogue.entries() gives."""
    out = []
    for archive, number, base, _ in banks(rom):
        seen = set()
        for k, off in entry_slots(rom, base):
            if off in seen:
                continue
            seen.add(off)
            flags, payload, used = _read(rom, base + off)
            out.append({'archive': archive, 'bank': number, 'index': k,
                        'addr': base + off, 'flags': flags, 'fmt': flags & 1,
                        'compressed': (flags >> 1) & 1, 'payload': payload,
                        'stored': used})
    return out


def rebuild(rom, base, edits):
    """The bank at `base` with {slot: entry bytes} applied, as one block."""
    n = struct.unpack_from('<H', rom, base - B)[0] // 2
    sl = list(struct.unpack_from('<%dH' % n, rom, base - B))
    offs = sorted({o for _, o in entry_slots(rom, base)})
    end = offs[-1] + 2 + _read(rom, base + offs[-1])[2]
    old = {o: bytes(rom[base - B + o:base - B + s])
           for o, s in zip(offs, offs[1:] + [end])}
    new = dict(old)
    for slot, data in edits.items():
        if not (0 <= slot < n and sl[slot] in old):
            raise ValueError('bank 0x%08X has no entry slot %d' % (base, slot))
        new[sl[slot]] = bytes(data)
    return dlgarc._pack_bank(sl, old, new)


def relocate(builder, archive, number, edits):
    """Move one bank with `edits` applied.  Returns its new address."""
    for a, n, base, sites in banks(builder.src):
        if (a, n) == (archive, number):
            break
    else:
        raise ValueError('there is no bank %s %d' % (archive, number))
    at = builder.alloc(rebuild(builder.src, base, edits), align=4)
    for site in sites:
        builder.repoint(site, at, expect=base)
    builder.log.append(('text bank', at, archive, number))
    return at
