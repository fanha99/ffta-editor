"""Where the stats tables are in an image, shipped or modded.

The game has no directory of its data: each table's address is written into the
code wherever it is read.  `locate` follows one such word per table, so a table
that a build (ours or another tool's) has moved is read where the game reads
it.  `check` compares every such word against the original ROM.

How many records a table has is in the code for jobs and items only.  A build
that adds records therefore also writes the counts after MAGIC in free space;
the game never reads them.
"""
import struct

from ffta.core.literals import pointers_to
from ffta.gamedata import newitems
from ffta.gamedata.abilities import ABILITY_COUNT
from ffta.gamedata.items import ITEM_COUNT
from ffta.gamedata.jobs import COUNT as JOB_COUNT
from ffta.gamedata.specials import END as SPECIAL_END

B = 0x08000000
MAGIC = b'FFTAIDX1'
BLOCK = struct.Struct('<4H')        # jobs, abilities, new items, specials end
JOB_LIMIT = 0x080C952A      # `cmp r6, #last job` of the job-by-ability search

# table -> (a code word that holds its address, what it adds to the address)
ANCHORS = {
    'jobs': (0x080C8598, 0),
    'abilities': (0x08023320, 0),
    'items': (0x0802B2A0, 0),
    'missions': (0x080197AC, 0),
    'specials': (0x08071768, 0),
    'recruits': (0x080D249C, 0),
    'clan_levels': (0x080495C0, 0),
    'clan_gifts': (0x080469B0, 0),
    'grants': (0x08049154, 0),
    'combos': (0x0812E19C, 0),
    'thrown_items': (0x080D2FB4, 0),
}


def _word(rom, address):
    return struct.unpack_from('<I', rom, address - B)[0]


def address(rom, table):
    """Where the game reads `table` in this image."""
    literal, offset = ANCHORS[table]
    at = _word(rom, literal) - offset
    if not B <= at < B + len(rom):
        raise ValueError('%s: the word at %08X is no longer a pointer to the '
                         'table' % (table, literal))
    return at


def noted(rom):
    """The counts the last build of this image wrote, or None."""
    at = rom.rfind(MAGIC)
    if at < 0:
        return None
    return BLOCK.unpack_from(rom, at + len(MAGIC))


def note(builder):
    """Record on a RomBuilder how many records its tables now have."""
    builder.alloc(MAGIC + BLOCK.pack(builder.job_end, builder.ability_end,
                                     builder.new_items, builder.special_end))


def counts(rom):
    """({table: records it has}, [what could not be told]) for the four tables
    that can grow.  `items` counts the game's own ids; new ones are apart."""
    out = {'jobs': rom[JOB_LIMIT - B] + 1, 'abilities': ABILITY_COUNT,
           'items': ITEM_COUNT, 'specials': SPECIAL_END}
    doubt = []
    said = noted(rom)
    if said:
        jobs, out['abilities'], _, out['specials'] = said
        if jobs != out['jobs']:
            doubt.append('jobs: the code stops at %d, the note says %d'
                         % (out['jobs'], jobs))
    else:
        for table, shipped in (('abilities', 0x0855187C),
                               ('specials', 0x085273D8)):
            if address(rom, table) != shipped:
                doubt.append('%s: the table has moved and nothing says how '
                             'long it is; reading %d' % (table, out[table]))
    return out, doubt


def new_items(rom):
    """The game ids of the items added to this image."""
    if rom[newitems.COUNT_CMP - B] << 1 == ITEM_COUNT:
        return []
    said = noted(rom)
    if said:
        return list(newitems.IDS[:said[2]])
    base = address(rom, 'items') - B
    return [i for i in newitems.IDS if any(rom[base + i * 0x20:base + i * 0x20 + 0x20])]


def check(rom, original, tables):
    """Problems in following the pointers: [str].  `original` is the shipped
    ROM and `tables` {name: (address there, stride, count)}."""
    out = []
    for name, (base, stride, count) in tables.items():
        # a table may start inside another's span (the special units are
        # counted from two records before their first, inside the combos)
        end = min([base + stride * count]
                  + [other for other, _, _ in tables.values()
                     if base < other < base + stride * count])
        sites = [(a, v - base) for a, v, _ in
                 pointers_to(original, base, end)[0]
                 if v != newitems.BY_ID]
        moved = address(rom, name) - base
        for literal, offset in sites:
            got = _word(rom, literal)
            if got != base + offset + moved:
                out.append('%s: %08X holds %08X, not %08X'
                           % (name, literal, got, base + offset + moved))
    return out
