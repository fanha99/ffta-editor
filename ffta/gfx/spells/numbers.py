"""Numbers a routine holds in its instructions: how many particle objects and
sounds it asks for, how long it waits, how far it lifts a picture.  A module
declares each as `Num(address, ...)` of the instructions that hold it, in the
table of `timed.py` or `plain.py` or as an attribute of its player.  The
players read it from the image they are given, `dump` lists them in
DIR/numbers.tsv and `apply` writes an edited one back into its instructions.
"""
import csv
import importlib
import os
import pkgutil
import struct

B = 0x08000000
MOVS, SUBS = 0b00100, 0b00111       # movs rd,#n ; subs rd,#n
COLUMNS = ['address', 'value', 'animations', 'what']


class Num:
    """The immediate of the instruction at `address`, the same as that of
    every instruction of `also`.  That of a `subs` is read as negative, or
    with `taken` as what is taken off.  `least` and `most` bound an edit."""

    def __init__(self, address, *also, what='', taken=False, least=1,
                 most=255):
        self.addresses = (address,) + also
        self.address, self.what, self.taken = address, what, taken
        self.least, self.most = least, most

    def sign(self, rom):
        h = struct.unpack_from('<H', rom, self.address - B)[0]
        if h >> 11 not in (MOVS, SUBS):
            raise ValueError('0x%08X holds no number' % self.address)
        return -1 if h >> 11 == SUBS and not self.taken else 1

    def __call__(self, rom):
        return self.sign(rom) * (
            struct.unpack_from('<H', rom, self.address - B)[0] & 255)


def read(rom, value):
    """`value`, a Num or a tuple that may hold some, as `rom` has it."""
    if isinstance(value, Num):
        return value(rom)
    if isinstance(value, tuple):
        return tuple(read(rom, v) for v in value)
    return value


def has(value):
    if isinstance(value, tuple):
        return any(map(has, value))
    return isinstance(value, Num)


def _flat(value):
    if isinstance(value, tuple):
        for v in value:
            yield from _flat(v)
    elif isinstance(value, Num):
        yield value


def _players():
    """[(Num, animation or clip, what)] of the players' attributes."""
    from ffta.gfx import spells
    played = {}
    for animation, (module, name) in spells._FILES.items():
        played.setdefault((module, name), []).append(animation)
    out = []
    for found in pkgutil.iter_modules(spells.__path__):
        if found.name == '__main__':
            continue
        module = importlib.import_module('ffta.gfx.spells.' + found.name)
        for name, cls in vars(module).items():
            if not isinstance(cls, type) or cls.__module__ != module.__name__:
                continue
            for attribute, value in vars(cls).items():
                for num in _flat(value):
                    for a in played.get((found.name, name), ['scene']):
                        out.append((num, a, num.what or attribute.lower()))
    return out


def declared():
    """[(Num, animations, what)] of every module that has any."""
    from ffta.gfx.spells import plain, timed
    found = {}
    for num, animation, what in (timed.numbers() + plain.numbers()
                                 + _players()):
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
    known = {num.address: (num, what) for num, _, what in declared()}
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
                num, what = known[address]
                old, new = num(builder.src), int(row['value'])
                if new == old:
                    continue
                sign = num.sign(builder.src)
                # a table holds no more than the routine asks for
                most = min(num.most, sign * old) if what.endswith(
                    'count') else num.most
                if not num.least <= sign * new <= most:
                    raise ValueError('the value must be %d..%d' % tuple(
                        sorted((sign * num.least, sign * most))))
                for at in num.addresses:
                    h = struct.unpack_from('<H', builder.src, at - B)[0]
                    builder.write(at, struct.pack('<H',
                                                  h & 0xFF00 | sign * new))
                total += 1
            except (ValueError, KeyError, TypeError) as e:
                raise SystemExit('%s line %d: %s' % (path, line, e))
    return total
