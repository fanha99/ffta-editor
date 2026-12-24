#!/usr/bin/env python3
"""Where the world-map, title, opening, menu and ending pictures are.

Every address is for the pinned US ROM and comes from the loading code (see
docs/formats/graphics.md).  Two kinds of picture:

  Picture  a tile block plus the tilemap(s) that arrange it
  Sheet    a tile block with no stored tilemap, drawn in rows of blocks
"""
from collections import namedtuple

# res: (address, codec, size for raw)   start/length: the slice of it in bytes
Tiles = namedtuple('Tiles', 'addr codec size start length at')
# width/count in map entries; base = tile number that means the first tile
Map = namedtuple('Map', 'addr codec width count')
# pal: list of (rom address, first colour index, number of colours)
Picture = namedtuple('Picture', 'name tiles map bpp pal note')
Sheet = namedtuple('Sheet', 'name tiles bpp cols block pal banks note')


def T(addr, codec, size=None, start=0, length=None, at=0):
    return Tiles(addr, codec, size, start, length, at)


def raw(addr, size, at=0):
    return Tiles(addr, 'raw', size, 0, None, at)


PICTURES = []
SHEETS = []
P = lambda *a: PICTURES.append(Picture(*a))
S = lambda *a: SHEETS.append(Sheet(*a))

# ------------------------------------------------------------- world map
# Color mode 0.
WM_BG = [(0x089552B8, 0, 256)]
WM_OBJ = [(0x089554B8, 0, 256)]
WM = [T(0x08951588, 'lz77')]
P('worldmap/background', WM, Map(0x089542A0, 'lz77', 32, 2048), 4, WM_BG,
  'parchment, BG0')
P('worldmap/island', WM, Map(0x08954B4C, 'lz77', 32, 2048), 4, WM_BG,
  'land, roads and the 30 slot circles, BG1')
P('worldmap/patch_slot9', WM, Map(0x08955230, 'raw', 4, 16), 4, WM_BG,
  'pasted on the island at tile 24,8 when save 0x2E58 bit 0 is set')
P('worldmap/patch_slot28', WM, Map(0x089551F4, 'raw', 10, 30), 4, WM_BG,
  'pasted on the island at tile 4,18 when save 0x2E58 bit 1 is set')

# location markers: ten 32x32 sprites
S('worldmap/location_icons', T(0x083AE194, 'ffta'), 4, 20, (4, 4), WM_OBJ,
  [10, 9, 9, 9, 9, 10, 9, 9, 9, 9], 'OBJ tile 114 onward')
S('worldmap/frame_tiles', T(0x083A94CC, 'a7'), 4, 2, (2, 1), WM_BG, 12,
  'window border pieces, BG tile 0 of charblock 2')
S('worldmap/obj_small', T(0x083A93AC, 'a7'), 4, 8, (2, 1), WM_OBJ, 0, 'OBJ 0')
S('worldmap/menu_arrows', raw(0x083BE6B4, 0x80), 4, 1, (2, 2), WM_OBJ, 1,
  'the L and R arrows over a mission in a pub (OBJ tile 299)')
S('worldmap/banner_tiles', T(0x083AD5F8, 'ffta'), 4, 11, (1, 1), WM_BG, 13,
  'BG 0x06008A40')
S('worldmap/banner_tiles_alt', T(0x083AEEA4, 'ffta'), 4, 10, (1, 1), WM_BG, 13,
  'func_0803131C, same VRAM; not seen on screen')
S('worldmap/obj_cursor', T(0x083ADB08, 'ffta'), 4, 4, (1, 1), WM_OBJ, 0,
  'OBJ 0x06010100')
S('worldmap/obj_parts', T(0x083AA184, 'a7'), 4, 15, (1, 2), WM_OBJ, 0,
  'OBJ 0x060134C0, 8x16 cells')

S('worldmap/obj_engage', T(0x083AD154, 'ffta'), 4, 16, (1, 1), WM_OBJ, 0,
  'OBJ 0x060124C0: letters of the Engage! popup (func_08036B18)')
S('worldmap/obj_burst', T(0x083AEC28, 'ffta'), 4, 16, (1, 1), WM_OBJ, 11,
  'OBJ 0x060124C0: dust where a place is put down (func_0803197C)')

# ------------------------------------------------------------- menus
MENU_BG = [(0x0894EBDC, 0, 256)]
MENU_OBJ = [(0x0894EDDC, 0, 256)]
# The game places these tiles itself, so each sheet lists its pieces in tile
# order as (width, height, palette bank).  Shapes and banks are those seen in
# the tilemaps and OAM of the load, party, unit, equip, ability and job menus.
# Pieces those screens do not show are judged by eye: all of obj_a, the icons at
# 82 and 98 and the words after 'Speed' in panel_b, and panel_c from tile 10.


def cells(*runs):
    """(width, height, bank, how many) -> one (width, height, bank) each."""
    return [(w, h, bank) for w, h, bank, n in runs for _ in range(n)]


S('menu/panel_a', T(0x083A9CA4, 'a7'), 4, 16, cells(
    (2, 1, 13, 1),                      # HP
    (2, 1, 14, 1),                      # MP
    (2, 1, 13, 1),                      # JP
    (1, 1, 14, 1), (1, 1, 13, 5),       # gauge
    (2, 1, 15, 3),                      # Lv: Exp: WT
    (1, 2, 13, 20),                     # two sets of digits, 8x16
    (3, 1, 13, 1),                      # Battle
    (1, 1, 13, 5)), MENU_BG, None, 'BG 0x06008A40')
S('menu/panel_b', T(0x083B4214, 'ffta'), 4, 10, cells(
    (1, 1, 13, 1), (3, 1, 13, 1), (1, 1, 13, 2),        # R button
    (3, 1, 13, 1), (1, 1, 13, 1),                       # Info
    (2, 2, 14, 1),                                      # card
    (1, 1, 12, 5), (1, 1, 13, 1), (1, 1, 12, 18),       # frame pieces
    (2, 1, 13, 2), (1, 1, 13, 1), (2, 1, 13, 1),        # Lv: Exp: No.
    (5, 2, 13, 1),                                      # MASTER!
    (2, 2, 13, 2), (2, 2, 14, 1), (2, 2, 14, 1),        # icons
    (1, 1, 13, 2), (3, 1, 13, 1), (6, 1, 13, 1),        # L button, Remove
    (2, 2, 9, 1), (2, 2, 15, 1), (2, 2, 9, 3), (2, 2, 9, 1),    # tabs
    (1, 1, 9, 1),
    (4, 2, 15, 2), (4, 1, 15, 1),                       # Move, Jump, Evade
    (9, 2, 13, 1),                                      # Weapon Atk
    # 'Def', 'Magic Pow', 'Res', 'Speed': one picture 10 tiles wide, the
    # colour changing along each row
    (5, 1, 14, 1), (5, 1, 13, 1),
    (4, 1, 14, 1), (6, 1, 13, 1),
    (3, 1, 13, 1), (3, 1, 14, 1), (4, 1, 15, 1),
    (1, 1, 15, 1), (2, 1, 14, 1), (6, 1, 15, 1),
    (2, 1, 15, 1), (2, 2, 15, 1),                       # AP, icon
    (2, 1, 15, 1), (1, 1, 15, 8),
    (4, 1, 15, 1), (2, 1, 15, 1),                       # Action
    (5, 1, 15, 1), (4, 1, 15, 1),                       # Reaction
    (5, 1, 15, 1), (3, 1, 15, 1),                       # Support
    (4, 1, 15, 1)), MENU_BG, None, 'BG 0x06009280')                   # Combo
S('menu/panel_c', T(0x083BBA38, 'ffta'), 4, 18, cells(
    (5, 1, 13, 2),                      # MISSION CLEARED
    (8, 2, 13, 1), (10, 2, 13, 1),      # ENGAGE WITH:, MISSION:
    (1, 1, 13, 6)), MENU_BG, None, 'load screen')
S('menu/panel_c_party', T(0x083BB7F0, 'ffta'), 4, 11, cells(
    (1, 1, 7, 1), (4, 1, 7, 1), (6, 1, 7, 1),   # START : Item List
    (10, 1, 7, 1),                              # L CHANGE
    (7, 1, 7, 1)), MENU_BG, None, 'party screen')                     # R SORT
S('menu/obj_a', T(0x083BBC7C, 'ffta'), 4, 16, cells(
    (1, 1, 0, 3), (4, 1, 0, 2),         # arrows, feathers, A: CARD
    (1, 1, 0, 10), (4, 1, 0, 1), (1, 1, 0, 6),
    (2, 2, 0, 22),                      # card icons
    (2, 2, 0, 2), (1, 1, 0, 4), (2, 2, 0, 1), (1, 1, 0, 1)),
    MENU_OBJ, None, 'OBJ 0x06012500')
S('menu/obj_b', T(0x083B53A4, 'ffta'), 4, 16, cells(
    (4, 3, 12, 1),                      # half of the oval under a unit
    (4, 1, 0, 2), (2, 2, 0, 1),         # gauge first
    (4, 1, 0, 2),                       # Initial Mission
    (2, 2, 0, 1), (1, 2, 0, 1),         # R button
    (4, 2, 0, 1), (1, 2, 0, 1),         # L button, Remove
    (2, 2, 0, 1),                       # arrows
    (10, 1, 0, 1),                      # START: Sort Items
    (2, 1, 0, 3)), MENU_OBJ, None, 'OBJ 0x06013600')

# ------------------------------------------------------------- title
TI_BG = [(0x089581D8, 0, 256)]
TI_OBJ = [(0x089583D8, 0, 256)]
TI8 = [raw(0x08958DD8, 0x8000)]
TI4 = [raw(0x08960EC0, 0x39A8)]
P('title/picture', TI8, Map(0x08957378, 'raw', 32, 640), 8, TI_BG, 'BG0, 8bpp')
P('title/layer1', TI4, Map(0x08957878, 'raw', 30, 600), 4, TI_BG, 'BG1')
P('title/layer2', TI4, Map(0x08957D28, 'raw', 30, 600), 4, TI_BG, 'BG2')
# Where a sheet lists (width, height, palette bank) per sprite, the shapes are
# those seen in OAM on the title screen.
S('title/obj_text', raw(0x08964838, 0x2D78), 4, 16,
  [(4, 2, 0)] * 28 + [(1, 1, 14)] * 5
  + [(2, 2, 11), (2, 2, 12), (1, 1, 12)]
  + [(4, 2, 5)] * 3 + [(2, 2, 5)]
  + [(4, 2, 1)] * 2 + [(4, 2, 3)] * 2 + [(1, 2, 3)]
  + [(4, 2, 1)] * 2 + [(2, 2, 1)] + [(1, 1, 1)] * 30 + [(4, 2, 4)],
  TI_OBJ, None, 'OBJ 0: copyright line, Push START, the title menu words')
S('title/obj_logo_letters', raw(0x089675AC, 0x2C00), 4, 32, (4, 8), TI_OBJ, 0,
  'OBJ 0x06012C00 (tile 352): the logo letters as 32x64 sprites')

# ------------------------------------------------------------- logo
P('opening/square_enix', [raw(0x089569F8, 0x9AC)],
  Map(0x089564FC, 'raw', 30, 600), 4, [(0x089569AC, 0, 16)], 'first screen')

# ------------------------------------------------------------- opening
P('opening/sky_pan', [T(0x089710B4, 'ffta')], Map(0x089994BC, 'raw', 10, 320),
  8, [(0x089983E0, 0, 240)], '80x256, scrolled up behind the first captions')
P('opening/sky_frame', [T(0x08979748, 'ffta', start=0x1120)],
  Map(0x08999A3C, 'raw', 30, 600), 4, [(0x089983E0, 0, 240), (0x089987A0, 240, 15)],
  'BG2 over the sky')
MID = [T(0x08974834, 'ffta')]
P('opening/scene_full', MID, Map(0x08999EEC, 'raw', 30, 600), 8,
  [(0x089985C0, 0, 240)], 'func_0813FC24')
P('opening/scene_strip', MID, Map(0x0899973C, 'raw', 12, 384), 8,
  [(0x089985C0, 0, 240)], 'func_0813FC8C')
P('opening/panel_1', [T(0x0896A1AC, 'ffta')], Map(0x089992D8, 'raw', 22, 242), 4,
  [(0x089981A0, 0, 80)], 'func_0813F794')
P('opening/panel_2', [T(0x0896D5C0, 'ffta')], Map(0x08998FE0, 'raw', 10, 170), 4,
  [(0x089980A0, 0, 64)], 'func_0813F898')
P('opening/panel_3', [T(0x0896E738, 'ffta', at=0x120)],
  Map(0x08998E60, 'raw', 12, 192), 4, [(0x08997F80, 96, 80)], 'func_0813F934')
P('opening/panel_4', [T(0x0896BDEC, 'ffta', at=0x120)],
  Map(0x08999134, 'raw', 15, 210), 4, [(0x08998140, 96, 48)], 'func_0813FCF0')
P('opening/panel_5', [T(0x0896FC20, 'ffta')], Map(0x0851B88C, 'raw', 17, 221), 4,
  [(0x089982C0, 0, 96)], 'func_0813F9F8')
OP_OBJ = [(0x089987C0, 0, 112)]
S('opening/obj_sprites', T(0x0897A064, 'ffta'), 4, 32, (1, 1),
  OP_OBJ + [(0x08998240, 144, 64)], 7,
  'OBJ 0: snowflakes and the walking figures of the opening, in pieces')
S('opening/obj_words', T(0x08979748, 'ffta', length=0x1120), 4, 16,
  [(4, 2, 15)] * 8 + [(2, 1, 15), (1, 1, 15)] + [(4, 2, 15)] * 7
  + [(2, 2, 15), (4, 1, 15), (4, 1, 15), (2, 1, 15)],
  OP_OBJ + [(0x089987A0, 240, 15)], None, 'OBJ 0x06016440: "It was a day..." and "Presents" captions')

# ------------------------------------------- the book
FL_BG = [(0x08998C60, 0, 256)]
FL = [raw(0x089951A0, 0x2DE0)]
P('opening/book_bg_a', FL, Map(0x0899F31C, 'raw', 32, 1024), 4, FL_BG, 'BG2 map')
P('opening/book_bg_b', FL, Map(0x0899FB1C, 'raw', 32, 1024), 4, FL_BG, 'BG3 map')
S('opening/book_obj', raw(0x0897D078, 0x8000), 8, 32, (1, 1),
  [(0x08998900, 0, 256)], 0, 'OBJ 0, 8bpp: the book, in pieces')

# ------------------------------------------------------------- ending
ENDING_TABLE, ENDING_COUNT, ENDING_TILES = 0x083A832C, 19, 0x08A1BEDC
ENDING_PAL = [(0x0841A360 + 9 * 32, 128, 16)]


def ending(rom):
    import struct
    out = []
    for i in range(ENDING_COUNT):
        off, size, tilemap = struct.unpack_from(
            '<3I', rom, ENDING_TABLE - 0x08000000 + 12 * i)
        out.append(Picture('ending/credits_%02d' % i,
                           [raw(ENDING_TILES + off, size, 0x52)],
                           Map(tilemap, 'raw', 30, 600), 4, ENDING_PAL,
                           'staff roll page %d' % i))
    return out
