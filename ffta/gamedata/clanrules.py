"""The numbers the game's code holds about the player's clan, as
clan/rules.tsv: New Game's seed and its generator, the names of generic
units, the story units and their flags.

    clanrules.dump(rom, path)    clanrules.apply(builder, path)

Each row is one number, held by one or more instructions.  A build writes only
the rows that differ from the ROM, into those instructions.
docs/formats/save.md, "The clan's numbers".
"""
import csv
import struct

B = 0x08000000
COLUMNS = ('id', 'value', 'what')

# kinds of site: the address is of the instruction
MOV, CMP = 4, 5                 # Thumb movs/cmp rd,#imm8: the top five bits
SHIFT = 'shift'                 # movs rd,#a then lsls rd,rd,#n
LIT = 'lit'                     # ldr rd,[pc,#..]: the pool word


def _row(name, what, low, high, sites, plus=0):
    return name, (what, low, high, sites, plus)


RULES = dict([
    _row('new_game_seed', 'the seed New Game gives the generator before it '
         'makes the clan (0 to 255)', 0, 255, [(0x08009798, MOV)]),
    _row('rand_multiplier', 'the generator: state * this + rand_increment '
         '(the whole game rolls with it)', 0, 0xFFFFFFFF,
         [(0x08002808, LIT), (0x08002846, LIT)]),
    _row('rand_increment', 'the generator: what is added', 0, 0xFFFFFFFF,
         [(0x0800280C, LIT), (0x0800284C, LIT), (0x08002858, LIT),
          (0x0800286E, LIT)]),
    _row('name_tries', 'rolls for a generic name no unit has yet; the last '
         'stands', 1, 256, [(0x080C9E0C, MOV)], plus=1),
    _row('human_name_first', 'first people name of races 1 to 3', 0, 255,
         [(0x080C9E50, MOV)]),
    _row('human_name_count', 'how many names they have', 1, 1023,
         [(0x080C9E52, SHIFT)]),
    _row('viera_name_first', 'first people name of race 4', 0, 1023,
         [(0x080C9E48, SHIFT)]),
    _row('viera_name_count', 'how many names race 4 has', 1, 255,
         [(0x080C9E4C, MOV)]),
    _row('other_name_first', 'first people name of races 5 and up', 0, 1023,
         [(0x080C9E3C, SHIFT)]),
    _row('other_name_count', 'how many names they have', 1, 255,
         [(0x080C9E40, MOV)]),
    _row('marche_combo', "the learn-list entry New Game sets as Marche's "
         'combo', 0, 255, [(0x080CA066, MOV)]),
    _row('twin_race', 'the race that has one ability in two jobs', 0, 255,
         [(0x080CD62E, CMP), (0x080CD21E, CMP)]),
    _row('twin_entry_a', "that race's learn-list entry, one of the two", 0,
         255, [(0x080CD632, CMP), (0x080CD63E, MOV), (0x080CD222, CMP),
               (0x080CD23C, MOV)]),
    _row('twin_entry_b', 'the other of the two', 0, 255,
         [(0x080CD636, MOV), (0x080CD63A, CMP), (0x080CD22A, MOV),
          (0x080CD234, CMP)]),
] + [
    _row('select_skips_%d' % (i + 1), 'a special unit select_unit 254 passes '
         'over', 0, 255, [(at, CMP)])
    for i, at in enumerate((0x0812268E, 0x08122692, 0x08122696, 0x0812269A,
                            0x0812269E))
] + [
    _row('flag_in_clan_%d' % unit, 'story flag set while special unit %d is '
         'in the clan (scripts test it: change them too)' % unit, 1, 0x5FF,
         [(join, kind), (leave, kind)])
    for unit, join, leave, kind in (
        (10, 0x0808080A, 0x08086EE2, SHIFT), (9, 0x08080810, 0x08086EE8, LIT),
        (4, 0x08080818, 0x08086EF0, LIT), (12, 0x08080820, 0x08086EF8, LIT),
        (94, 0x08080830, 0x08086F08, SHIFT))
] + [
    _row('flag_clan_experience', 'story flag without which a mission trains '
         'no clan (event 18 sets 515)', 1, 0x5FF, [(0x08049436, LIT)]),
    _row('flag_no_bag', "story flag with which equipping leaves the bag's "
         'counts alone', 1, 255, [(0x080CB086, MOV)]),
])
PEOPLE = 725                    # names a generic unit can be given


def _half(buf, address):
    return struct.unpack_from('<H', buf, address - B)[0]


def _pool(buf, address):
    """Where the `ldr` at `address` reads its word."""
    half = _half(buf, address)
    if half >> 11 != 9:
        raise ValueError('0x%08X is not the load expected there' % address)
    return ((address + 4) & ~3) + (half & 0xFF) * 4


def _get(buf, address, kind):
    half = _half(buf, address)
    if kind == LIT:
        return struct.unpack_from('<I', buf, _pool(buf, address) - B)[0]
    if kind == SHIFT:
        then = _half(buf, address + 2)
        if half >> 11 == MOV and then >> 11 == 0:
            return (half & 0xFF) << (then >> 6 & 31)
    elif half >> 11 == kind:
        return half & 0xFF
    raise ValueError('0x%08X is not the instruction expected there' % address)


def value(buf, name):
    """The number of row `name` in an image."""
    what, low, high, sites, plus = RULES[name]
    found = {_get(buf, at, kind) for at, kind in sites}
    if len(found) != 1:
        raise ValueError('%s: its instructions disagree: %s'
                         % (name, sorted(found)))
    return found.pop() + plus


def read(rom):
    """{id: value} of every row."""
    return {name: value(rom, name) for name in RULES}


def dump(rom, path):
    with open(path, 'w', encoding='utf-8', newline='') as f:
        w = csv.writer(f, delimiter='\t', lineterminator='\n',
                       quoting=csv.QUOTE_NONE)
        w.writerow(COLUMNS)
        for name, rule in RULES.items():
            w.writerow((name, value(rom, name), rule[0]))


def _put(builder, address, kind, number):
    buf = builder.buf
    if kind == LIT:
        builder.write(_pool(buf, address), struct.pack('<I', number))
        return
    half = _half(buf, address)
    if kind != SHIFT:
        builder.write(address, struct.pack('<H', half & 0xFF00 | number))
        return
    then = _half(buf, address + 2)
    old = then >> 6 & 31
    for shift in [old] + list(range(32)):
        if number >> shift <= 255 and number >> shift << shift == number:
            builder.write(address, struct.pack(
                '<HH', half & 0xFF00 | number >> shift,
                then & ~(31 << 6) | shift << 6))
            return
    raise ValueError('%d is not a number this instruction can make (8 bits, '
                     'shifted left)' % number)


def apply(builder, path):
    """Write the rows that differ from the ROM.  Returns how many."""
    wanted = {}
    with open(path, encoding='utf-8-sig', newline='') as f:
        rows = csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE)
        for line, row in enumerate(rows, 2):
            try:
                name = row['id']
                if name not in RULES:
                    raise ValueError('there is no rule %r' % name)
                if name in wanted:
                    raise ValueError('%s appears twice' % name)
                number = int(row['value'], 0)
                low, high = RULES[name][1:3]
                if number != value(builder.src, name) \
                        and not low <= number <= high:
                    raise ValueError('%s is %d..%d, not %d'
                                     % (name, low, high, number))
                wanted[name] = number
            except (ValueError, KeyError, TypeError) as e:
                raise ValueError('%s line %d: %s' % (path, line, e))
    for race in ('human', 'viera', 'other'):
        names = [race + '_name_first', race + '_name_count']
        first, count = (wanted.get(n, value(builder.src, n)) for n in names)
        if first + count > PEOPLE:
            raise ValueError('%s: %s names end past the %d there are'
                             % (path, race, PEOPLE))
    total = 0
    for name, number in wanted.items():
        if number == value(builder.src, name):
            continue
        sites, plus = RULES[name][3:]
        try:
            for at, kind in sites:
                _put(builder, at, kind, number - plus)
        except ValueError as e:
            raise ValueError('%s: %s: %s' % (path, name, e))
        total += 1
    return total
