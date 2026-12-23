"""Numbers a routine holds in its instructions: how many particle objects and
sounds it asks for, how long it waits, how far it lifts a picture.  A module
declares each as `Num(address)` of the instruction; the players read it from
the image they are given, `dump` lists them in DIR/numbers.tsv and `apply`
writes an edited one back into its instruction.
"""
import csv
import os
import struct

B = 0x08000000
MOVS, SUBS = 0b00100, 0b00111       # movs rd,#n ; subs rd,#n
COLUMNS = ['address', 'value', 'animations', 'what']


class Num:
    """The immediate of the instruction at `address`.  That of a `subs` is
    read as negative.  `least` and `most` bound an edit."""

    def __init__(self, address, least=1, most=255):
        self.address, self.least, self.most = address, least, most

    def __call__(self, rom):
        h = struct.unpack_from('<H', rom, self.address - B)[0]
        if h >> 11 == SUBS:
            return -(h & 255)
        if h >> 11 != MOVS:
            raise ValueError('0x%08X holds no number' % self.address)
        return h & 255


def declared():
    """[(Num, animations, what)] of every module that has any."""
    from ffta.gfx.spells import plain, timed
    found = {}
    for num, animation, what in timed.numbers() + plain.numbers():
        one = found.setdefault(num.address, (num, [], []))
        if animation not in one[1]:
            one[1].append(animation)
        if what not in one[2]:
            one[2].append(what)
    return [(found[a][0], found[a][1], ', '.join(found[a][2]))
            for a in sorted(found)]


def dump(rom, outdir):
    with open(os.path.join(outdir, 'numbers.tsv'), 'w', encoding='utf-8',
              newline='') as f:
        w = csv.writer(f, delimiter='\t', lineterminator='\n')
        w.writerow(COLUMNS)
        w.writerows(['0x%08X' % num.address, num(rom),
                     ' '.join(map(str, animations)), what]
                    for num, animations, what in declared())


def apply(builder, path):
    """Write the changed values of `path`.  Returns how many."""
    known = {num.address: num for num, _, _ in declared()}
    total, seen = 0, set()
    with open(path, encoding='utf-8-sig', newline='') as f:
        for line, row in enumerate(csv.DictReader(f, delimiter='\t'), 2):
            try:
                address = int(row['address'], 0)
                if address not in known:
                    raise ValueError('0x%08X is not a number of a spell'
                                     % address)
                if address in seen:
                    raise ValueError('the number appears twice')
                seen.add(address)
                num = known[address]
                old, new = num(builder.src), int(row['value'])
                if new == old:
                    continue
                h = struct.unpack_from('<H', builder.src, address - B)[0]
                imm = -new if h >> 11 == SUBS else new
                if not num.least <= imm <= num.most:
                    raise ValueError('the value must be %d..%d'
                                     % ((-num.most, -num.least)
                                        if h >> 11 == SUBS
                                        else (num.least, num.most)))
                builder.write(address, struct.pack('<H', h & 0xFF00 | imm))
                total += 1
            except (ValueError, KeyError, TypeError) as e:
                raise SystemExit('%s line %d: %s' % (path, line, e))
    return total
