"""Battle numbers the game holds in instructions or in tables of four bytes:
stats/battle_numbers.tsv (name, value, what).

The values are read from the ROM.  A row is written only when it differs from
the image, and only where the instruction or pointer expected is."""
import os
import struct

from ffta.core import files
from ffta.core.build import B

FILE = 'battle_numbers.tsv'
COLUMNS = ['name', 'value', 'what']
# the high byte of a Thumb instruction with an 8-bit immediate, by register
MOV, CMP, ADD, SUB = 0x20, 0x28, 0x30, 0x38
# the facings of a table of four, in the order func_0812C700 numbers them
FACINGS = ('front', 'side_a', 'side_b', 'back')


class Immediate:
    """An 8-bit immediate at one or more sites; the instruction holds the
    value less the site's `bias`."""
    count = 1

    def __init__(self, sites, least, most, what):
        self.sites = [(s + (0,))[:3] for s in sites]
        self.least, self.most, self.what = least, most, what

    def read(self, rom):
        found = set()
        for high, at, bias in self.sites:
            if rom[at - B + 1] != high:
                return None
            found.add(rom[at - B] + bias)
        return [found.pop()] if len(found) == 1 else None

    def writes(self, values):
        return [(at, bytes([values[0] - bias]))
                for _, at, bias in self.sites]


class Shifted:
    """`movs rd, #v` then `lsls rd, rd, #n`: a number in 16.16 fixed point.
    A changed one is written as `v` shifted by 16."""
    count = 1

    def __init__(self, register, mov, lsls, least, most, what):
        self.register, self.mov, self.lsls = register, mov, lsls
        self.least, self.most, self.what = least, most, what

    def read(self, rom):
        first = struct.unpack_from('<H', rom, self.mov - B)[0]
        second = struct.unpack_from('<H', rom, self.lsls - B)[0]
        # lsls rd, rd, #n: 00000 nnnnn ddd ddd
        if first >> 8 != MOV + self.register or second >> 11 \
                or second & 0x3F != self.register * 9:
            return None
        fixed = (first & 0xFF) << (second >> 6)
        return None if fixed & 0xFFFF else [fixed >> 16]

    def writes(self, values):
        return [(self.mov, bytes([values[0]])),
                (self.lsls, struct.pack('<H', 16 << 6 | self.register * 9))]


class ShiftCount:
    """The count of `lsrs r0, r0, #n`."""
    count = 1
    SAME = 0x0800           # lsrs r0, r0, #0, whose count means 32

    def __init__(self, at, least, most, what):
        self.at, self.least, self.most, self.what = at, least, most, what

    def read(self, rom):
        word = struct.unpack_from('<H', rom, self.at - B)[0]
        n = (word - self.SAME) >> 6
        fits = word & 0xF83F == self.SAME and n
        return [n] if fits else None

    def writes(self, values):
        return [(self.at, struct.pack('<H', self.SAME | values[0] << 6))]


class Facing:
    """Four signed bytes, one a facing, that `pointer` leads the code to."""
    count = len(FACINGS)

    def __init__(self, table, pointer, least, most, what):
        self.table, self.pointer = table, pointer
        self.least, self.most, self.what = least, most, what

    def read(self, rom):
        if struct.unpack_from('<I', rom, self.pointer - B)[0] != self.table:
            return None
        return list(struct.unpack_from('<4b', rom, self.table - B))

    def writes(self, values):
        return [(self.table, struct.pack('<4b', *values))]


NUMBERS = {
    'accuracy_concentrate': Immediate(
        [(MOV, 0x0812C61E)], 0, 255, 'accuracy added by Concentrate'),
    'accuracy_turbo_mp': Immediate(
        [(MOV, 0x0812C62C)], 0, 255, 'accuracy added by Turbo MP'),
    'accuracy_target_blind': Immediate(
        [(SUB + 5, 0x0812C648)], 0, 255,
        'accuracy added against a blind target'),
    'accuracy_target_confused': Immediate(
        [(SUB + 5, 0x0812C656)], 0, 255,
        'accuracy added against a confused target'),
    'accuracy_attacker_blind': Immediate(
        [(ADD + 5, 0x0812C664)], 0, 255,
        'accuracy taken from a blind attacker'),
    'status_concentrate': Immediate(
        [(MOV, 0x0812D1C6)], 0, 255, 'status chance added by Concentrate'),
    'status_turbo_mp': Immediate(
        [(MOV, 0x0812D1D4)], 0, 255, 'status chance added by Turbo MP'),
    'facing_evade_divisor': Facing(
        0x083A8444, 0x0812C8D8, 1, 127,
        'evasion is divided by this: front, side, other side, back'),
    'facing_status_resist': Facing(
        0x083A8448, 0x0812D2EC, -128, 127,
        'added to status resistance: front, side, other side, back'),
    # func_080C9B8C (level up), func_0812E5B4 (EXP gained) and the result
    'level_cap': Immediate(
        [(CMP, 0x080C9BAA), (MOV, 0x080C9BAE), (CMP, 0x0812E672, 1),
         (CMP, 0x08133120, 1)], 1, 99, 'highest level'),
    'exp_base': Shifted(
        0, 0x0812E652, 0x0812E654, 0, 100,
        'EXP against a unit of the same level'),
    'exp_least': Immediate(
        [(MOV + 5, 0x0812E65E)], 0, 100, 'least EXP gained'),
    'exp_most': Immediate(
        [(CMP, 0x0812E664), (MOV + 5, 0x0812E668)], 1, 100,
        'most EXP gained'),
    'mission_fee_step': Immediate(
        [(MOV, 0x080CE80C)], 1, 255, 'gil of one step of a mission fee'),
    'mp_per_turn': Shifted(
        3, 0x08093096, 0x08093098, 0, 255, 'MP got back each turn'),
    'half_hp_shift': ShiftCount(
        0x08131A6A, 1, 8, 'power of effect 15: max HP halved this many times'),
}


def text_of(values):
    return ' '.join(map(str, values))


def parse(name, text):
    """[values] of a cell of row `name`; ValueError with the allowed range."""
    number = NUMBERS[name]
    values = [int(x, 0) for x in str(text).split()]
    if len(values) != number.count or not all(
            number.least <= v <= number.most for v in values):
        raise ValueError('%s%d..%d' % (
            '%d x ' % number.count if number.count > 1 else '',
            number.least, number.most))
    return values


def rows(rom):
    """The sheet's rows as the image has them; a number whose instruction
    differs has none."""
    found = ((name, n.read(rom), n.what) for name, n in NUMBERS.items())
    return [{'name': name, 'value': text_of(values), 'what': what}
            for name, values, what in found if values is not None]


def export(rom, folder):
    """Write folder/battle_numbers.tsv."""
    os.makedirs(folder, exist_ok=True)
    found = rows(rom)
    with open(os.path.join(folder, FILE), 'w', encoding='utf-8',
              newline='') as f:
        f.writelines('\t'.join(row[c] for c in COLUMNS) + '\n'
                     for row in [dict(zip(COLUMNS, COLUMNS))] + found)
    return len(found)


def apply(b, folder):
    """Write the changed numbers of folder/battle_numbers.tsv."""
    rom = bytes(b.buf)
    for row in files.read(os.path.join(folder, FILE)):
        name, text = row.get('name'), row.get('value')
        if name not in NUMBERS or not text:
            continue
        number = NUMBERS[name]
        was = number.read(rom)
        if was is not None and text.strip() == text_of(was):
            continue
        try:
            values = parse(name, text)
        except ValueError as e:
            raise SystemExit('%s: %s is %s' % (FILE, name, e))
        if values == was:
            continue
        if was is None:
            raise SystemExit('%s: %s: the game\'s instruction is not the one '
                             'expected' % (FILE, name))
        for at, data in number.writes(values):
            b.write(at, data)
