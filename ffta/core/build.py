#!/usr/bin/env python3
"""The write side: edit FFTA's data and emit a patch.

Nothing here writes to your ROM file: a RomBuilder works on a copy in memory and
hands back a patch.  `patch()` applies the patch to the source and compares byte
for byte; it raises rather than return an unverified patch.  Consistency is not
acceptance: boot tests (tests/boot_test.py) are what show the game accepts an
image.

Strategies per structure, free space and the unit-list invariant:
docs/formats/writing.md.

`arena_clear()` asserts that every byte of the arena is 0xFF in the source.
`arena_reference_estimate()` counts apparent arena pointers in code, with a
control; most hits are instruction pairs, so it is weak corroboration only.
"""
import hashlib
import struct
import sys

from ffta.core.ffta_lzss import compress, decompress
from ffta.core.patch import verify as _verify_patch

B = 0x08000000
ROM_SHA1 = '4ac05441f4de70a4ec3dd932116346c61b8783d9'

ENCOUNTERS, ENC_REC, ENC_COUNT, UNIT = 0x0854CD54, 0x28, 442, 0x30
MAPS, MAP_REC, MAP_COUNT = 0x08569104, 0x58, 162
# what a script's op_53 searches; see RomBuilder.select_encounter
DEFS, DEF_REC = 0x08563A70, 12
EVENT_COUNT = 234       # entries of the event directory; index 0 is a dummy

# The two fixed-stride tables, as blocks that can be moved.
#
# For encounters `records` is one more than the documented count: they run
# 1..442 and slot 0 is real data, so the block is 443 long.  Maps are not like
# that.  Encounter map ids run 1..162, but the table holds 162 records, 0..161;
# see the note on 'maps' below.  Getting a count too small truncates the pointer scan, and a relocation that misses one pointer
# boots and then reads a wiped table in whatever scene uses it.
#
# `wipe_from` is the first record index the wipe control may touch, and for
# encounters it is **1, not 0**.  Slot 0 is not a dummy record: it is 0x28
# bytes of coordinate-list data that encounters 440, 441 and 442 point into
# with five absolute pointers.  The first relocation copied it and wiped it,
# the game's own reader still found the records, and three encounters quietly
# lost their coordinate lists - caught by diffing the read-back, which is the
# only reason this is in the table and not in the game.  The bytes are copied
# to the new base so index 0 reads what it always did, and the originals are
# left where they are because those five pointers are absolute.
#
# `relative` names the record fields that hold an offset **from the table
# base** rather than an absolute address.  Those have to be adjusted by the
# move; absolute ones must not be touched.  The encounter record's three
# pointer fields (+0x04 unit list, +0x10 and +0x1C coordinate lists) are
# absolute - every non-zero value in all three is a valid ROM address - so the
# tuple is empty and nothing inside the records changes.  Every field of a map
# record is base-relative, including several nobody has decoded, which is why
# it is `None`: see relocate_table().
TABLES = {
    'encounters': {'base': ENCOUNTERS, 'stride': ENC_REC, 'records': 443,
                   'at_base': 27, 'inside': 4, 'relative': (),
                   'wipe_from': 1},
    # 162, not 163. The first tile data starts at base + 162 * 0x58, so a
    # 163rd "record" is 88 bytes of graphics. Counting it made the wipe
    # control destroy that graphics, and skipping record 0 left the one record
    # the opening loads intact: the control failed for a reason unrelated to
    # the records, and a relocation that worked was reported as ignored.
    'maps':       {'base': MAPS, 'stride': MAP_REC, 'records': MAP_COUNT,
                   'at_base': 29, 'inside': 0, 'relative': None,
                   'wipe_from': 0},
}
ARENA, ARENA_END = 0x08A3991C, 0x08FDFFC0
CODE_END = 0x08200000

# code words that find the tables and archives the tools read and write: a
# modded image can be worked on only where all still hold the shipped address
FOUND_BY = {
    # names: abilities and menus, jobs and items, characters, recruits
    0x08009028: 0x085567F0, 0x08018DA4: 0x08526680, 0x08009A08: 0x085516D0,
    0x080C9ED0: 0x085680DC,
    # encounters, maps
    0x08009F28: ENCOUNTERS, 0x0801A058: MAPS,
    # stats: jobs, abilities, items, missions, specials, recruits, clan levels,
    # clan gifts, grants
    0x080C8598: 0x08521A14, 0x08023320: 0x0855187C, 0x0802B2A0: 0x0851D180,
    0x080197AC: 0x0855AE4C, 0x08071768: 0x085273D8, 0x080D249C: 0x08529764,
    0x080495C0: 0x08527E62, 0x080469B0: 0x08528256, 0x08049154: 0x08520080,
}
# gfx/screens_codec.py allocates from here
SCREENS_ARENA = 0x08E00000

# portrait pixels: an offset archive that ends where the frame archive starts,
# and the four literals that find it (docs/formats/graphics.md)
PORTRAITS, PORTRAITS_END = 0x083E105C, 0x08417F88
PORTRAIT_LITERALS = (0x080CB828, 0x080CB864, 0x080CB88C, 0x080CB8D0)

# archive base -> the single literal that points at it
RELOCATABLE = {
    'cutscenes': (0x089A5D54, 0x081223C0),
    'dialogue':  (0x089C1484, 0x08009A88),
    'events':    (0x08A19970, 0x08009A20),
}


# SHA-1 of an accepted modded image -> where its free space begins
_BASES = {}


def allow_base(rom):
    """Accept a modded image of the ROM as what RomBuilder writes on.

    Returns its SHA-1.  ValueError if the image is not FFTA (USA), has moved
    something the tools find by a fixed address, or has no free space left.
    What the mod keeps in the free space stays: allocation starts after it.
    """
    digest = hashlib.sha1(rom).hexdigest()
    if len(rom) < 0x1000000 or rom[0xA0:0xB0] != b'FFTA_USVER.\0AFXE':
        raise ValueError('not a Final Fantasy Tactics Advance (USA) image')
    words = dict(FOUND_BY)
    words.update((literal, base) for base, literal in RELOCATABLE.values())
    words.update((literal, PORTRAITS) for literal in PORTRAIT_LITERALS)
    moved = ['%08X holds %08X, not %08X' % (a, v, want)
             for a, want in sorted(words.items())
             for v in [struct.unpack_from('<I', rom, a - B)[0]] if v != want]
    if moved:
        raise ValueError('this mod has moved data the tools find by address:\n  '
                         + '\n  '.join(moved))
    used = len(rom[ARENA - B:ARENA_END - B].rstrip(b'\xFF'))
    start = ARENA
    if used:
        # a page to spare: the mod's last bytes may themselves be 0xFF
        start = (ARENA + used + 0x1FFF) & ~0xFFF
    if start > SCREENS_ARENA:
        raise ValueError('this mod fills the free space up to %08X' % start)
    if digest != ROM_SHA1:
        _BASES[digest] = start
    return digest


class RomBuilder:
    def __init__(self, rom, check_sha1=True):
        # palettes ffta/gfx/ownpal.py still has to write
        self.own_sets, self.own_portraits = {}, {}
        self.start = ARENA
        if check_sha1:
            got = hashlib.sha1(rom).hexdigest()
            self.start = _BASES.get(got, ARENA)
            if got != ROM_SHA1 and got not in _BASES:
                raise ValueError(
                    "this is not the ROM these offsets were derived from\n"
                    "  expected SHA-1 %s\n  got          %s" % (ROM_SHA1, got))
        self.src = bytes(rom)
        self.buf = bytearray(rom)
        self._next = self.start
        self.log = []
        self._staged_units = {}
        self.units_before = {}  # lists as they were before deletions
        self.enc_base = ENCOUNTERS
        self.enc_count = ENC_COUNT
        self.map_count = MAP_COUNT
        self.arena_clear()

    # ------------------------------------------------------------ primitives

    special_end = 0x5F      # one past the last special unit record
    job_end = 116           # one past the last job
    ability_end = 347       # one past the last ability
    new_items = 0           # item ids past 375 (newitems.py)

    def arena_clear(self):
        """Every byte of the arena must be 0xFF in the source ROM; on a modded
        base, from where its own data ends."""
        blob = self.src[self.start - B:ARENA_END - B]
        if len(blob) != ARENA_END - self.start:
            raise AssertionError("the arena runs past the end of the ROM")
        if blob.count(0xFF) != len(blob):
            first = next(i for i, c in enumerate(blob) if c != 0xFF)
            raise AssertionError(
                "the arena is not empty: 0x%08X is 0x%02X, not 0xFF"
                % (self.start + first, blob[first]))
        return True

    def arena_reference_estimate(self):
        """Apparent arena pointers in code, with a control. Weak evidence only.

        Returns (hits, control_hits). Most hits are instruction pairs that look
        like pointers, which is why the control matters: it counts the same way
        over an equally sized window covering a region known to be in use.
        """
        size = ARENA_END - ARENA
        def count(lo, hi):
            n = 0
            for a in range(0x08000000, CODE_END, 4):
                v = struct.unpack_from('<I', self.buf, a - B)[0]
                if lo <= v < hi:
                    n += 1
            return n
        return count(ARENA, ARENA_END), count(0x08400000, 0x08400000 + size)

    def write(self, addr, data):
        o = addr - B
        if o < 0 or o + len(data) > len(self.buf):
            raise ValueError("write at 0x%08X is outside the ROM" % addr)
        if addr < ARENA and addr + len(data) > ARENA:
            raise ValueError("write at 0x%08X runs into the arena" % addr)
        self.buf[o:o + len(data)] = data
        return addr

    def next_free(self, align=4):
        """Where the next alloc() of this alignment would land."""
        return (self._next + align - 1) // align * align

    def alloc(self, data, align=4):
        """Copy data into free space and return its address."""
        a = (self._next + align - 1) // align * align
        if a + len(data) > ARENA_END:
            raise ValueError("out of arena space (%d bytes left)"
                             % (ARENA_END - a))
        self._next = a + len(data)
        self.write(a, data)
        self.log.append(('alloc', a, len(data)))
        return a

    def u8(self, a):
        return self.buf[a - B]

    def u16(self, a):
        return struct.unpack_from('<H', self.buf, a - B)[0]

    def u32(self, a):
        return struct.unpack_from('<I', self.buf, a - B)[0]

    def set_u8(self, a, v):
        self.write(a, bytes([v & 0xFF]))

    def set_u16(self, a, v):
        self.write(a, struct.pack('<H', v & 0xFFFF))

    def set_u32(self, a, v):
        self.write(a, struct.pack('<I', v & 0xFFFFFFFF))

    def repoint(self, literal_addr, new_value, expect=None):
        """Rewrite a 32-bit pointer literal, optionally checking the old value."""
        if expect is not None and self.u32(literal_addr) != expect:
            raise AssertionError(
                "literal at 0x%08X is 0x%08X, expected 0x%08X"
                % (literal_addr, self.u32(literal_addr), expect))
        self.set_u32(literal_addr, new_value)
        self.log.append(('repoint', literal_addr, new_value))

    # ------------------------------------------------------------ encounters

    def _enc(self, i):
        # base and count are instance state, not constants: relocate_table()
        # moves the table and may make it longer, and every accessor below has
        # to follow it there.
        if not 1 <= i <= self.enc_count:
            raise IndexError("encounter %d out of range 1..%d"
                             % (i, self.enc_count))
        return self.enc_base + i * ENC_REC

    def get_map(self, encounter):
        """The battle map this encounter currently loads."""
        return self.u8(self._enc(encounter) + 0x02)

    def set_map(self, encounter, map_id):
        """Which battle map this encounter loads.

        1..162 as shipped, more once relocate_table has grown the map table;
        0 means 'no map'.  The id is one-based and the record is not:
        func_0801A100 stores id - 1.
        """
        if not 0 <= map_id <= self.map_count:
            raise ValueError("map id %d out of range 0..%d"
                             % (map_id, self.map_count))
        self.set_u8(self._enc(encounter) + 0x02, map_id)
        self.log.append(('map', encounter, map_id))

    def select_encounter(self, identifier, encounter):
        """Point a script's `op_53 identifier` at another encounter slot.

        The handler at 0x08123898 searches the 12-byte records at 0x08563A70
        from 255 down to 1 for byte +1 == identifier, and passes that record's
        u16 at +2 to func_08009C04 as the encounter id.  The same search is
        done here, so the record changed is the one the game will find.
        """
        if not 1 <= encounter <= self.enc_count:
            raise IndexError("encounter %d out of range 1..%d"
                             % (encounter, self.enc_count))
        for i in range(255, 0, -1):
            a = DEFS + i * DEF_REC
            if self.u8(a + 1) == identifier:
                self.set_u16(a + 2, encounter)
                self.log.append(('select', identifier, i, encounter))
                return i
        raise KeyError("no definition record carries identifier %d"
                       % identifier)

    def get_units(self, encounter):
        r = self._enc(encounter)
        n = self.u16(r)
        p = self.u32(r + 0x04)
        return [bytes(self.buf[p - B + k * UNIT: p - B + (k + 1) * UNIT])
                for k in range(n)]

    def set_units(self, encounter, units):
        """Stage a replacement unit list. Call commit_units() to write it."""
        for u in units:
            if len(u) != UNIT:
                raise ValueError("a unit record must be exactly %d bytes" % UNIT)
        self._enc(encounter)                      # range check
        self._staged_units[encounter] = [bytes(u) for u in units]
        self.log.append(('units', encounter, len(units)))

    def commit_units(self):
        """Rewrite every unit list contiguously and repoint all 442 records.

        Keeps `gap between consecutive unit pointers == count * 0x30` exactly
        true, which is the invariant that pinned this table. Returns the base
        address of the new block, or None if nothing was staged.
        """
        if not self._staged_units:
            return None
        lists = [self._staged_units.get(i) or self.get_units(i)
                 for i in range(1, self.enc_count + 1)]
        base = self.alloc(b''.join(b''.join(l) for l in lists))
        off = base
        for i, l in enumerate(lists, start=1):
            r = self._enc(i)
            self.set_u32(r + 0x04, off)
            self.set_u16(r, len(l))
            off += len(l) * UNIT
        self._staged_units = {}
        self.log.append(('commit_units', base, off - base))
        return base

    @staticmethod
    def unit(job, level, x, y, facing, template=None):
        """A unit record. Pass a template from get_units() to keep its gear."""
        u = bytearray(template if template else bytes(UNIT))
        u[0x01], u[0x03] = job & 0xFF, level & 0xFF
        u[0x05], u[0x06], u[0x07] = x & 0xFF, y & 0xFF, facing & 3
        return bytes(u)

    # -------------------------------------------------------------- archives

    def rebuild_two_level(self, which, groups, width=4, expect=None):
        """Rebuild a self-relative two-level archive and repoint its literal.

        `groups` is a list of lists of bytes objects. Group numbering stays
        1-based for 'cutscenes', matching func_0812237C.

        Scripts are packed back to back, because the original does not align
        them either (0x089A636F starts at an odd address).  Each group is
        padded with 0xFF to a multiple of `width`: the game reads its offset
        table with a `width`-byte load, and every group base in the shipped
        archive is aligned.
        """
        base, literal = RELOCATABLE[which]
        pack = {2: '<H', 4: '<I'}[width]
        bodies = []
        for scripts in groups:
            tbl = width * len(scripts)
            offs, blob = [], bytearray()
            for s in scripts:
                offs.append(tbl + len(blob))
                blob += s
            blob += b'\xFF' * (-len(blob) % width)
            bodies.append(b''.join(struct.pack(pack, o) for o in offs) + bytes(blob))
        top = width * len(bodies)
        offs, blob = [], bytearray()
        for b in bodies:
            offs.append(top + len(blob))
            blob += b
        archive = b''.join(struct.pack(pack, o) for o in offs) + bytes(blob)
        addr = self.alloc(archive, align=4)
        self.repoint(literal, addr,
                     expect=base if expect is None else expect)
        self.log.append(('archive', which, addr, len(archive)))
        return addr

    def relocate_table(self, which, extra=(), relative=None, wipe=False):
        """Move a fixed-stride table and repoint every pointer that finds it.

        This is the third relocation strategy, and the hard one.  The
        self-relative archives each hang off a single literal; these tables do
        not.  The encounter table is reached from **31** places - 27 holding
        the base and 4 holding the address of a record inside it - and the map
        archive from 29.  Every one has to move together, and `literals.py`
        finds them by confirming a Thumb or ARM PC-relative load would read
        the word, not by matching the value.

        `extra` appends whole records after the last one, which is how a table
        gains a slot.  Nothing in the code bounds either index: the accessors
        read a **u16** index, multiply by the stride and add the base, with no
        compare in sight - 442 does not appear anywhere in the code region as
        an immediate or a literal.  So the ceiling on these tables is free
        space and whatever supplies the index, not the table.

        `relative` names record fields holding an offset from the table base.
        They are adjusted by the move; absolute pointers are left alone.  For
        encounters the tuple is empty.  For maps there is no safe default and
        the caller must pass one - see the note on TABLES.

        `wipe` fills the original with 0xFF, from `wipe_from` onwards.  As
        everywhere else here that is a control, not tidying: a relocation that
        missed a pointer still boots if the old table is readable.

        Returns (new base, report).
        """
        from ffta.core import literals
        spec = TABLES[which]
        base, stride, n = spec['base'], spec['stride'], spec['records']
        rel = spec['relative'] if relative is None else relative
        if rel is None:
            raise ValueError(
                "every field of a %s record is an offset from the table base, "
                "including ones nobody has decoded, so moving the table means "
                "rewriting values whose meaning is unknown. Pass `relative` "
                "explicitly if you have measured which fields they are."
                % which)
        for r in extra:
            if len(r) != stride:
                raise ValueError("a %s record must be exactly %d bytes, got %d"
                                 % (which, stride, len(r)))

        at_base, inside, rejected = literals.table_pointers(
            self.src, base, stride, n)
        if (len(at_base), len(inside)) != (spec['at_base'], spec['inside']):
            raise AssertionError(
                "expected %d pointer(s) to the %s base and %d into it, found "
                "%d and %d - the table has not been relocated"
                % (spec['at_base'], which, spec['inside'],
                   len(at_base), len(inside)))

        # from the image being built, not the source: an edit made to a record
        # before the move has to travel with it
        block = bytearray(self.buf[base - B:base - B + stride * n])
        block += b''.join(bytes(r) for r in extra)
        addr = self.next_free(4)
        delta = addr - base
        for i in range(len(block) // stride):
            for f in rel:
                o = i * stride + f
                v = struct.unpack_from('<I', block, o)[0]
                if v:
                    # the add wraps in 32 bits on the hardware too, so an
                    # offset that has to go "backwards" is a large unsigned
                    # number and still lands on the right byte
                    struct.pack_into('<I', block, o, (v - delta) & 0xFFFFFFFF)
        got = self.alloc(bytes(block), align=4)
        if got != addr:
            raise AssertionError("allocation moved: expected 0x%08X, got "
                                 "0x%08X" % (addr, got))
        for lit, v, _ in at_base + inside:
            self.repoint(lit, v + delta, expect=v)
        if wipe:
            # not from `base`: see wipe_from in TABLES
            lo = base + stride * spec['wipe_from']
            size = stride * (n - spec['wipe_from'])
            self.buf[lo - B:lo - B + size] = b'\xFF' * size
            self.log.append(('wipe', lo, size))
        if which == 'encounters':
            self.enc_base = addr
            self.enc_count = n - 1 + len(extra)
        else:
            # ids are one-based and travel in a u8
            self.map_count = min(n + len(extra), 0xFF)
        rep = {'base': addr, 'records': len(block) // stride,
               'added': len(extra), 'pointers': len(at_base) + len(inside),
               'at_base': len(at_base), 'inside': len(inside),
               'bytes': len(block), 'relative': len(rel)}
        self.log.append(('table', which, addr, rep['records']))
        return addr, rep

    def rebuild_dialogue(self, edits=None, wipe=False, new_banks=None):
        """Relocate the story dialogue archive, with messages of any length.

        This is the one that lifts the length ceiling on dialogue.  Writing a
        longer line changes its entry's offset, every later offset in its
        bank, and the bank offsets above that - so the archive is taken apart,
        re-packed around the new payload, dropped in free space, and found
        through the single literal 0x08009A88.

        `edits` is {(bank_slot, entry_slot): entry_bytes}, the flags word
        included, of any length.  Banks nobody edits are copied verbatim
        rather than rebuilt: bank 61 is reached as a message bank but is not
        one, and a structure nobody has decoded must not be re-serialised.
        See dlgarc.py.

        `wipe` fills the original archive with 0xFF afterwards.  That is a
        control, not housekeeping: with the original still readable, a wrong
        repoint boots and plays identically, so the relocation would prove
        nothing.  Wiping makes the repointed literal the only path to a line
        of text.

        Returns (new base address, report).
        """
        from ffta.strings import dlgarc
        base, literal = RELOCATABLE['dialogue']
        if self.u32(literal) != base:
            raise AssertionError(
                "the dialogue literal at 0x%08X holds 0x%08X, not 0x%08X"
                % (literal, self.u32(literal), base))
        block, rep = dlgarc.rebuild(self.src, base, dlgarc.END, edits,
                                    new_banks)
        addr = self.alloc(block, align=4)
        self.repoint(literal, addr, expect=base)
        if wipe:
            self.buf[base - B:dlgarc.END - B] = b'\xFF' * (dlgarc.END - base)
            self.log.append(('wipe', base, dlgarc.END - base))
        rep['base'] = addr
        self.log.append(('dialogue', addr, len(block), rep['grew']))
        return addr, rep

    # ------------------------------------------------------------- portraits

    def rebuild_portraits(self, edits=None, wipe=False):
        """Relocate the portrait archive; an edited portrait may be any size.

        `edits` is {portrait: 8bpp tile bytes}, the same length as the shipped
        tiles (the frame lists are not rewritten).  Other entries keep their
        bytes.  `wipe` fills the original with 0xFF, so a literal that was not
        repointed shows.  Returns the new base address.
        """
        from ffta.core.arcfmt import OffsetArchive
        edits = edits or {}
        arc = OffsetArchive(self.src, PORTRAITS)
        if arc.check() or arc.width != 4:
            raise AssertionError('the portrait archive is not as expected')
        starts = [arc.entry_offset(i) for i in range(arc.count)]
        ends = starts[1:] + [PORTRAITS_END - B]
        bad = [i for i in edits if not 0 <= i < arc.count]
        if bad:
            raise IndexError('no portrait %r' % bad)
        offs, blob = [], bytearray()
        for i, (lo, hi) in enumerate(zip(starts, ends)):
            if i in edits:
                old = decompress(self.src, lo)[0]
                if len(edits[i]) != len(old):
                    raise ValueError('portrait %d has %d bytes of tiles, not %d'
                                     % (i, len(old), len(edits[i])))
                entry = compress(edits[i])
                entry += b'\xFF' * (-len(entry) % 4)
            else:
                entry = self.src[lo:hi]
            offs.append(4 * arc.count + len(blob))
            blob += entry
        o = PORTRAITS - B
        block = (self.src[o:o + 4] + struct.pack('<%dI' % arc.count, *offs)
                 + bytes(blob))
        addr = self.alloc(block, align=4)
        for lit in PORTRAIT_LITERALS:
            self.repoint(lit, addr, expect=PORTRAITS)
        if wipe:
            size = PORTRAITS_END - PORTRAITS
            self.buf[o:o + size] = b'\xFF' * size
            self.log.append(('wipe', PORTRAITS, size))
        return addr

    # ------------------------------------------------------------- resources

    def set_tiles(self, map_index, raw):
        """Re-compress a map's tile graphics in place, or fail if it got bigger."""
        rel = self.u32(MAPS + map_index * MAP_REC)
        o = MAPS + rel
        typ = self.u8(o)
        start = o + (8 if typ == 0x22 else 4)
        _, old_len = decompress(self.buf, start - B)
        enc = compress(raw)
        if len(enc) > old_len:
            raise ValueError(
                "map %d: re-compressed tiles are %d bytes, the original stream "
                "is %d; tile data is reached by a table-relative offset, so it "
                "cannot be relocated without rebuilding the map archive"
                % (map_index, len(enc), old_len))
        self.write(start, enc + b'\xFF' * (old_len - len(enc)))
        self.log.append(('tiles', map_index, len(enc), old_len))

    # ---------------------------------------------------------------- output

    def result(self):
        if self._staged_units:
            raise RuntimeError("unit edits are staged; call commit_units() first")
        return bytes(self.buf)

    def patch(self, fmt='bps', metadata=b''):
        """Build a patch and verify it reproduces this build exactly."""
        if self._staged_units:
            raise RuntimeError("unit edits are staged; call commit_units() first")
        return _verify_patch(self.src, self.result(), fmt, metadata)

    def summary(self):
        used = self._next - self.start
        size = ARENA_END - self.start
        return ("%d edit(s); arena used %d of %d bytes (%.2f%%)"
                % (len(self.log), used, size, 100.0 * used / size))


if __name__ == '__main__':
    print(__doc__.strip().split('\n')[0])
    print('import RomBuilder from this module; see selftest.py for a worked edit.')
