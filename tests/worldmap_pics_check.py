#!/usr/bin/env python3
"""The world map's name pictures, sprite animations, panel tiles and drop
movement: an unedited export builds the ROM unchanged, each edit reads back
from the image and changes nothing else.  No emulator needed.

    python tests/worldmap_pics_check.py <rom> [workdir]
"""
import os
import shutil
import struct
import sys

import testlib as t
from ffta.core.build import ARENA, RomBuilder
from ffta.gamedata import worldmap as w
from ffta.gamedata import worldpics as p
from ffta.gfx.screens_codec import Resource, literals
from ffta.gfx.screens_gba import read_indexed, write_indexed


def diff(a, b):
    return {p.B + o for o in t.diff_offsets(a, b)}


def build(rom, indir):
    b = RomBuilder(rom)
    w.apply_tables(b, indir)
    return b.result()


def moved(rom, image, addr):
    """Where the pointers to `addr` point in the image."""
    found = {struct.unpack_from('<I', image, o)[0]
             for o in literals(rom, addr)}
    assert len(found) == 1, found
    return found.pop()


def banners(rom, image):
    """[tile bytes] of the 30 names, read from a built image."""
    block = Resource(image, moved(rom, image, p.BANNERS), 'a7')
    return p.banner_data(image, block)


def months(rom, image):
    return p.month_data(image,
                        Resource(image, moved(rom, image, p.MONTHS), 'a7'))


def fresh(work, name, rel):
    """A folder holding a copy of one exported file; (folder, its path)."""
    d = os.path.join(work, name)
    shutil.rmtree(d, ignore_errors=True)
    path = os.path.join(d, *rel.split('/'))
    os.makedirs(os.path.dirname(path))
    shutil.copy(os.path.join(work, 'dump', *rel.split('/')), path)
    return d, path


def repaint(path, width=None):
    """Draw a mark on a picture, or cut it to `width`; returns its rows."""
    rows, pal = read_indexed(path)
    rows = [bytearray(r[:width or len(r)]) for r in rows]
    for x in range(8, 16):
        rows[3][x] = 2 if rows[3][x] != 2 else 3
    write_indexed(path, rows, pal[:16], [0])
    return rows


def cell(path, key, col, change):
    with open(path, encoding='utf-8') as f:
        lines = [s.split('\t') for s in f.read().splitlines()]
    row = next(s for s in lines[1:] if tuple(s[:len(key)]) == key)
    row[lines[0].index(col)] = change(row[lines[0].index(col)])
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(''.join('\t'.join(s) + '\n' for s in lines))


def refused(rom, d):
    try:
        build(rom, d)
    except SystemExit:
        return True
    return False


def main(argv):
    rom = t.rom() if not argv else open(argv[0], 'rb').read()
    work = argv[1] if len(argv) > 1 else t.work('d3', 'pics', 'x')[:-2]
    dump = os.path.join(work, 'dump')
    shutil.rmtree(dump, ignore_errors=True)
    w.dump_tables(rom, dump)
    t.check('unedited export with pictures builds the ROM unchanged',
            build(rom, dump) == rom)
    old = banners(rom, rom)
    t.check('the 30 names use the whole block of 225 entries',
            len(b''.join(old)) == 225 * p.ENTRY)

    # the same width: only the block changes
    d, path = fresh(work, 'name', 'banners/02.png')
    rows = repaint(path)
    image = build(rom, d)
    got = banners(rom, image)
    want = p.cut(rows, p.banner_pieces(rom, len(rows[0]) // 8))
    t.check('a repainted name reads back, the other 29 are unchanged',
            got[1] == want != old[1] and got[:1] + got[2:] == old[:1] + old[2:])
    t.check('widths and first entries are as before',
            image[p.BANNER_WIDTH - p.B:p.BANNER_AT - p.B + 60]
            == rom[p.BANNER_WIDTH - p.B:p.BANNER_AT - p.B + 60])

    # a narrower name moves every name after it
    d, path = fresh(work, 'narrow', 'banners/01.png')
    rows = repaint(path, 40)
    image = build(rom, d)
    got = banners(rom, image)
    t.check('a narrower name sets its width, the other names follow',
            len(got[0]) == 5 * p.ENTRY and got[1:] == old[1:]
            and image[p.BANNER_WIDTH - p.B] == 0
            and got[0] == p.cut(rows, p.banner_pieces(rom, 5)))
    d, path = fresh(work, 'wide', 'banners/02.png')
    rows, pal = read_indexed(path)
    write_indexed(path, [bytearray(r).ljust(72, b'\0') for r in rows],
                  pal[:16], [0])
    got = banners(rom, build(rom, d))
    t.check('a wider name (a block with more entries) reads back',
            len(got[1]) == 9 * p.ENTRY
            and got[:1] + got[2:] == old[:1] + old[2:])

    d, path = fresh(work, 'month', 'months/3.png')
    rows = repaint(path)
    image = build(rom, d)
    was, got = months(rom, rom), months(rom, image)
    t.check('a repainted month reads back, the other 4 are unchanged',
            got[2] != was[2] and got[:2] + got[3:] == was[:2] + was[3:]
            and got[2] == p.cut(rows, p._pieces(rom, p.MONTH_PIECES)))

    for name, rel, width in (('tall', 'banners/02.png', 80),
                             ('month_wide', 'months/1.png', 56)):
        d, path = fresh(work, name, rel)
        rows, pal = read_indexed(path)
        write_indexed(path, [bytearray(r).ljust(width, b'\0') for r in rows],
                      pal[:16], [0])
        t.check('refused: %s %d wide' % (rel, width), refused(rom, d))

    # tables: one cell each, checked against the bytes it names
    name, anim, step, at, count = next(
        a for a in w.animations(rom) if a[0] == 'walker_party' and a[1] == 1)
    drop = list(struct.unpack_from('48b', rom, w.DROP - p.B))
    drop[3] += 1
    funds = list(struct.unpack_from('<30H', rom, w.HUD[0][1] - p.B))
    funds[4] ^= 1
    for table, key, col, text, addr in (
            ('anims', (name, str(anim), str(step)), 'frames',
             str(w.u16(rom, at + 2) + 1), at + 2),
            ('motion', ('place_drop',), 'y', ' '.join(map(str, drop)),
             w.DROP + 3),
            ('hud', ('funds_plus_132',), 'tiles', ' '.join(map(str, funds)),
             w.HUD[0][1] + 8)):
        d, path = fresh(work, 'table_' + table, table + '.tsv')
        with open(path, encoding='utf-8') as f:
            lines = [s.split('\t') for s in f.read().splitlines()]
        row = next(s for s in lines[1:] if tuple(s[:len(key)]) == key)
        row[lines[0].index(col)] = text
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(''.join('\t'.join(s) + '\n' for s in lines))
        got = diff(rom, build(rom, d))
        t.check('%s %s changes its own byte only' % (table, col),
                got == {addr}, ' '.join('%08X' % a for a in sorted(got)))
    # the screen's piece lists, palettes and day digits
    pal = w.worldscreen.palette_address(rom, 0, 1, 4)
    for table, key, col, change, want in (
            ('palettes', ('0', 'obj', '4'), 'colours',
             lambda v: v.replace(v.split()[1], '1234', 1), None),
            ('pieces', ('month', '0'), 'pieces',
             lambda v: v.replace('0,', '1,', 1), None),
            ('digits', ('3',), 'width', lambda v: str(int(v) - 1),
             {w.worldscreen.WIDTHS + 0x11B})):
        d, path = fresh(work, 'table_' + table, table + '.tsv')
        cell(path, key, col, change)
        image = build(rom, d)
        got = diff(rom, image)
        if table == 'palettes':
            want = {pal + 2, pal + 3}
        if table == 'pieces':
            at = w.worldscreen.address(rom, (w.worldscreen.MONTH_LITERAL, 0))
            want = set(range(at, at + 14))
        t.check('%s %s changes its own bytes only' % (table, col),
                got and got <= want, ' '.join('%08X' % a for a in sorted(got)))

    # a list with a piece more moves to free space, and only its slot follows
    d, path = fresh(work, 'longer', 'pieces.tsv')
    cell(path, ('walker_party', '1'), 'pieces', lambda v: v + ' 0,0,8x8,1')
    image = build(rom, d)
    slot = (0x08950320 + 4, 0x08950320)
    new = w.worldscreen.address(image, slot)
    old_list = w.worldscreen.read_list(rom, w.worldscreen.address(rom, slot))
    t.check('a longer piece list is moved and reads back',
            new >= ARENA
            and w.worldscreen.read_list(image, new)
            == old_list + [(0, 0, 8, 8, 1, 0, 0, 0, 0)]
            and {a for a in diff(rom, image) if a < new}
            <= set(range(slot[0], slot[0] + 4)))

    d, path = fresh(work, 'digit', 'digits.png')
    rows, pal = read_indexed(path)
    rows = [bytearray(r) for r in rows]
    rows[0][16 * 4 + 9] = 2
    write_indexed(path, rows, pal[:16], [0])
    at = w.worldscreen.GLYPHS + 0x11C * 128
    got = diff(rom, build(rom, d))
    t.check('a repainted digit changes its own glyph only',
            got == {at + 64}, ' '.join('%08X' % a for a in sorted(got)))
    # the list menus: an item's text and a window title
    d, path = fresh(work, 'table_menus', 'menus.tsv')
    cell(path, ('foot', '0'), 'ui', lambda v: '21')
    got = diff(rom, build(rom, d))
    t.check('a menu item changes its own halfword only',
            got == {w.MENUS[0][1]}, ' '.join('%08X' % a for a in sorted(got)))
    d, path = fresh(work, 'table_words', 'words.tsv')
    cell(path, ('2',), 'text', lambda v: 'Inn')
    image = build(rom, d)
    at = w.u32(image, w.WORDS + 8)
    t.check('a town word is written anew and read back',
            at >= ARENA and w.decode(image, at) == 'Inn'
            and {a for a in diff(rom, image) if a < ARENA}
            <= set(range(w.WORDS + 8, w.WORDS + 12)))
    d, path = fresh(work, 'table_rules', 'rules.tsv')
    cell(path, ('clan_menu_flag',), 'value', lambda v: '5')
    cell(path, ('shake_frames',), 'value', lambda v: '40')
    cell(path, ('card_keeper_flag',), 'value', lambda v: '8')
    image = build(rom, d)
    t.check('the numbers of the menu and the effects are written back',
            diff(rom, image) == {0x08043E84, 0x08043E85, 0x08032D2A,
                                 0x0803CE5C}
            and image[0x032D2A:0x032D2C] == b'\x28\x21'
            and image[0x03CE5C:0x03CE5E] == b'\x01\x20',
            '%s' % sorted(hex(a) for a in diff(rom, image)))
    cell(path, ('card_keeper_flag',), 'value', lambda v: '9')
    t.check('a card keeper flag that is no multiple of 8 is refused',
            refused(rom, d))
    d, path = fresh(work, 'table_rules_code', 'rules.tsv')
    for key, value in (('buttons_y', '40'), ('button_law_x', '20'),
                       ('place_icon_y', '50'), ('locked_slot_bit1', '27'),
                       ('pub_word', '3')):
        cell(path, (key,), 'value', lambda v, value=value: value)
    image = build(rom, d)
    half = lambda a: w.u16(image, a)
    t.check('a number held by several instructions changes all of them',
            [half(a) for a in (0x08031E3C, 0x08034E0E, 0x0804C268)]
            == [0x2328, 0x2827, 0x2827]
            and [half(a) for a in (0x08031E56, 0x0804C294)]
            == [0x2314, 0x2214]
            and [half(a) for a in (0x0803B25A, 0x0803B9FC)]
            == [0x2131, 0x2132]
            and [half(a) for a in (0x08036380, 0x080363EA, 0x08036508)]
            == [0x2A1B, 0x2B1B, 0x2C1B]
            and half(0x0803CDDC) == 0x68C0
            and len({a & ~1 for a in diff(rom, image)}) == 13,
            '%s' % sorted(hex(a) for a in diff(rom, image)))
    for key, bad in (('buttons_y', '25'), ('blend_island', '17'),
                     ('camera_top', '120'), ('pub_word', '40')):
        d, path = fresh(work, 'table_rules_bad', 'rules.tsv')
        cell(path, (key,), 'value', lambda v: bad)
        t.check('%s = %s is refused' % (key, bad), refused(rom, d))
    d, path = fresh(work, 'table_windows', 'rules.tsv')
    for key, value in (('foot_x', '6'), ('foot_width', '7'),
                       ('list_rows', '4'), ('info_width', '21'),
                       ('date_y', '10'), ('mission_icon_1', '18'),
                       ('days_title', '10'), ('days_column', '16')):
        cell(path, (key,), 'value', lambda v, value=value: value)
    image = build(rom, d)
    half = lambda a: w.u16(image, a)
    t.check('a window moves and resizes through every instruction that '
            'holds the number',
            half(0x080434F4) == 0x2306
            and [half(a) for a in (0x08043504, 0x08043538, 0x0804354E,
                                   0x08043598, 0x080435FC, 0x08043606)]
            == [0x2107, 0x2007, 0x2107, 0x2005, 0x2307, 0x2107]
            and [half(a) for a in (0x0803D33A, 0x0803D3EE, 0x0803D3FC,
                                   0x0803D434, 0x0803D474, 0x0803D602)]
            == [0x200B, 0x2903, 0x2004, 0x200B, 0x2108, 0x2C04]
            and [half(a) for a in (0x0803BC4E, 0x0803BD26, 0x0803D2E6)]
            == [0x2515, 0x2115, 0x2313]
            and [half(a) for a in (0x080383F8, 0x08034D68, 0x08034E46)]
            == [0x210A, 0x280A, 0x200A],
            '%s' % sorted(hex(a) for a in diff(rom, image)))
    t.check('the held missions\' picture and DAYS title are written',
            half(0x08041DFA) == 0x2012
            and {half(a) for a in (0x0803BD72, 0x0803BF34, 0x0803B168)}
            == {0x220A}
            and {half(a) for a in (0x0803BD64, 0x0803BF26, 0x0803B15A)}
            == {0x2210})
    for key, bad in (('foot_width', '10'), ('info_width', '20'),
                     ('list_rows', '7'), ('foot_x', '22'),
                     ('list_y', '15'), ('foot_title', '0')):
        d, path = fresh(work, 'table_windows_bad', 'rules.tsv')
        cell(path, (key,), 'value', lambda v: bad)
        t.check('%s = %s is refused' % (key, bad), refused(rom, d))
    d, path = fresh(work, 'table_dispatch', 'dispatch_grades.tsv')
    cell(path, ('2',), 'chance_in_256', lambda v: '255')
    shutil.copy(os.path.join(work, 'dump', 'rules.tsv'), d)
    cell(os.path.join(d, 'rules.tsv'), ('dispatch_margin_2',), 'value',
         lambda v: '12')
    image = build(rom, d)
    t.check('a dispatch grade\'s chance and margin are written',
            diff(rom, image) == {0x08527E4A + 8, 0x080CF4FC}
            and image[0x52_7E52] == 255 and w.u16(image, 0x080CF4FC) == 0x280C,
            '%s' % sorted(hex(a) for a in diff(rom, image)))
    d, path = fresh(work, 'table_help', 'place_help.tsv')
    cell(path, ('2',), 'message', lambda v: '1600')
    shutil.copy(os.path.join(work, 'dump', 'rules.tsv'), d)
    cell(os.path.join(d, 'rules.tsv'), ('law_help',), 'value',
         lambda v: '1216')
    image = build(rom, d)
    t.check('a place\'s HELP message and the laws\' are written',
            w.u16(image, 0x0839191C + 4) == 1600
            and w.u16(image, 0x0803960A) == 0x2298
            and diff(rom, image) == {0x0839191C + 4, 0x0803960A},
            '%s' % sorted(hex(a) for a in diff(rom, image)))
    d, path = fresh(work, 'table_lawmaps', 'lawmaps.tsv')
    cell(path, ('left', '0', '1'), 'tiles', lambda v: '5019' + v[4:])
    image = build(rom, d)
    changed = diff(rom, image)
    base = w.u32(rom, w.LAW_MAPS[0][1]) - w.B
    t.check('a line of the Law window is written back',
            image[base + 2 * w.LAW_WIDTH:][:2] == b'\x19\x50'
            and changed == {w.B + base + 2 * w.LAW_WIDTH},
            '%s' % [hex(a) for a in changed])
    d, path = fresh(work, 'title', 'titles/02.png')
    rows, pal = read_indexed(path)
    rows = [bytearray(r) for r in rows]
    rows[0][:8] = b'\3' * 8
    write_indexed(path, rows, pal[:16], [0])
    image = build(rom, d)
    was = Resource(rom, p.TITLES, 'a7').entries
    got = Resource(image, moved(rom, image, p.TITLES), 'a7').entries
    t.check('a repainted title reads back, the other 29 are unchanged',
            got[2] != was[2] and got[:2] + got[3:] == was[:2] + was[3:]
            and got[2][:4] == b'\x33' * 4)
    t.finish()


if __name__ == '__main__':
    main(sys.argv[1:])
