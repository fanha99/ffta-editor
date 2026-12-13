#!/usr/bin/env python3
"""Read, check, edit and create FFTA (US) battery saves.

    python tools/savefile.py check SAV
    python tools/savefile.py info  SAV [--rom ROM]
    python tools/savefile.py set   SAV OUT [--slot N] [--money N]
                                   [--unit I.field=V] [--item ID=QTY]
                                   [--card I=ID] [--poke OFF=HEX]
    python tools/savefile.py newgame ROM OUT.sav --recomp PATH [--frame N]

`check` exits 1 if the file holds no save, or if the newest copy of any slot
fails its checksum.  `set` never writes over its input.

The layout
----------
64 KiB of flash, 16 sectors of 0x1000.  A save is four sectors, in any order.
The first of them begins with a header:

    +0x00  "FFTEX000" (the game copies 10 bytes: a '0' and a NUL follow)
    +0x08  u32  save counter; the highest one per slot wins
    +0x0C  u32  CRC-32 (the common one, as zlib.crc32)
    +0x10  u8   slot: 0, 1, or 2 for the battle save
    +0x12  u8x4 the sector holding each of the four quarters, in order

The four quarters, concatenated, are a copy of EWRAM from 0x02000000.  The CRC
covers the first 0x2FC4 bytes (slots 0, 1) or 0x3CA8 (slot 2), computed with
+0x0C..+0x0F and +0x12..+0x16 zeroed.  Read from the writer (0x0813B2A8),
loader (0x0813B57C), scanner (0x0813AE30) and CRC routine (0x0813ADF0), and
matched against a file the game wrote itself (`newgame`).

`newgame`
---------
The emulator used here cannot write its save back out.  So this builds a copy
of the ROM with a small hook: on L+R+Select it calls the game's own save
routine for slot 0, then draws the whole flash chip on screen, 15 bits to a
pixel.  The frame is decoded back into the file.  Every byte of the save,
header and checksum included, is written by the game.
"""
import argparse
import os
import struct
import subprocess
import sys
import tempfile
import zlib

MAGIC = b'FFTEX000'
SECTOR = 0x1000
SECTORS = 16
SIZE = SECTOR * SECTORS
SLOT_SIZE = {0: 0x2FC4, 1: 0x2FC4, 2: 0x3CA8}

UNIT, UNIT_STRIDE, UNIT_COUNT = 0x80, 0x108, 24
ITEMS, ITEM_SLOTS = 0x1940, 361
MONEY = 0x1F64
CARDS, CARD_COUNT = 0x1F3C, 20
MARCHE_NAME, CLAN_NAME = 0x1F1C, 0x21A0
CLAN_LEVEL = 0x21B4
FLAGS = 0x1F70
CLOCK = 0x2FBC                                   # u16 hours, u8 min, u8 sec
MISSION_DONE_FLAG = 0x2FF                        # story flag = this + id

# name: (offset in the 0x108-byte unit record, size)
UNIT_FIELDS = {
    'name_ref': (0x00, 4), 'occupied': (0x04, 1), 'portrait': (0x05, 1),
    'race': (0x06, 1), 'job': (0x07, 1), 'job2': (0x08, 1),
    'level': (0x09, 1), 'exp': (0x0A, 1),
    'hp': (0x18, 2), 'hp_max': (0x1A, 2), 'mp': (0x1C, 2), 'mp_max': (0x1E, 2),
    'attack': (0x20, 2), 'defence': (0x22, 2), 'power': (0x24, 2),
    'resistance': (0x26, 2),
    'item1': (0x2A, 2), 'item2': (0x2C, 2), 'item3': (0x2E, 2),
    'item4': (0x30, 2), 'item5': (0x32, 2),
    'name_kind': (0x106, 1),
}


class Copy(object):
    """One header sector and the save it points at."""

    def __init__(self, sav, sector):
        head = sav[sector * SECTOR:][:0x80]
        self.sector = sector
        self.counter, self.crc = struct.unpack_from('<II', head, 8)
        self.slot = head[0x10]
        self.map = tuple(head[0x12:0x16])
        self.data = None
        self.error = None
        if self.slot not in SLOT_SIZE:
            self.error = 'slot byte %d' % self.slot
        elif max(self.map) >= SECTORS or len(set(self.map)) != 4:
            self.error = 'bad sector map %r' % (self.map,)
        elif self.map[0] != sector:
            self.error = 'sector map does not start with its own sector'
        else:
            self.data = bytearray().join(
                sav[s * SECTOR:(s + 1) * SECTOR] for s in self.map)
            if checksum(self.data, self.slot) != self.crc:
                self.error = 'checksum %08X, computed %08X' % (
                    self.crc, checksum(self.data, self.slot))


def checksum(data, slot):
    buf = bytearray(data[:SLOT_SIZE[slot]])
    buf[0x0C:0x10] = bytes(4)
    buf[0x12:0x17] = bytes(5)
    return zlib.crc32(bytes(buf))


def copies(sav):
    if len(sav) < SIZE:
        raise SystemExit('not a 64 KiB save: %d bytes' % len(sav))
    return [Copy(sav, s) for s in range(SECTORS)
            if sav[s * SECTOR:s * SECTOR + 8] == MAGIC]


def newest(sav):
    """{slot: Copy} - the one the game would load."""
    best = {}
    for c in copies(sav):
        # first one wins a tie (the game compares signed; same below 2**31)
        if c.slot not in best or c.counter > best[c.slot].counter:
            best[c.slot] = c
    return best


def rebuild(sav, copy, data):
    """Put edited data back into the same four sectors with a fresh CRC."""
    data = bytearray(data)
    struct.pack_into('<I', data, 0x0C, checksum(data, copy.slot))
    data[0x12:0x16] = bytes(copy.map)
    data[0x16] = 0
    out = bytearray(sav)
    for i, s in enumerate(copy.map):
        out[s * SECTOR:(s + 1) * SECTOR] = data[i * SECTOR:(i + 1) * SECTOR]
    return bytes(out)


def get(data, off, size):
    return int.from_bytes(data[off:off + size], 'little')


def put(data, off, size, value):
    if not 0 <= value < 1 << 8 * size:
        raise SystemExit('%d does not fit %d byte(s)' % (value, size))
    data[off:off + size] = value.to_bytes(size, 'little')


def read_name(data, off, limit=10):
    """A name buffer: 0x80 <code> pairs, NUL ended."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from text import char
    out = ''
    for i in range(off, off + 2 * limit, 2):
        if data[i] == 0:
            break
        out += char(data[i + 1])
    return out


def rom_names(path):
    """(job name, item name) functions, from the user's ROM."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from text import B, decode, pointer_table
    from abilities import UNIT_NAMES
    from items import ITEM, ITEM_COUNT, ITEM_STRIDE
    from jobs import COUNT, JOB, STRIDE
    with open(path, 'rb') as f:
        rom = f.read()
    names = [decode(rom, p) for p in pointer_table(rom, UNIT_NAMES)]

    def of(base, stride, count, i):
        if not 0 <= i < count:
            return '?'
        n = get(rom, base - B + i * stride, 2)
        return names[n] if n < len(names) else '?'

    return (lambda i: of(JOB, STRIDE, COUNT, i),
            lambda i: of(ITEM, ITEM_STRIDE, ITEM_COUNT, i))


def info(sav, rom=None):
    job, item = rom_names(rom) if rom else (lambda i: '', lambda i: '')
    for slot, c in sorted(newest(sav).items()):
        print('slot %d  counter %d  header sector %d  quarters %s  crc %08X  %s'
              % (slot, c.counter, c.sector, list(c.map), c.crc,
                 c.error or 'ok'))
        d = c.data
        if d is None:
            continue
        print('  clan %r level %d   money %d   played %d:%02d:%02d' % (
            read_name(d, CLAN_NAME), d[CLAN_LEVEL], get(d, MONEY, 4),
            get(d, CLOCK, 2), d[CLOCK + 2], d[CLOCK + 3]))
        for i in range(UNIT_COUNT):
            u = {k: get(d, UNIT + i * UNIT_STRIDE + o, n)
                 for k, (o, n) in UNIT_FIELDS.items()}
            if not u['occupied']:
                continue
            print('  unit %2d @0x%04X  race %d job %3d %-12s lv %2d  '
                  'hp %d/%d mp %d/%d  atk %d def %d pow %d res %d  items %s'
                  % (i, UNIT + i * UNIT_STRIDE, u['race'], u['job'],
                     job(u['job']), u['level'], u['hp'], u['hp_max'], u['mp'],
                     u['mp_max'], u['attack'], u['defence'], u['power'],
                     u['resistance'],
                     ' '.join(str(u['item%d' % n]) for n in range(1, 6)
                              if u['item%d' % n])))
        bag = [(get(d, ITEMS + 4 * i, 2), d[ITEMS + 4 * i + 2],
                d[ITEMS + 4 * i + 3]) for i in range(ITEM_SLOTS)]
        print('  inventory (id x owned/equipped): %s' % ', '.join(
            '%d%s x%d/%d' % (n, ' ' + item(n) if rom else '', q, e)
            for n, q, e in bag if n))
        cards = [get(d, CARDS + 2 * i, 2) for i in range(CARD_COUNT)]
        print('  law cards: %s' % (' '.join(str(x) for x in cards if x) or '-'))
        print('  missions done: %s' % (' '.join(
            str(m) for m in range(1, 512)
            if d[FLAGS + (MISSION_DONE_FLAG + m) // 8]
            >> (MISSION_DONE_FLAG + m) % 8 & 1) or '-'))


def check(sav):
    found = newest(sav)
    if not found:
        print('FAIL: no %s header in any sector' % MAGIC.decode())
        return 1
    bad = 0
    for slot, c in sorted(found.items()):
        print('%s slot %d sector %d counter %d: %s' % (
            'FAIL' if c.error else 'ok  ', slot, c.sector, c.counter,
            c.error or 'checksum %08X' % c.crc))
        bad += bool(c.error)
    return 1 if bad else 0


def pair(text):
    key, _, value = text.partition('=')
    return key, value


def edit(sav, args):
    found = newest(sav)
    c = found.get(args.slot)
    if c is None or c.error:
        raise SystemExit('slot %d: %s' % (args.slot,
                                          c.error if c else 'empty'))
    d = c.data
    if args.money is not None:
        put(d, MONEY, 4, args.money)
    for spec in args.unit:
        key, value = pair(spec)
        index, _, field = key.partition('.')
        if field not in UNIT_FIELDS or not 0 <= int(index) < UNIT_COUNT:
            raise SystemExit('--unit %s: fields are %s'
                             % (spec, ', '.join(UNIT_FIELDS)))
        off, size = UNIT_FIELDS[field]
        put(d, UNIT + int(index) * UNIT_STRIDE + off, size, int(value, 0))
    for spec in args.item:
        ident, qty = (int(x, 0) for x in pair(spec))
        slots = [ITEMS + 4 * i for i in range(ITEM_SLOTS)]
        at = next((o for o in slots if get(d, o, 2) == ident), None)
        if at is None:
            at = next((o for o in slots if not get(d, o, 2)), None)
        if at is None:
            raise SystemExit('inventory is full')
        put(d, at, 2, ident)
        put(d, at + 2, 1, qty)
    for spec in args.card:
        index, ident = (int(x, 0) for x in pair(spec))
        if not 0 <= index < CARD_COUNT:
            raise SystemExit('card slot is 0..%d' % (CARD_COUNT - 1))
        put(d, CARDS + 2 * index, 2, ident)
    for spec in args.poke:
        off, value = pair(spec)
        off, value = int(off, 0), bytes.fromhex(value)
        if not 0x17 <= off <= SLOT_SIZE[args.slot] - len(value):
            raise SystemExit('--poke %s: outside the checksummed data' % spec)
        d[off:off + len(value)] = value
    return rebuild(sav, c, d)


# ---------------------------------------------------------------- newgame

# Assembled Thumb for 0x08FFF800 (our code). In order: run the displaced first
# call of 0x08000460; unless KEYINPUT reads L+R+Select, return to 0x08000468;
# else call the save routine 0x0813B0D4(0, 0x02000000), disable interrupts,
# set mode 3 with an identity BG2, pack flash 0x0E000000..0x0E00FFFF into
# 15-bit pixels at 0x06000000, zero the rest, and spin.
HOOK = bytes.fromhex(
    '80b56f46254b00f048f825480088254948400840244988423dd100202349244b'
    '00f03bf82349002008802349234808800020488088814c228852502288525422'
    '88521f49012000020880c8800020488088808860c8601b4c1b4d1c4e1c4f0022'
    '00230f2b07daac420cd220780134984002430833f5e71748104030800236d20b'
    '0f3beee7328002360022be4202d232800236fae7fee7104b1847184795110008'
    '30010004ff0300000403000000000002d5b01308080200040000000403040000'
    '200000040000000e0000010e00000006002c0106ff7f000069040008')
HOOK_AT = 0x08FFF800
SITE, SITE_WAS = 0x08000460, bytes.fromhex('80b56f4600f096fe')
TRIGGER = 0x0FB                                  # L+R+Select, active low


def dumper(rom):
    """A copy of the ROM image that saves and shows its flash on L+R+Select."""
    out = bytearray(rom)
    at = HOOK_AT - 0x08000000
    site = SITE - 0x08000000
    if out[site:site + 8] != SITE_WAS:
        raise SystemExit('not the US ROM this was written for')
    if out[at:at + len(HOOK)] != b'\xff' * len(HOOK):
        raise SystemExit('the space at 0x%08X is already used' % HOOK_AT)
    out[at:at + len(HOOK)] = HOOK
    # ldr r3, [pc, #0]; bx r3; .word hook|1
    out[site:site + 8] = bytes.fromhex('004b1847') + struct.pack('<I',
                                                                HOOK_AT | 1)
    return bytes(out)


def decode_frame(ppm):
    """The dumper's screen (a 240x160 PPM) back into 64 KiB of flash."""
    pixels = ppm[-240 * 160 * 3:]
    acc = held = 0
    out = bytearray()
    for i in range(0, len(pixels), 3):
        r, g, b = (x >> 3 for x in pixels[i:i + 3])
        acc |= (r | g << 5 | b << 10) << held
        held += 15
        while held >= 8:
            out.append(acc & 255)
            acc >>= 8
            held -= 8
    return bytes(out[:SIZE])


def newgame(rom, recomp, frame):
    with tempfile.TemporaryDirectory() as tmp:
        paths = [os.path.join(tmp, n) for n in
                 ('d.gba', 'blank.sav', 'keys.txt', 'f.ppm')]
        gba, blank, keys, ppm = paths
        with open(gba, 'wb') as f:
            f.write(dumper(rom))
        with open(blank, 'wb') as f:
            f.write(b'\xff' * SIZE)
        with open(keys, 'w', newline='\n') as f:
            f.write('gba-input v1\n%d %03x\n%d 3ff\n'
                    % (frame, TRIGGER, frame + 10))
        run = subprocess.run(
            [recomp, 'frames', gba, '--frames', str(frame + 400), '--input',
             keys, '--sav', blank, '--out', ppm],
            capture_output=True, text=True, timeout=900)
        if run.returncode or not os.path.exists(ppm):
            raise SystemExit('recomp failed: %s' % (run.stdout + run.stderr))
        with open(ppm, 'rb') as f:
            return decode_frame(f.read())


def write_new(path, blob, sources):
    for source in sources:
        if os.path.exists(path) and os.path.samefile(path, source):
            raise SystemExit('refusing to overwrite %s' % source)
    with open(path, 'wb') as f:
        f.write(blob)


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('check').add_argument('sav')
    p = sub.add_parser('info')
    p.add_argument('sav')
    p.add_argument('--rom')
    p = sub.add_parser('set')
    p.add_argument('sav')
    p.add_argument('out')
    p.add_argument('--slot', type=int, default=0, choices=(0, 1, 2))
    p.add_argument('--money', type=int)
    for name in ('--unit', '--item', '--card', '--poke'):
        p.add_argument(name, action='append', default=[])
    p = sub.add_parser('newgame')
    p.add_argument('rom')
    p.add_argument('out')
    p.add_argument('--recomp', required=True)
    p.add_argument('--frame', type=int, default=3000)
    args = ap.parse_args(argv)

    if args.cmd == 'newgame':
        with open(args.rom, 'rb') as f:
            blob = newgame(f.read(), args.recomp, args.frame)
        if check(blob):
            raise SystemExit('the frame did not decode to a valid save')
        write_new(args.out, blob, [args.rom])
        print('-> %s' % args.out)
        return 0
    with open(args.sav, 'rb') as f:
        sav = f.read()
    if args.cmd == 'check':
        return check(sav)
    if args.cmd == 'info':
        info(sav, args.rom)
        return check(sav)
    write_new(args.out, edit(sav, args), [args.sav])
    print('-> %s' % args.out)
    return check(edit(sav, args))


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
