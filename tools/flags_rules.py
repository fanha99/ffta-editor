"""Hand-read knowledge used by flags.py: the call sites whose number is not a
constant, and the ROM tables that hold flag numbers.

RULES[function] = (extra (space, number) pairs, note).  A function with an
empty list takes its number from data that flags.py reads itself (scripts,
missions, a table below); one with a list computes it, and the list is the
range worked out by reading the routine.  A call site that propagation cannot
resolve and that is not listed here is reported as unresolved.
"""
import struct

B = 0x08000000


def _each(space, lo, hi):
    return [(space, n) for n in range(lo, hi + 1)]


JOB_FLAGS = _each('flag', 0x05, 0x2E)           # job id 2..43, plus 3
AREA_WAIT = _each('flag', 0x581, 0x59E)         # 0x580 + location 1..30
TURF_VARS = _each('var', 21, 50)                # 20 + location 1..30

_OPERAND = ([], 'operand of a script instruction')
_MISSION = ([], 'from the mission record (see the mission rows)')
_DONE = ([], 'mission-done flag, 0x2FF + mission id')

RULES = {
    0x0800A1BC: _OPERAND, 0x0800A1D0: _OPERAND, 0x0800A1E4: _OPERAND,
    0x08122E90: _OPERAND, 0x08122EA8: _OPERAND, 0x08123ACC: _OPERAND,
    # missions
    0x080D0F74: _MISSION, 0x080D1E70: _MISSION,
    0x080CFD00: _MISSION,       # the conditions, inside 080CFCD0
    0x080480C8: _MISSION,       # the report screen repeats the effects
    0x08015858: _DONE, 0x08061804: _DONE, 0x080D2AD0: _DONE,
    0x080CE8A8: _DONE, 0x0804F5BC: _DONE, 0x0813B9F8: _DONE,  # id list 08529EE4
    # job unlock flags
    0x080C8A24: (JOB_FLAGS, 'job unlocked, job id + 3'),
    0x08061F54: (JOB_FLAGS, 'job unlocked, job id + 3'),
    0x080C9644: (JOB_FLAGS, 'job unlocked, job id + 3'),
    0x080CD364: (JOB_FLAGS, 'job unlocked, job id + 3'),
    # turf: the area is mission +0x02 bits 6..11, or the loop index
    0x080CFA48: (TURF_VARS, 'turf countdown of an area, var 20 + location'),
    0x080D2FD8: (TURF_VARS + AREA_WAIT, 'area waits to be freed'),
    0x080CFAD4: (_each('var', 27, 50) + _each('flag', 0x587, 0x59E),
                 'daily turf step, locations 7..30'),
    0x080D1218: (TURF_VARS, 'var 20 + location'),
    0x080CC8D0: (_each('var', 14, 18), 'town stock seen, per town'),
    # tables below
    0x0805FFF0: ([], 'rumour read marker, 0x500 | rumour id'),
    0x0806130C: ([], 'rumour read marker, 0x500 | rumour id'),
    0x080D1B80: ([], 'rumour conditions, table 085573F4'),
    0x080CE93C: ([], 'clan title table 08528556'),
}


def _split(n):
    return ('var', n - 0x600) if n > 0x5FF else ('flag', n)


def rumours(rom):
    """085573F4: {u8 id, u8, u16 need, u8 v, u16 until, u8 w}, records 1..126
    (func_080D1B80).  Row 127 is where the next data starts."""
    for i in range(1, 127):
        row = rom[0x5573F4 + 8 * i:][:8]
        if not row[0]:
            continue
        where = 'rumour %d' % i
        need, v = row[2] | row[3] << 8, row[4]
        until, w = row[5] | row[6] << 8, row[7]
        if need:
            space, n = _split(need)
            text = ('needs >= %d' % v if space == 'var'
                    else {0: 'needs clear', 1: 'needs set'}.get(v, 'no test'))
            yield space, n, 'read', where, text
        if until:
            space, n = _split(until)
            text = ('dropped once >= %d' % w if space == 'var'
                    else {1: 'dropped once set',
                          0: 'dropped while clear'}.get(w, 'no test'))
            yield space, n, 'read', where, text
        yield 'flag', 0x500 | row[0], 'write', where, 'set when read'
        yield 'flag', 0x500 | row[0], 'read', where, 'marked new until read'


def clan_titles(rom):
    """08528556: 16-byte rows 1..64, u16 +0x0E a flag that must be set
    (func_080CE93C)."""
    for i in range(1, 65):
        n = struct.unpack_from('<H', rom, 0x528556 + 16 * i + 14)[0]
        if n:
            yield 'flag', n, 'read', 'clan title %d' % i, 'needs set'


TABLES = [rumours, clan_titles]
