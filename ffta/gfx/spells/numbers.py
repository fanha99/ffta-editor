"""Numbers a routine holds in its instructions: how many particle objects and
sounds it asks for, how long it waits, how far it lifts a picture.  A module
declares each as `Num(address, ...)` of the instructions that hold it, in the
table of `timed.py` or `plain.py` or as an attribute of its player.  The
players read it from the image they are given, `dump` lists them in
DIR/numbers.tsv and `apply` writes an edited one back into its instructions.
A number that is data of the routine, not an immediate, is a `Num` with its
`code`.

A number with no known place in the ROM is an `Own`: the player's only.  They
are in DIR/player.tsv, which `use` reads and a build ignores.
"""
import contextlib
import csv
import importlib
import os
import pkgutil
import struct

B = 0x08000000
MOVS, CMP, ADDS, SUBS = 0b00100, 0b00101, 0b00110, 0b00111
COLUMNS = ['address', 'value', 'animations', 'what']


class Num:
    """The immediate of the instruction at `address`, the same as that of
    every instruction of `also`.  That of a `subs` is read as negative, or
    with `taken` as what is taken off; with `shift` the routine shifts it left
    by that.  With a struct `code` the number is that data at `address`.
    `least` and `most` bound an edit."""

    def __init__(self, address, *also, what='', taken=False, least=1,
                 most=255, code=None, shift=0):
        self.addresses = (address,) + also
        self.address, self.what, self.taken = address, what, taken
        self.least, self.most = least, most
        self.code, self.shift = code, shift

    def sign(self, rom):
        if self.code:
            return 1
        h = struct.unpack_from('<H', rom, self.address - B)[0]
        if h >> 11 not in (MOVS, CMP, ADDS, SUBS):
            raise ValueError('0x%08X holds no number' % self.address)
        return -1 if h >> 11 == SUBS and not self.taken else 1

    def __call__(self, rom):
        if self.code:
            return struct.unpack_from('<' + self.code, rom,
                                      self.address - B)[0]
        return self.sign(rom) * (
            (struct.unpack_from('<H', rom, self.address - B)[0] & 255)
            << self.shift)

    def packed(self, rom, at, new):
        """The bytes at `at` with the number `new` in them."""
        if self.code:
            return struct.pack('<' + self.code, new)
        imm, rest = divmod(self.sign(rom) * new, 1 << self.shift)
        if rest:
            raise ValueError('the value must be a multiple of %d'
                             % (1 << self.shift))
        h = struct.unpack_from('<H', rom, at - B)[0]
        return struct.pack('<H', h & 0xFF00 | imm)


class Own:
    """A number of the player's own, `name` in DIR/player.tsv."""

    def __init__(self, name, value, what, least=0, most=255):
        self.name, self.value, self.what = name, value, what
        self.least, self.most = least, most
        OWN[name] = self

    def __call__(self):
        return _instead.get(self.name, _mine.get(self.name, self.value))


OWN = {}
_mine = {}
_instead = {}


@contextlib.contextmanager
def instead(values):
    """`values`, {name of an Own: number}, in place of the player's numbers
    until the block is left."""
    unknown = set(values) - set(OWN)
    if unknown:
        raise KeyError(', '.join(sorted(unknown)))
    before = dict(_instead)
    _instead.update(values)
    try:
        yield
    finally:
        _instead.clear()
        _instead.update(before)


def given(name):
    """The number `instead` has put in place of `name`, or None."""
    return _instead.get(name)


def use(path=None):
    """Take the player's numbers from `path`, a player.tsv; without one, or
    when it is not there, as shipped."""
    _mine.clear()
    if not path or not os.path.exists(path):
        return
    _modules()
    found = {}
    with open(path, encoding='utf-8-sig', newline='') as f:
        rows = csv.DictReader((x for x in f if not x.startswith('#')),
                              delimiter='\t')
        for row in rows:
            try:
                one, value = OWN[row['name']], int(row['value'], 0)
                if not one.least <= value <= one.most:
                    raise ValueError('the value must be %d..%d'
                                     % (one.least, one.most))
                found[one.name] = value
            except KeyError as e:
                raise ValueError('%s: %s is not a number of the player'
                                 % (path, e))
            except (ValueError, TypeError) as e:
                raise ValueError('%s: %s: %s' % (path, row.get('name'), e))
    _mine.update(found)


def read(rom, value):
    """`value`, a Num, an Own or a tuple that may hold some, as it is now."""
    if isinstance(value, Own):
        return value()
    if isinstance(value, Num):
        return value(rom)
    if isinstance(value, tuple):
        return tuple(read(rom, v) for v in value)
    return value


def has(value):
    if isinstance(value, tuple):
        return any(map(has, value))
    return isinstance(value, (Num, Own))


def _flat(value):
    if isinstance(value, tuple):
        for v in value:
            yield from _flat(v)
    elif isinstance(value, Num):
        yield value


def _modules():
    """Every module of the players, imported."""
    from ffta.gfx import spell, spells
    return [spell] + [
        importlib.import_module('ffta.gfx.spells.' + found.name)
        for found in pkgutil.iter_modules(spells.__path__)
        if found.name != '__main__']


def _players():
    """[(Num, animation or clip, what)] of the players' attributes."""
    from ffta.gfx import spells
    played = {}
    for animation, (module, name) in spells._FILES.items():
        played.setdefault((module, name), []).append(animation)
    out = []
    for module in _modules()[1:]:
        for name, cls in vars(module).items():
            if not isinstance(cls, type) or cls.__module__ != module.__name__:
                continue
            for attribute, value in vars(cls).items():
                for num in _flat(value):
                    short = module.__name__.split('.')[-1]
                    for a in played.get((short, name), [
                            'units' if short == 'units' else 'scene']):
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
    _modules()
    with open(os.path.join(outdir, 'player.tsv'), 'w', encoding='utf-8',
              newline='\n') as f:
        f.write('# The player\'s only: no known place in the ROM, so a build '
                'ignores this file.\n')
        f.write('name\tvalue\twhat\n')
        f.writelines('%s\t%d\t%s\n' % (one.name, one.value, one.what)
                     for _, one in sorted(OWN.items()))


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
                most = min(num.most, sign * old) if what.endswith(
                    'count') else num.most
                if not num.least <= sign * new <= most:
                    raise ValueError('the value must be %d..%d' % tuple(
                        sorted((sign * num.least, sign * most))))
                for at in num.addresses:
                    builder.write(at, num.packed(builder.src, at, new))
                total += 1
            except (ValueError, KeyError, TypeError) as e:
                raise SystemExit('%s line %d: %s' % (path, line, e))
    return total
