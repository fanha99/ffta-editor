#!/usr/bin/env python3
"""FFTA world map: slots, paths, locations and what hangs off them.

    python -m ffta.gamedata.worldmap <rom> [outdir]   # read and check; assets/worldmap/
    python -m ffta.gamedata.worldmap <rom> dump DIR           # editable TSVs
                                                              # and pictures
    python -m ffta.gamedata.worldmap <rom> apply DIR OUT.gba  # <rom> is never written

`apply` writes only the values that differ from the ROM, so an unedited dump
applies to a byte-identical image.  Missing TSVs, rows and columns are left
alone.  `name` columns are there to read by.  DIR also gets the names of the
places and months as pictures (ffta/gamedata/worldpics.py).

Slots versus locations, tables, routines and rules: docs/formats/game-data.md
("World map").
"""
import csv
import json
import os
import struct
import sys


from ffta.core.build import RomBuilder
from ffta.core.literals import pointers_to
from ffta.gamedata import names as names_tsv
from ffta.gamedata import worldpics, worldscreen
from ffta.strings.messages import read_bank
from ffta.strings.text import decode, pointer_table

B = 0x08000000
OUT = 'assets/worldmap'
N = 30                                      # locations, and slots

SLOT, SLOT_STRIDE = 0x08391E40, 20          # x, y, 4 x (path, slot-1, 0, 0)
PATH, PATHS = 0x083931B0, 45                # {u32 points, u32 ptr to s8 dx,dy}
CRC_TABLE = 0x08393318                      # what follows the path table
TYPE = 0x08391CA4                           # u32 per location
LABEL_WIDTH = 0x08391DE4                    # u8 per location, tiles - 5
LABEL_TILE = 0x08391E02                     # u16 per location
DESC_ID = 0x0839191C                        # u16[1 + 30] global message ids
MSG_RANGES = 0x0836DA1C                     # 11 x {u8 kind,u8,u16 lo,u16 hi,2}
MSG_BANKS = 0x0836D6A0                      # bank pointer = [(kind - 10) * 4]
TREASURE = [(0x08391BBC, 5, 'four neighbours of one type', 8),
            (0x08391BD0, 6, 'three of one type', 9),
            (0x08391BE8, 8, 'two of one type', 10)]
TREASURE_PAIRS, PAIRS = 0x08391C08, 28      # two of one type and two of another
TREASURE_POOL, POOL = 0x08391C78, 22        # u16; random codes 0x81..0x95
FACILITY = 0x08391D1C                       # 8 bytes per town, locations 2..6
FACILITIES = ['pub', 'shop', 'prison', 'card keeper', 'monster bank']
TOWN = 0x08528984                           # 96 bytes, row = location
TURF, TURF_STRIDE = 0x085653F0, 38          # row = location
CLAN_CHANCE, CLAN_WEIGHT = 0x08563A4C, 0x08563A50
REF, REF_STRIDE = 0x08563A70, 12            # +0 location
LOC_REF = 225                               # record 225 + location
MISSION, MISSION_STRIDE, MISSIONS = 0x0855AE4C, 0x46, 512
ENC, ENC_STRIDE = 0x0854CD54, 0x28
WEIGHTS = 0x08527E2A            # 9 x {divisor, factor}, 080CF310
WEIGHT_NAMES = ('level', 'hp', 'mp', 'attack', 'defence', 'power',
                'resistance', 'listed_job', 'other_job')
ODDS = 0x08527E4A               # 4 bytes per grade, the chance first
BONUS = 0x08391B60              # 4 bytes per grade from 1: -, gil, AP
JOB_KEYS = 0x085231F4           # {job, key} per unit job
POOLS = 0x08529494              # 8 x 20 u16 item ids
ITEM, ITEM_STRIDE, ITEMS = 0x0851D180, 0x20, 376
UNIT_NAMES, MISSION_NAMES = 0x08526680, 0x0855A64C
NAME_BASE = 717                             # units string of location n

FACILITY_MAX = [5, 5, 1, 1, 1]             # entries in each facility's table
# the animations of the world map's sprites: {name: (script, piece bank)}
ANIMS = [('location_icons', 0x08950F4C, 0x08950000),
         ('feathers', 0x089511A4, 0x08950258),
         ('buttons', 0x089511F8, 0x0895030C),
         ('walker_party', 0x08951220, 0x08950320),
         ('walker_red', 0x089512E0, 0x08950508),
         ('walker_blue', 0x089513A0, 0x089506F0),
         ('engage', 0x08951460, 0x089508D8),
         ('place_burst', 0x08951550, 0x08950D98)]
# the two panels at the foot of the screen: BG map entries (tile, flips,
# palette); the code adds the number in the name to each
HUD = [('funds_plus_132', 0x0895527C, 30), ('date_plus_149', 0x08955250, 22)]
# y added, a frame, to the icon of a place just put down (func_0803701C)
DROP, DROP_FRAMES = 0x08391878, 48
CLAN, CLAN_STRIDE = 0x08564670, 27          # row = byte +6 of a REF record
# the list menus of the world map: UI string ids of their items
MENUS = [('foot', 0x081499AC, 5), ('system', 0x081499B6, 4)]
TITLES, TITLE_COUNT = 0x0836D6E4, 32           # u8 tiles, first, picture, pad
WORDS = 0x085668B0                             # u32 string per symbol word
CARD_LABELS = 0x083937F8, 2        # the card keeper's RATE and RANK (080537A8)
# the town menu's: pub, shop, prison, card keeper, monster bank, treasure hunt
WORD_IDS = range(2, 8)
# the Law window's tilemaps (08039424, 08038ECC): rows of u16 map entries, one
# after the other, without the frame's first tile.  Fixed ones, then tables of a pointer
# per row kind
LAW_HEAD = [(0x08955EB8, 2), (0x08955F24, 1)]
LAW_HEAD_WIDTH = 27
LAW_MAPS = [('left', 0x08391D44, 2), ('last', 0x08391D6C, 2),
            ('other', 0x08391D94, 2), ('edge', 0x08391DBC, 1)]
LAW_WIDTH = 15
LAW_KINDS = 10
BEHAVIOURS = ['stay', 'chase the party', 'go to goal, then stay',
              'wander', 'go to goal, then wander', 'wander within 1 of home']
CARD_STOCK, CARD_STRIDE, STAGES = 0x08528C86, 58, 5
CARD_TIERS = [('common_65pct', 0, 20), ('uncommon_25pct', 20, 20),
              ('rare_5pct', 40, 5), ('special_5pct', 45, 1)]
# clan constants held in `cmp`/`movs` immediates: name, address, opcode byte,
# immediate per unit, lowest, highest
CLAN_RULES = [('spawn_after_story_step', 0x080CF802, 0x28, 1, 0, 255),
              ('spawn_if_clans_at_most', 0x080CF826, 0x2F, 1, 0, 4),
              ('clan_lifetime_days', 0x080CFA38, 0x20, 2, 1, 120)]

# numbers of the map's code that a build writes back (table 'rules')
EFFECT_RULES = [        # movs r1, #n: frames an icon effect lasts, less one
    ('drop_frames', 0x08032C5C, 'a place put on the map drops in'),
    ('shake_frames', 0x08032D2A, 'a place whose treasure hunt opens shakes'),
    ('pick_frames', 0x08034158, 'the place picked in the Area List shakes')]
FLAG_RULES = [          # literals: the story flag an item of the menu needs
    ('clan_menu_flag', 0x08043E84, 'story flag the Clan row waits for'),
    ('link_menu_flag', 0x08043E88, 'story flag the Link row waits for')]
CARD_RULE = 0x0803CE5C  # movs r0, #n; lsls r0, r0, #3: the card keeper's flag
# one number held by one or more instructions: name, lowest, highest, what,
# then (address, opcode byte, amount the instruction adds to the number)
CODE_RULES = [
    ('button_law_x', 0, 240, 'screen x of the L button',
     [(0x08031E56, 0x23, 0), (0x0804C294, 0x22, 0)]),
    ('button_info_x', 0, 240, 'screen x of the R button',
     [(0x08031E7C, 0x23, 0), (0x0804C24E, 0x22, 0)]),
    ('buttons_y', 2, 126, 'screen y of both buttons when out (even)',
     [(0x08031E3C, 0x23, 0), (0x08034E0E, 0x28, -1),
      (0x0804C268, 0x28, -1)]),
    ('month_x', 0, 255, 'screen x of the month name',
     [(0x0804C2BA, 0x21, 0)]),
    ('day_x', 0, 255, 'screen x of the day number', [(0x0804C2DA, 0x21, 0)]),
    ('camera_top', 0, 159, 'highest line of the party on a walk',
     [(0x08038B90, 0x20, 0)]),
    ('camera_bottom', 0, 159, 'lowest line of the party on a walk',
     [(0x08038B92, 0x26, 0)]),
    ('place_icon_x', 0, 255, "x of the place's icon beside its name",
     [(a, 0x20, 0) for a in (0x0803B258, 0x0803B9FA, 0x0803C1C2,
                             0x0803BF0E)]),
    ('place_icon_y', 1, 255, "y of the place's icon beside its name",
     [(0x0803B25A, 0x21, -1), (0x0803B9FC, 0x21, 0), (0x0803C1C4, 0x21, 0),
      (0x0803BF10, 0x21, 0)]),
    ('blend_island', 0, 16, 'blend weight of the island (EVA)',
     [(0x08030F5A, 0x20, 0)]),
    ('blend_parchment', 0, 16, 'blend weight of the parchment (EVB)',
     [(0x08030F62, 0x20, 0)]),
    ('patch_bit0_x', 0, 28, 'tile x of the land save bit 0 opens',
     [(0x08038B08, 0x22, 0)]),
    ('patch_bit0_y', 0, 60, 'tile y of that land', [(0x08038B0A, 0x23, 0)]),
    ('patch_bit1_x', 0, 29, 'tile x of the land save bit 1 opens',
     [(0x08038B34, 0x22, 0)]),
    ('patch_bit1_y', 0, 54, 'tile y of that land', [(0x08038B36, 0x23, 0)]),
    ('locked_slot_bit0', 1, 30, 'slot closed until save bit 0 is set',
     [(0x0803636C, 0x2A, 0), (0x080363D8, 0x2B, 0), (0x0803650C, 0x2C, 0)]),
    ('locked_slot_bit1', 1, 30, 'slot closed until save bit 1 is set',
     [(0x08036380, 0x2A, 0), (0x080363EA, 0x2B, 0), (0x08036508, 0x2C, 0)])]
# the menu windows: place, size and title are the arguments of 0808A268 and
# what the same routine stores for the frame, the hand and the items
_X, _Y, _W = 'x of the %s, in tiles', 'y of the %s', 'width of the %s'
WINDOW_RULES = [
    # foot menu (08043468)
    ('foot_x', 0, 26, _X % 'foot menu', [(0x080434F4, 0x23, 0)]),
    ('foot_y', 0, 5, _Y % 'foot menu',
     [(0x08043534, 0x21, 0), (0x0804354A, 0x20, 0), (0x08043572, 0x21, 0)]),
    ('foot_width', 7, 9, _W % 'foot menu',
     [(0x08043504, 0x21, 0), (0x08043538, 0x20, 0), (0x0804354E, 0x21, 0),
      (0x08043598, 0x20, -2), (0x080435FC, 0x23, 0), (0x08043606, 0x21, 0)]),
    ('foot_title', 1, TITLE_COUNT, 'title of the foot menu',
     [(0x08043624, 0x22, 0)]),
    ('foot_palette', 0, 15, 'BG row of the frame of the foot menu',
     [(0x080435EA, 0x25, 0)]),
    # System menu (0804393C); its x is also its height
    ('system_y', 0, 9, _Y % 'System menu', [(0x080439C6, 0x25, 0)]),
    ('system_width', 7, 8, _W % 'System menu',
     [(0x080439CA, 0x20, 0), (0x08043A1E, 0x20, -2), (0x08043A3A, 0x21, 0),
      (0x08043A8E, 0x21, 0)]),
    ('system_title', 1, TITLE_COUNT, 'title of the System menu',
     [(0x08043AB4, 0x22, 0)]),
    ('system_palette', 0, 15, 'BG row of the frame of the System menu',
     [(0x08043A7C, 0x24, 0)]),
    # Area List (0803D3DC)
    ('list_x', 0, 16, _X % 'Area List', [(0x0803D426, 0x24, 0)]),
    ('list_y', 0, 15, _Y % 'Area List', [(0x0803D42A, 0x25, 0)]),
    ('list_title', 1, TITLE_COUNT, 'title of the Area List',
     [(0x0803D506, 0x22, 0)]),
    ('list_rows', 1, 6, 'places the Area List shows at once',
     [(0x0803D33A, 0x20, 3, 2), (0x0803D3EE, 0x29, -1),
      (0x0803D3FC, 0x20, 0), (0x0803D434, 0x20, 3, 2),
      (0x0803D474, 0x21, 0, 2), (0x0803D602, 0x2C, 0)]),
    # Info of a place (0803BAE8)
    ('info_x', 0, 22, _X % 'Info window',
     [(0x0803BC46, 0x20, 0), (0x0803BC56, 0x21, 0), (0x0803BC72, 0x22, 0)]),
    ('info_y', 0, 6, _Y % 'Info window', [(0x0803BC4A, 0x24, 0)]),
    ('info_width', 21, 22, _W % 'Info window',   # an item's strip is 20
     [(0x0803BC4E, 0x25, 0), (0x0803BD26, 0x21, 0), (0x0803D2E6, 0x23, -2)]),
    ('info_title', 1, TITLE_COUNT, 'title of the Info window',
     [(0x0803BD44, 0x22, 0), (0x0803BEF4, 0x22, 0)]),
    ('info_palette', 0, 15, 'BG row of the frame of the Info window',
     [(0x0803BD0A, 0x23, 0)]),
    ('info_inner_palette', 0, 15, 'BG row of the inside of the Info window',
     [(0x0803BD22, 0x21, 0)]),
    # menu of a town (0803AE80)
    ('town_x', 0, 22, _X % 'town menu',
     [(0x0803AFFE, 0x20, 0), (0x0803B010, 0x26, 0)]),
    ('town_y', 0, 6, _Y % 'town menu', [(0x0803B002, 0x24, 0)]),
    ('town_width', 21, 22, _W % 'town menu',
     [(0x0803B006, 0x21, 0), (0x0803B11C, 0x21, 0), (0x0803B226, 0x23, -2)]),
    ('town_title', 1, TITLE_COUNT, 'title of the town menu',
     [(0x0803B13A, 0x22, 0)]),
    ('town_palette', 0, 15, 'BG row of the town menu',
     [(0x0803B102, 0x24, 0)]),
    # the two panels (08038324) and their slide (08034C94)
    ('funds_y', 0, 17, 'tile y of the funds panel',
     [(0x080383BA, 0x24, 0), (0x08034CB8, 0x28, 0), (0x08034E3E, 0x20, 0)]),
    ('date_x', 0, 19, 'tile x of the date panel', [(0x080383F4, 0x24, 0)]),
    ('date_y', 0, 18, 'tile y of the date panel; month and day sit on it',
     [(0x080383F8, 0x21, 0), (0x08034D68, 0x28, 0), (0x08034E46, 0x20, 0)]),
    # a mission held at the place, listed by the Info window and town menu
    # by the `icon` field of the mission (stats/missions.tsv)
    ('mission_icon_0', 0, 255, 'picture of mission icon 0',
     [(0x08041E56, 0x20, 0)]),
    ('mission_icon_1', 0, 255, 'picture of mission icon 1',
     [(0x08041DFA, 0x20, 0)]),
    ('mission_icon_2', 0, 255, 'picture of mission icon 2',
     [(0x08041F06, 0x20, 0)]),
    ('mission_icon_3', 0, 255, 'picture of mission icon 3',
     [(0x08041EAE, 0x20, 0)]),
    ('days_title', 1, TITLE_COUNT - 1, 'title over their days, both windows',
     [(0x0803BD72, 0x22, 0), (0x0803BF34, 0x22, 0), (0x0803B168, 0x22, 0)]),
    ('days_column', 0, 17, 'its column in those windows',
     [(0x0803BD64, 0x22, 0), (0x0803BF26, 0x22, 0), (0x0803B15A, 0x22, 0)]),
    # 080CF690: with five clans out, one with fewer days left goes
    ('clan_leaving_days', 1, 120, 'five clans out: one under these days goes',
     [(0x080CF76E, 0x26, 0)]),
    # 080CF310: how far under the score to beat a dispatch still gets a grade
    ('dispatch_margin_2', 0, 255, 'short by this at most: grade 2',
     [(0x080CF4FC, 0x28, 0)]),
    ('dispatch_margin_3', 0, 255, 'short by this at most: grade 3',
     [(0x080CF502, 0x28, 0)]),
    ('dispatch_margin_4', 0, 255, 'short by this at most: grade 4, more: 5',
     [(0x080CF508, 0x28, 0)]),
    # the picked row: first drawn and after a move, in the loops of these menus
    ('picked_palette', 0, 15, 'BG row of the picked line of a menu',
     [(a, 0x22, 0) for a in (
         0x08040492, 0x0803FBA8, 0x0803FC06,        # foot, System
         0x08041052, 0x0804072C, 0x0804078A,        # Area List
         0x080422B8, 0x080424EC, 0x08041328, 0x08041386)])]   # town, Info
# the word of each line of a town's menu: `ldr rX, [rX, #4 * word]` from the
# table of word pointers.  name, address, the instruction without the number
WORD_RULES = [('pub_word', 0x0803CDDC, 0x6800),
              ('shop_word', 0x0803CE0C, 0x6800),
              ('prison_word', 0x0803CE40, 0x6800),
              ('card_keeper_word', 0x0803CE7E, 0x6800),
              ('monster_bank_word', 0x0803CEB6, 0x6800),
              ('treasure_word', 0x0803CFF2, 0x6809)]
# numbers only the drawer reads (screen.tsv): a build ignores them.  Each is
# held by an instruction that means something else too, or has none found.
SCREEN = [
    ('system_x', '11', 'x of the System menu: the instruction is its height'),
    ('list_width', '14',
     'width of the Area List: its instruction is also the frame row'),
    ('list_palette', '12', 'frame row of the Area List: see list_width'),
    ('law_hand_column', '112', 'how far right the hand is by the recommended law'),
    ('help_palettes', '11 2', 'BG row of the HELP box, OBJ row of its arrow'),
    ('help_title', '1', 'title of titles.tsv on the top edge of a HELP box'),
    ('help_box', '2 26', 'column and width of the HELP box, in tiles'),
    ('place_help_row', '2', 'tile row of the HELP box of a place'),
    ('help_arrow', '116 -2',
     'x of the more-pages arrow, its y from the last tile row'),
    ('dispatch_job_percent', '120', 'bonus job: score x6, then /5, in shifts'),
    ('dispatch_skill_percent', '105', 'clan skill high enough: a shift sum'),
    ('law_at', '2', 'Law window x and y: one instruction, hand stays put'),
    ('law_width', '27', 'the Law window: as wide as its map pictures'),
    ('funds_x', '0', 'funds panel: the register also gives other zeros'),
    ('text_palette', '12',
     'BG row of titles and text: in the tile numbers of every string'),
    ('dot_palette', '13', "row of the dots' column; no instruction found"),
    ('facility_pub', '1', 'icon of icons/set2.png; instruction not found'),
    ('facility_shop', '0', 'icon; instruction not found'),
    ('facility_prison', '2', 'icon; instruction not found'),
    ('facility_card_keeper', '4', 'icon; instruction not found'),
    ('facility_monster_bank', '3', 'icon; instruction not found'),
    ('facility_treasure', '5', 'icon of Treasure Hunt; instruction not found'),
    ('treasure_icon_row', '1', 'colour row of the chest; not found'),
    ('hand_swing', '5 20 6 9 7 6 6 5',
     'the menu hand: tile, frames, ... (timed in mGBA)'),
    # the pub (0805CF5C); instructions not traced unless said
    ('pub_event', '162', 'scene that sets up the room: its map and units'),
    ('pub_keeper', '53', 'the unit whose portrait speaks (08061028)'),
    ('pub_blend', '14 9', 'weights of a window inside: itself, the room'),
    ('pub_funds_at', '20 17', 'tile of the funds panel'),
    ('pub_titles', '3 10 12 24 25 27 28',
     'titles.tsv: MENU LIST PRICE RUMORS MEMBERS MISSION EQUIP'),
    ('pub_menu', '41 42 43 44', 'ui strings of the menu (0805FD38)'),
    ('pub_icons', '15 6 28',
     'set2.png: a mission icon 0 (0805FEA8), a type 1 mission, NEW'),
    ('pub_gil_icon', '392', 'icons/items.png: the coin of the reward line'),
    ('pub_mission_icon', '394 376',
     'icons/items.png: a mission item is this plus its item_icons kind; '
     'the first mission item (08015DAC)'),
    ('pub_cancel_shift', '1',
     'tile rows the cancel line sits lower (measured)'),
    ('pub_equip_right', '12', 'last column of the EQUIP window'),
    ('pub_notice', '1 2', 'message table and message: accept it?'),
    ('pub_notice_box', '2 2 26 6 2',
     'column, row, width, height of that box and its title (NOTICE)'),
    ('pub_orb', '5', 'obj_small: the mark on the answer'),
    ('pub_box', '0 1 30 8 3',
     'the keeper\'s box: column, row, width, rows, column of its text'),
    ('pub_item_names', '123', 'units.tsv id of the name of item n, less n'),
    ('pub_card_names', '625', 'the same of a reward card (its law)'),
    ('pub_skill_names', '98', 'ui.tsv id of the first clan skill'),
    ('pub_descriptions', '4 5',
     'fixed banks of the mission descriptions, ids to 200 and above'),
    ('pub_price_column', '17', 'title PRICE, from the list window'),
    ('pub_arrow', '4', 'obj_small: the arrow of a list that goes on'),
    ('pub_text_arrow', '2 116 143',
     'obj_small tile and place: a text that goes on'),
    ('pub_page_arrows', '16 208 6', 'x of the L and of the R arrow, y'),
    ('pub_banner_tiles', '47 51 54 30',
     'banner_tiles of RANK, PAGE and its slash; frame_tiles of digit 0'),
    # the card keeper (08050F1C); drawn with the pub's box, funds and blend
    ('cards_event', '166', 'scene that sets up the room: its map and units'),
    ('cards_keeper', '10', 'the unit whose portrait speaks (measured)'),
    ('cards_menu', '30 31 32', 'ui strings of the menu: Trade Gossip Leave'),
    ('cards_menu_window', '0 9 9', 'column, row, width of the menu (080510B0)'),
    ('cards_list_window', '2 2 15 7',
     'column, row, width, rows of the stock list (08051DB4)'),
    ('cards_info_window', '19 4 9 4',
     'column, row, width, height of the RATE and RANK box (08053714)'),
    ('cards_info_right', '64',
     'pixels from that box to the right of its numbers (measured)'),
    ('cards_icons', '393 394',
     'icons/items.png: a law card, an antilaw card (08054314)'),
]
PLAYER_ONLY = '# for the drawer only: a build ignores this file\n'

# instructions that hold constants: (address, halfword)
# the HELP boxes (SELECT): a law's text is message law_help + law, of the
# recommended law law_recommend_help + law, a place's place_help.tsv
LAW_HELP = 0x0803960A                   # movs r2, #n; lsls r2, r2, #3
LAW_RECOMMEND_HELP = 0x0803974C         # literal
HELP_RULES = [
    ('law_help_low_rows', 0, 6,
     'last row of the Law window with the HELP box below; else it is above',
     [(0x08039C0C, 0x28, 0)]),
    ('law_help_bottom', 0, 14, 'tile row of that box below',
     [(0x08039C16, 0x21, 0)]),
    ('law_help_top', 0, 14, 'tile row of that box above',
     [(0x08039C46, 0x21, 0)])]
PLACE_HELP = 0x0839191C                 # u16 message by location
MESSAGE_BANKS = 0x0836DA1C, 10          # {u8 bank, 0, u16 first, u16 last, 0}
# items by id, 16 bytes; +2 of a mission item picks its icon (08015DAC)
ITEM_ICONS = 0x0851FAA4 + 2, 376, 502
RUMORS = 0x085573F4, 128                # 8 bytes a rumour (080D1B80), 1..127
# the pub's list windows by kind 1..7 (0805FB9C), 16 bytes each, and the top
# row of a rumour or mission list by how many lines it has
PUB_WINDOWS = 0x08393890, 8
PUB_HEIGHTS = 0x08393910, 8
NEWGAME = [(0x08030126, 0x2000), (0x08030128, 0x2100),     # movs r0, r1
           (0x08030130, 0x2000), (0x08030132, 0x2100)]
NEWGAME_AWARD = 0x080306D4                                 # movs r1, #loc

# mission effect ids
VAR_SYMBOL = 0x680                          # variable 0x80 = location awarded
FLAG_AREA = 0x580                           # flag 0x580 + location

TYPE_NAMES = {1: 'plains', 2: 'forest', 3: 'desert', 4: 'water/bog',
              5: 'mountain', 6: 'cave', 7: 'town', 8: 'jagd'}   # our labels


def at(rom, addr, n):
    return rom[addr - B:addr - B + n]


def u8(rom, a):
    return rom[a - B]


def u16(rom, a):
    return struct.unpack_from('<H', rom, a - B)[0]


def u32(rom, a):
    return struct.unpack_from('<I', rom, a - B)[0]


def read_slots(rom):
    out = []
    for i in range(N):
        r = at(rom, SLOT + SLOT_STRIDE * i, SLOT_STRIDE)
        links = [{'path': r[2 + 4 * k], 'slot': r[3 + 4 * k] + 1}
                 for k in range(4) if r[2 + 4 * k]]
        out.append({'slot': i + 1, 'x': r[0] * 8, 'y': r[1] * 8,
                    'links': links, 'tail': r[18:20].hex()})
    return out


def read_paths(rom):
    out = []
    for i in range(PATHS):
        n, ptr = u32(rom, PATH + 8 * i), u32(rom, PATH + 8 * i + 4)
        raw = at(rom, ptr, 2 * n)
        pts = [list(struct.unpack_from('bb', raw, 2 * k)) for k in range(n)]
        out.append({'path': i + 1, 'length': n, 'addr': ptr, 'points': pts})
    return out


def descriptions(rom):
    """({location: (message id, text)}, the range row that covers them)."""
    ids = [u16(rom, DESC_ID + 2 * i) for i in range(N + 1)]
    ranges = [(u8(rom, MSG_RANGES + 8 * i), u16(rom, MSG_RANGES + 8 * i + 2),
               u16(rom, MSG_RANGES + 8 * i + 4)) for i in range(11)]
    hit = next((r for r in ranges if r[1] <= ids[1] <= r[2]), None)
    out = {}
    if hit:
        _, msgs = read_bank(rom, u32(rom, MSG_BANKS + 4 * (hit[0] - 10)))
        for loc in range(1, N + 1):
            m = msgs[ids[loc] - hit[1]]
            m = msgs[m['duplicate_of']] if 'duplicate_of' in m else m
            text = m.get('text', '').replace('@a@c', '').replace('@p@c', '\n')
            out[loc] = (ids[loc], ' '.join(text.split()))
    return out, hit


def read_ref(rom, i):
    loc, ident, first, second = struct.unpack_from(
        '<BBHH', rom, REF - B + REF_STRIDE * i)
    return {'location': loc, 'identifier': ident,
            'encounters': [e for e in (first, second) if e],
            'selector': u8(rom, REF + REF_STRIDE * i + 6)}


def read_missions(rom, names):
    out = []
    for i in range(MISSIONS):
        a = MISSION + MISSION_STRIDE * i
        eff = [struct.unpack_from('<HBb', rom, a - B + 0x12 + 4 * k)
               for k in range(4)]
        ref = u8(rom, a + 0x45)
        out.append({'id': i, 'name': names[i] if i < len(names) else '',
                    'ref': ref, 'location': read_ref(rom, ref)['location'],
                    'success': eff[:2], 'failure': eff[2:]})
    return out


def read_turf(rom, loc):
    a = TURF + TURF_STRIDE * loc
    return {'interval': u8(rom, a + 1), 'days_to_respond': u16(rom, a + 2),
            'help_mission': u16(rom, a + 4), 'unknown_06': u8(rom, a + 6),
            # index = number of freed areas; 100 - value is the attack %
            'safe_percent': list(at(rom, a + 7, 31))}


def read_town(rom, loc):
    a = TOWN + 96 * loc
    mask = u32(rom, a)
    stock = [u16(rom, a + 4 + 2 * k) for k in range(30)]
    return {'discount_item_types': [t + 1 for t in range(32) if mask >> t & 1],
            'items_by_freed_areas': {k + 1: v for k, v in enumerate(stock) if v},
            'fee_surcharge_percent_unfreed': u16(rom, a + 64),
            'fee_discount_percent_by_freed': list(at(rom, a + 66, 30))}


def clan_address(rom, loc):
    """The 27-byte record a clan spawned at `loc` takes its movement from."""
    return CLAN + CLAN_STRIDE * u8(rom, REF + REF_STRIDE * (LOC_REF + loc) + 6)


def clan_move(rom, loc):
    """(behaviour, goal): bits 10..12 and 13..20 of the record."""
    v = u32(rom, clan_address(rom, loc)) >> 10
    return v & 7, v >> 3 & 0xFF


def goal_text(goal):
    """0 none, 'sN' slot N, otherwise a location id."""
    return 's%d' % (goal & 0x7F) if goal & 0x80 else str(goal)


def read_cards(rom):
    out = []
    for i in range(STAGES):
        row = {'stage': i}
        for name, off, count in CARD_TIERS:
            row[name] = list(at(rom, CARD_STOCK + CARD_STRIDE * i + off, count))
        out.append(row)
    return out


def new_game(rom):
    ops = [u16(rom, a) for a, _ in NEWGAME]
    ok = all(u16(rom, a) & 0xFF00 == want for a, want in NEWGAME)
    placed = {(ops[0] & 0xFF) + 1: (ops[1] & 0xFF) + 1,
              (ops[2] & 0xFF) + 1: (ops[3] & 0xFF) + 1}
    op = u16(rom, NEWGAME_AWARD)
    return placed, op & 0xFF, ok and op & 0xFF00 == 0x2100


def decode_all(rom):
    names = [decode(rom, p) for p in pointer_table(rom, UNIT_NAMES)]
    mnames = [decode(rom, p) for p in pointer_table(rom, MISSION_NAMES)]
    missions = read_missions(rom, mnames)
    desc, desc_range = descriptions(rom)
    placed, first_award, newgame_ok = new_game(rom)

    def item(i):
        if not 0 < i < ITEMS:
            return 'mission item %d' % (i - ITEMS + 1) if i >= ITEMS else ''
        return names[u16(rom, ITEM + ITEM_STRIDE * i)]

    locations = []
    for loc in range(1, N + 1):
        ref = read_ref(rom, LOC_REF + loc)
        row = {
            'location': loc,
            'name': names[NAME_BASE + loc],
            'type': u32(rom, TYPE + 4 * (loc - 1)),
            'label_tiles': u8(rom, LABEL_WIDTH + loc - 1) + 5,
            'label_tile_offset': u16(rom, LABEL_TILE + 2 * (loc - 1)),
            'description_id': desc.get(loc, (0, ''))[0],
            'description': desc.get(loc, (0, ''))[1],
            'battle_record': LOC_REF + loc,
            'encounters': ref['encounters'],
            'maps': [u8(rom, ENC + ENC_STRIDE * e + 2)
                     for e in ref['encounters']],
            'clan_weight': u8(rom, CLAN_WEIGHT + loc - 1),
            'clan_behaviour': clan_move(rom, loc)[0],
            'clan_goal': goal_text(clan_move(rom, loc)[1]),
            'turf': read_turf(rom, loc),
            'awarded_by': [m['id'] for m in missions
                           if (VAR_SYMBOL, 3, loc) in m['success']],
            'area_enabled_by': [m['id'] for m in missions
                                if (FLAG_AREA + loc, 3, 1) in m['success']],
            'area_cleared_by': [m['id'] for m in missions
                                if (FLAG_AREA + loc, 3, 0) in m['success']],
            'missions_referring': [m['id'] for m in missions
                                   if m['location'] == loc],
        }
        if row['type'] == 7:
            f = at(rom, FACILITY + 8 * (loc - 2), 8) if loc >= 2 else bytes(8)
            row['facilities'] = {n: f[1 + k] for k, n in enumerate(FACILITIES)
                                 if f[1 + k]}
            if loc >= 2:
                row['town'] = read_town(rom, loc)
        locations.append(row)

    treasure = []
    for base, count, rule, byte in TREASURE:
        for k in range(count):
            t, pad, it = struct.unpack_from('<BBH', rom, base - B + 4 * k)
            treasure.append({'record_byte': byte, 'code': k + 1, 'rule': rule,
                             'types': [t], 'pad': pad, 'reward': it,
                             'reward_name': item(it)})
    for k in range(PAIRS):
        a, b, it = struct.unpack_from('<BBH', rom,
                                      TREASURE_PAIRS - B + 4 * k)
        treasure.append({'record_byte': 11, 'code': k + 1,
                         'rule': 'two and two', 'types': [a, b], 'pad': 0,
                         'reward': it, 'reward_name': item(it)})
    pool = [u16(rom, TREASURE_POOL + 2 * k) for k in range(POOL)]

    return {
        'slots': read_slots(rom),
        'paths': read_paths(rom),
        'locations': locations,
        'treasure': treasure,
        'treasure_pool': [{'code': 0x81 + k, 'reward': v, 'name': item(v)}
                          for k, v in enumerate(pool) if v],
        'locked_slots': {'9': 'Ambervale', '28': 'Bervenia Palace'},
        'clan_spawn_percent_by_count': list(at(rom, CLAN_CHANCE, 4)),
        'clan_rules': {r[0]: (u16(rom, r[1]) & 0xFF) // r[3]
                       for r in CLAN_RULES},
        'card_stock_by_stage': read_cards(rom),
        'new_game': {'placed_location_to_slot': placed,
                     'first_award': first_award, 'constants_ok': newgame_ok},
    }, {'missions': missions, 'desc_range': desc_range, 'pool': pool}


# ----------------------------------------------------------------- checks

class Checks:
    def __init__(self):
        self.failed = 0

    def row(self, label, ok, detail):
        self.failed += not ok
        print('  [%s] %-60s %s' % ('ok' if ok else 'FAIL', label, detail))


def reciprocal(rom, bias):
    """Paths named by exactly two slots that also name each other."""
    links = {}
    for i in range(N):
        r = at(rom, SLOT + SLOT_STRIDE * i, SLOT_STRIDE)
        for k in range(4):
            if r[2 + 4 * k]:
                links.setdefault(r[2 + 4 * k], []).append(
                    (i + 1, r[3 + 4 * k] + bias))
    return sum(1 for v in links.values()
               if len(v) == 2 and v[0] == v[1][::-1])


def geometry(data, shift):
    """(exact, within one pixel): polyline end against the two slots."""
    slots, paths = data['slots'], data['paths']
    exact = near = 0
    for p in paths:
        ends = [s for s in slots
                if any(l['path'] == p['path'] for l in s['links'])]
        if len(ends) != 2:
            continue
        a, b = ends
        last = paths[(p['path'] - 1 + shift) % len(paths)]['points'][-1]
        dx, dy = b['x'] - a['x'] - last[0], b['y'] - a['y'] - last[1]
        exact += dx == 0 and dy == 0
        near += abs(dx) <= 1 and abs(dy) <= 1
    return exact, near


def run_checks(rom, data, extra):
    c = Checks()
    locs = data['locations']
    missions = extra['missions']
    by_name = {l['name']: l['location'] for l in locs}

    print('slots and paths')
    got, ctl = reciprocal(rom, 1), reciprocal(rom, 0)
    c.row('45 paths, each in two slots naming each other', got == PATHS
          and ctl == 0, '%d/45; control (neighbour not 0-based) %d' % (got, ctl))
    ex, near = geometry(data, 0)
    cex, cnear = geometry(data, 1)
    c.row('polyline ends on the other slot (1 px tolerance)',
          near == PATHS and cnear <= 2,
          '%d/45 (%d exact); control (next path) %d' % (near, ex, cnear))
    p = data['paths']
    abut = sum(a['addr'] + 2 * a['length'] == b['addr'] for a, b in zip(p, p[1:]))
    c.row('point lists abut and end at the path table', abut == PATHS - 1
          and p[-1]['addr'] + 2 * p[-1]['length'] == PATH
          and PATH + 8 * PATHS == CRC_TABLE,
          '%d/44, last ends 0x%08X' % (abut, p[-1]['addr'] + 2 * p[-1]['length']))

    print('locations')
    rng = extra['desc_range']
    c.row('description ids fill one message range exactly', rng is not None
          and rng[2] - rng[1] + 1 == N
          and [l['description_id'] for l in locs] == list(range(rng[1], rng[2] + 1)),
          str(rng))
    for word, fac in (('prison', 'prison'), ('monster bank', 'monster bank')):
        said = [l['name'] for l in locs
                if word in l['description'].lower().replace('\n', ' ')]
        has = [l['name'] for l in locs if fac in l.get('facilities', {})]
        c.row('town menu %s = the town whose text says so' % fac,
              said == has and len(has) == 1, '%s / %s' % (has, said))
    towns = [l['location'] for l in locs if l['type'] == 7]
    jagd = [l['location'] for l in locs if l['name'].startswith('Jagd ')]
    c.row('type 7 = the six towns, type 8 = the three "Jagd" places',
          towns == [1, 2, 3, 4, 5, 6]
          and jagd == [l['location'] for l in locs if l['type'] == 8],
          '%s %s' % (towns, jagd))
    w = [l['label_tiles'] for l in locs]
    off = [l['label_tile_offset'] for l in locs]
    fit = sum(off[i + 1] - off[i] == 2 * w[i] for i in range(N - 1))
    ctl = sum(off[i + 1] - off[i] == 2 * w[i + 1] for i in range(N - 1))
    c.row('name banner offsets step by twice the width', fit == N - 1
          and ctl < N - 1, '%d/29; control (next width) %d' % (fit, ctl))

    print('battles')
    good = sum(read_ref(rom, LOC_REF + i)['location'] == i
               and read_ref(rom, LOC_REF + i)['selector'] == i
               for i in range(1, N + 1))
    ctl = sum(read_ref(rom, i)['location'] == i for i in range(1, N + 1))
    c.row('record 225+n of 0x08563A70 belongs to location n', good == N
          and ctl < 5, '%d/30; control (record n) %d' % (good, ctl))
    enc = [e for l in locs for e in l['encounters']]
    c.row('their encounter ids are 60 consecutive distinct ids',
          len(set(enc)) == 60 and max(enc) - min(enc) == 59,
          '%d..%d, %d distinct' % (min(enc), max(enc), len(set(enc))))
    helps = [l for l in locs if l['turf']['help_mission']]

    def help_hits(step):
        n = 0
        for l in helps:
            loc = (l['location'] - 7 + step) % 24 + 7
            m = missions[locs[loc - 1]['turf']['help_mission']]
            n += m['name'].startswith('Help') and m['location'] == l['location']
        return n
    c.row('turf row -> "Help" mission -> reference record -> same place',
          len(helps) == 23 and help_hits(0) == 23 and help_hits(1) == 0,
          '%d/%d; control (next row) %d' % (help_hits(0), len(helps),
                                            help_hits(1)))

    print('missions that change the map')
    ng = data['new_game']
    awarded = {l['location'] for l in locs if l['awarded_by']}
    start = set(ng['placed_location_to_slot']) | {ng['first_award']}
    c.row('new-game instructions are the expected movs', ng['constants_ok'],
          'placed %s, first award %d' % (ng['placed_location_to_slot'],
                                         ng['first_award']))
    c.row('new game + mission awards cover all 30, no overlap',
          awarded | start == set(range(1, N + 1)) and not awarded & start,
          '%d awarded, start %s' % (len(awarded), sorted(start)))
    free = [l for l in locs if l['area_cleared_by']
            and missions[l['area_cleared_by'][-1]]['id'] >= 255]
    ids = sorted(l['area_cleared_by'][-1] for l in free)
    c.row('one area mission for each of locations 7..30',
          [l['location'] for l in free] == list(range(7, 31))
          and ids == list(range(255, 279)), '%d, missions %d..%d'
          % (len(free), ids[0], ids[-1]))
    named = [(by_name[n], l['location']) for l in free for n in by_name
             if n == missions[l['area_cleared_by'][-1]]['name']]
    c.row('area missions named as a place clear that place',
          len(named) >= 12 and all(a == b for a, b in named),
          '%d/%d' % (sum(a == b for a, b in named), len(named)))

    print('facilities, clans, cards')
    towns = {l['location']: l.get('facilities', {}) for l in locs
             if l['type'] == 7 and l['location'] > 1}
    c.row('pub and shop value = town - 1; the rest are 0 or 1', all(
          f.get('pub') == f.get('shop') == t - 1
          and all(f.get(n, 1) == 1 for n in FACILITIES[2:])
          for t, f in towns.items()), '%d towns' % len(towns))
    good = sum(u8(rom, clan_address(rom, i)) == i for i in range(1, N + 1))
    c.row('clan record of location n starts with n', good == N,
          '%d/30' % good)
    moves = [clan_move(rom, i)[0] for i in range(1, N + 1)]
    c.row('clan behaviours are inside the 6-entry jump table',
          all(b < len(BEHAVIOURS) for b in moves),
          str({b: moves.count(b) for b in sorted(set(moves))}))
    c.row('clan rule immediates sit in the expected instructions',
          all(u16(rom, r[1]) >> 8 == r[2] for r in CLAN_RULES),
          str(data['clan_rules']))
    used = [x for row in data['card_stock_by_stage']
            for n, _, _ in CARD_TIERS for x in row[n]]
    c.row('card stock ids are law card ids 1..176',
          all(0 < x <= 176 for x in used), '%d entries' % len(used))

    print('treasure')
    pairs = {frozenset(t['types']) for t in data['treasure']
             if t['record_byte'] == 11 and len(set(t['types'])) == 2}
    c.row('the two-and-two table is every pair of the 8 types',
          len(pairs) == PAIRS and set().union(*pairs) == set(range(1, 9)),
          '%d distinct pairs' % len(pairs))
    one = sorted(t['types'][0] for t in data['treasure']
                 if t['record_byte'] == 10)
    c.row('the two-of-a-kind table has each type once', one == list(range(1, 9)),
          str(one))
    pool = extra['pool']
    c.row('random pool: 21 rewards then zero (codes are rand % 21)',
          all(pool[:21]) and pool[21] == 0, '%d' % sum(map(bool, pool)))

    print('code loads each table')
    tables = [SLOT, PATH, TYPE, LABEL_WIDTH, LABEL_TILE, DESC_ID, TREASURE_PAIRS,
              TREASURE_POOL, FACILITY, TURF, CLAN_CHANCE, CLAN_WEIGHT,
              TREASURE[0][0], TREASURE[1][0], TREASURE[2][0],
              CLAN, CARD_STOCK]
    loaded = sum(bool(pointers_to(rom, t, t + 1)[0]) for t in tables)
    c.row('a PC-relative load holds each table base', loaded == len(tables),
          '%d/%d' % (loaded, len(tables)))
    return c.failed


# ----------------------------------------------------------------- output

def write(data, extra, out):
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, 'worldmap.json'), 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=1)

    def tsv(name, head, rows):
        with open(os.path.join(out, name), 'w', encoding='utf-8') as f:
            for r in [head] + rows:
                f.write('\t'.join(str(x) for x in r) + '\n')

    mn = [m['name'] for m in extra['missions']]

    def ms(ids):
        return ', '.join('%d %s' % (i, mn[i]) for i in ids)

    tsv('locations.tsv',
        ['location', 'name', 'type', 'type label', 'encounters', 'maps',
         'facilities', 'awarded by', 'area enabled by', 'area cleared by',
         'help mission', 'days', 'attack interval', 'missions referring',
         'description'],
        [[l['location'], l['name'], l['type'], TYPE_NAMES.get(l['type'], '?'),
          l['encounters'], l['maps'], ', '.join(l.get('facilities', {})),
          ms(l['awarded_by']), ms(l['area_enabled_by']),
          ms(l['area_cleared_by']), l['turf']['help_mission'],
          l['turf']['days_to_respond'], l['turf']['interval'],
          len(l['missions_referring']), l['description'].replace('\n', ' ')]
         for l in data['locations']])
    tsv('slots.tsv', ['slot', 'x', 'y', 'neighbours (slot:path)'],
        [[s['slot'], s['x'], s['y'],
          ' '.join('%d:%d' % (l['slot'], l['path']) for l in s['links'])]
         for s in data['slots']])
    tsv('paths.tsv', ['path', 'length', 'points (dx,dy from lower slot)'],
        [[p['path'], p['length'],
          ' '.join('%d,%d' % tuple(q) for q in p['points'])]
         for p in data['paths']])
    tsv('treasure.tsv', ['record byte', 'code', 'rule', 'types', 'reward', 'name'],
        [[t['record_byte'], t['code'], t['rule'], t['types'], t['reward'],
          t['reward_name']] for t in data['treasure']]
        + [['any', t['code'], 'random', '', t['reward'], t['name']]
           for t in data['treasure_pool']])


# ----------------------------------------------------------------- editing

class Field:
    """One TSV cell: how to read it, parse it and put it back."""

    def __init__(self, read, write, parse=None, show=str):
        self.read, self.write, self.show = read, write, show
        self.parse = parse or (lambda t: int(t, 0))


def _in(value, lo, hi):
    if not lo <= value <= hi:
        raise ValueError('%d is outside %d..%d' % (value, lo, hi))
    return value


def num(addr, size=1, lo=0, hi=None):
    top = (1 << 8 * size) - 1 if hi is None else hi

    def read(buf):
        return int.from_bytes(at(buf, addr, size), 'little')

    def write(b, v):
        b.write(addr, _in(v, lo, top).to_bytes(size, 'little'))
    return Field(read, write)


def nums(addr, count, size=1, lo=0, hi=None):
    """A space separated list of exactly `count` integers."""
    cells = [num(addr + size * k, size, lo, hi) for k in range(count)]

    def parse(t):
        v = [int(x, 0) for x in t.split()]
        if len(v) != count:
            raise ValueError('%d values, need %d' % (len(v), count))
        return v

    def write(b, v):
        for cell, x in zip(cells, v):
            if cell.read(b.buf) != x:
                cell.write(b, x)
    return Field(lambda buf: [c.read(buf) for c in cells], write, parse,
                 lambda v: ' '.join(map(str, v)))


def coordinate(addr):
    def write(b, v):
        if v % 8:
            raise ValueError('%d is not a multiple of 8' % v)
        b.write(addr, bytes([_in(v // 8, 0, 255)]))
    return Field(lambda buf: u8(buf, addr) * 8, write)


def link(slot, k):
    """'slot:path', or empty for none."""
    addr = SLOT + SLOT_STRIDE * (slot - 1) + 2 + 4 * k

    def read(buf):
        path, other = at(buf, addr, 2)
        return (other + 1, path) if path else None

    def parse(t):
        if not t.strip():
            return None
        other, path = (int(x) for x in t.split(':'))
        return _in(other, 1, N), _in(path, 1, PATHS)

    return Field(read, lambda b, v: b.write(
        addr, bytes([v[1], v[0] - 1] if v else [0, 0])), parse,
        lambda v: '%d:%d' % v if v else '')


def points(rom, path):
    """A polyline.  It may shrink, or grow back up to its room in the ROM."""
    head = PATH + 8 * (path - 1)
    addr = u32(rom, head + 4)
    starts = [u32(rom, PATH + 8 * i + 4) for i in range(PATHS)]
    room = (min([p for p in starts if p > addr], default=PATH) - addr) // 2

    def read(buf):
        raw = at(buf, addr, 2 * u32(buf, head))
        return [struct.unpack_from('bb', raw, 2 * k)
                for k in range(len(raw) // 2)]

    def parse(t):
        v = [tuple(int(x) for x in p.split(',')) for p in t.split()]
        if any(len(p) != 2 for p in v):
            raise ValueError('points are dx,dy pairs')
        return v

    def write(b, v):
        _in(len(v), 1, min(room, 255))
        b.write(addr, b''.join(struct.pack('bb', _in(x, -128, 127),
                                           _in(y, -128, 127)) for x, y in v))
        b.write(head, struct.pack('<I', len(v)))
    return Field(read, write, parse,
                 lambda v: ' '.join('%d,%d' % p for p in v))


def discount_types(addr):
    def read(buf):
        return [t + 1 for t in range(32) if u32(buf, addr) >> t & 1]

    def write(b, v):
        mask = sum(1 << (_in(t, 1, 32) - 1) for t in set(v))
        b.write(addr, struct.pack('<I', mask))
    return Field(read, write, lambda t: sorted({int(x) for x in t.split()}),
                 lambda v: ' '.join(map(str, v)))


def signed_bytes(addr, count):
    """A space separated list of `count` signed bytes."""
    def parse(t):
        v = [_in(int(x, 0), -128, 127) for x in t.split()]
        if len(v) != count:
            raise ValueError('%d values, need %d' % (len(v), count))
        return v
    return Field(
        lambda buf: list(struct.unpack_from('%db' % count, buf, addr - B)),
        lambda b, v: b.write(addr, struct.pack('%db' % count, *v)), parse,
        lambda v: ' '.join(map(str, v)))


def animations(rom):
    """(name, animation, step, address of {u16 picture, u16 frames},
    pictures in the bank) of every step of the world map's scripts."""
    for name, script, bank in ANIMS:
        pictures = u32(rom, bank) // 4
        for k in range(u32(rom, script) // 4):
            at = script + u32(rom, script + 4 * k)
            for step in range(u16(rom, at)):
                yield name, k, step, at + 2 + 4 * step, pictures


def piece_list(slot, others):
    def read(buf):
        return worldscreen.read_list(buf, worldscreen.address(buf, slot))
    return Field(read, lambda b, v: worldscreen.write_list(b, slot, others, v),
                 worldscreen.parse, worldscreen.show)


def colours(addr):
    """16 colours as BGR555 hex words."""
    def parse(t):
        v = [_in(int(x, 16), 0, 0xFFFF) for x in t.split()]
        if len(v) != 16:
            raise ValueError('%d colours, need 16' % len(v))
        return v
    return Field(lambda buf: list(struct.unpack_from('<16H', buf, addr - B)),
                 lambda b, v: b.write(addr, struct.pack('<16H', *v)), parse,
                 lambda v: ' '.join('%04X' % c for c in v))


def clan_field(rom, loc, goal):
    addr = clan_address(rom, loc)
    shift, width = (13, 8) if goal else (10, 3)
    mask = (1 << width) - 1

    def write(b, v):
        word = u32(b.buf, addr) & ~(mask << shift)
        b.write(addr, struct.pack('<I', word | v << shift))

    def parse(t):
        if not goal:
            return _in(int(t), 0, len(BEHAVIOURS) - 1)
        if t.startswith('s'):
            return 0x80 | _in(int(t[1:]), 1, N)
        return _in(int(t), 0, N)

    return Field(lambda buf: u32(buf, addr) >> shift & mask, write, parse,
                 goal_text if goal else str)


def rule(addr, opcode, scale, lo, hi):
    def read(buf):
        if u16(buf, addr) >> 8 != opcode:
            raise ValueError('0x%08X is not the expected instruction' % addr)
        return (u16(buf, addr) & 0xFF) // scale
    return Field(read, lambda b, v: b.write(
        addr, struct.pack('<H', opcode << 8 | _in(v, lo, hi) * scale)))


def shifted(addr, reg=0, what='flag'):
    """movs rN, #n then lsls rN, rN, #3: a number that is a multiple of 8."""
    def read(buf):
        movs, lsls = u16(buf, addr), u16(buf, addr + 2)
        if movs >> 8 != 0x20 + reg or lsls != 0x00C0 | reg << 3 | reg:
            raise ValueError('0x%08X is not the expected instruction' % addr)
        return (movs & 0xFF) * 8

    def write(b, v):
        if _in(v, 0, 0x5F8) % 8:
            raise ValueError('the %s must be a multiple of 8' % what)
        b.write(addr, struct.pack('<H', (0x20 + reg) << 8 | v // 8))
    return Field(read, write)


def code_rule(lo, hi, sites, even):
    """One number that every one of `sites` must hold."""
    def read(buf):
        out = set()
        for addr, opcode, delta, *scale in sites:
            if u16(buf, addr) >> 8 != opcode:
                raise ValueError('0x%08X is not the expected instruction'
                                 % addr)
            held = (u16(buf, addr) & 0xFF) - delta
            step = scale[0] if scale else 1
            out.add(held // step if held % step == 0 else -1 - held)
        if len(out) != 1:
            raise ValueError('the instructions at %s disagree' % ', '.join(
                '0x%08X' % site[0] for site in sites))
        return out.pop()

    def write(b, v):
        _in(v, lo, hi)
        if even and v % 2:
            raise ValueError('%d: the slide moves by 2, must be even' % v)
        for addr, opcode, delta, *scale in sites:
            held = v * (scale[0] if scale else 1) + delta
            b.write(addr, struct.pack('<H', opcode << 8 | held))
    return Field(read, write)


def word_rule(addr, base):
    """The word index in a `ldr rX, [rX, #4 * word]`."""
    def read(buf):
        if u16(buf, addr) & ~0x07C0 != base:
            raise ValueError('0x%08X is not the expected instruction' % addr)
        return u16(buf, addr) >> 6 & 31

    def write(b, v):
        if v not in WORD_IDS or v > 31:
            raise ValueError('%d is not a word of words.tsv below 32' % v)
        b.write(addr, struct.pack('<H', base | v << 6))
    return Field(read, write)


def rules():
    out = [((name,), what, {'value': rule(addr, 0x21, 1, 0, 254)})
           for name, addr, what in EFFECT_RULES]
    out += [((name,), what, {'value': num(addr, 4, 0, 0x5FF)})
            for name, addr, what in FLAG_RULES]
    out.append((('card_keeper_flag',),
                'story flag without which a town has no card keeper',
                {'value': shifted(CARD_RULE)}))
    out += [((name,), what, {'value': code_rule(lo, hi, sites,
                                                name == 'buttons_y')})
            for name, lo, hi, what, sites in CODE_RULES + WINDOW_RULES
            + HELP_RULES]
    out.append((('law_help',), 'message of law n is this + n, a multiple of 8',
                {'value': shifted(LAW_HELP, 2, 'message')}))
    out.append((('law_recommend_help',),
                'message beside the recommended law, this + n of the day law',
                {'value': num(LAW_RECOMMEND_HELP, 4, 0, 0xFFFF)}))
    out += [((name,), 'word of this line of a town menu',
             {'value': word_rule(addr, base)})
            for name, addr, base in WORD_RULES]
    return out


def word(slot):
    """A string a pointer names; a new one goes to free space."""
    return Field(lambda buf: decode(buf, u32(buf, slot)),
                 lambda b, v: b.set_u32(slot, b.alloc(names_tsv.encode(v))),
                 str, str)


def halves(addr, count):
    """`count` u16 in hex."""
    def parse(t):
        out = [int(v, 16) for v in t.split()]
        if len(out) != count or any(not 0 <= v <= 0xFFFF for v in out):
            raise ValueError('%d halfwords of 4 hex digits' % count)
        return out

    def write(b, v):
        b.write(addr, struct.pack('<%dH' % count, *v))

    return Field(lambda buf: [u16(buf, addr + 2 * i) for i in range(count)],
                 write, parse, lambda v: ' '.join('%04x' % n for n in v))


def law_maps(rom):
    out = []
    line = 0
    for base, lines in LAW_HEAD:
        for n in range(lines):
            out.append((('head', 0, line), None, {'tiles': halves(
                base + 2 * LAW_HEAD_WIDTH * n, LAW_HEAD_WIDTH)}))
            line += 1
    for name, table, lines in LAW_MAPS:
        for kind in range(LAW_KINDS):
            base = u32(rom, table + 4 * kind)
            out += [((name, kind, n), None, {'tiles': halves(
                base + 2 * LAW_WIDTH * n, LAW_WIDTH)})
                for n in range(lines)]
    return out


def tables(rom):
    """{file: (key columns, [(key, name or None, {column: Field})])}."""
    names = [decode(rom, p) for p in pointer_table(rom, UNIT_NAMES)]
    ids = [u16(rom, DESC_ID + 2 * i) for i in range(1, N + 1)]
    locs = range(1, N + 1)
    out = {}

    rows = []
    for s in locs:
        base = SLOT + SLOT_STRIDE * (s - 1)
        fields = {'x': coordinate(base), 'y': coordinate(base + 1)}
        for k in range(4):
            fields['link%d' % (k + 1)] = link(s, k)
        rows.append(((s,), None, fields))
    out['slots'] = (['slot'], rows)
    out['paths'] = (['path'], [((p,), None, {'points': points(rom, p)})
                               for p in range(1, PATHS + 1)])

    rows = []
    for n in locs:
        turf = TURF + TURF_STRIDE * n
        rows.append(((n,), names[NAME_BASE + n], {
            'type': num(TYPE + 4 * (n - 1), 4, 1, 8),
            'description_id': num(DESC_ID + 2 * n, 2, min(ids), max(ids)),
            'clan_weight': num(CLAN_WEIGHT + n - 1),
            'attack_interval': num(turf + 1),
            'days_to_respond': num(turf + 2, 2),
            'help_mission': num(turf + 4, 2, 0, MISSIONS - 1),
            'safe_percent': nums(turf + 7, 31, 1, 0, 100)}))
    out['locations'] = (['location'], rows)

    rows = []
    for n in range(2, 7):
        base = FACILITY + 8 * (n - 2) + 1
        rows.append(((n,), names[NAME_BASE + n], {
            f: num(base + k, 1, 0, FACILITY_MAX[k])
            for k, f in enumerate(FACILITIES)}))
    out['facilities'] = (['location'], rows)

    rows = []
    for n in range(2, 7):
        base = TOWN + 96 * n
        rows.append(((n,), names[NAME_BASE + n], {
            'discount_item_types': discount_types(base),
            'items_by_freed_areas': nums(base + 4, 30, 2, 0, ITEMS - 1),
            'fee_surcharge_percent_unfreed': num(base + 64, 2),
            'fee_discount_percent_by_freed': nums(base + 66, 30)}))
    out['towns'] = (['location'], rows)

    out['clans'] = (['location'], [(
        (n,), names[NAME_BASE + n], {
            'behaviour': clan_field(rom, n, False),
            'goal': clan_field(rom, n, True)}) for n in locs])
    out['clan_chance'] = (['active_clans'], [(
        (i,), None, {'percent_minus_1': num(CLAN_CHANCE + i, 1, 0, 100)})
        for i in range(4)])
    out['clan_rules'] = (['rule'], [(
        (r[0],), None, {'value': rule(*r[1:])}) for r in CLAN_RULES])

    rows = []
    for base, count, _, byte in TREASURE:
        rows += [((byte, k + 1), None, {
            'type1': num(base + 4 * k, 1, 1, 8),
            'reward': num(base + 4 * k + 2, 2)}) for k in range(count)]
    rows += [((11, k + 1), None, {
        'type1': num(TREASURE_PAIRS + 4 * k, 1, 1, 8),
        'type2': num(TREASURE_PAIRS + 4 * k + 1, 1, 1, 8),
        'reward': num(TREASURE_PAIRS + 4 * k + 2, 2)}) for k in range(PAIRS)]
    # the random pool: 21 entries are reachable (rand % 21)
    rows += [(('random', 0x81 + k), None, {
        'reward': num(TREASURE_POOL + 2 * k, 2)}) for k in range(21)]
    out['treasure'] = (['record_byte', 'code'], rows)

    out['cards'] = (['stage'], [((i,), None, {
        n: nums(CARD_STOCK + CARD_STRIDE * i + o, c, 1, 0, 176)
        for n, o, c in CARD_TIERS}) for i in range(STAGES)])
    out['anims'] = (['sprite', 'animation', 'step'], [
        ((name, k, step), None, {'picture': num(a, 2, 0, pictures - 1),
                                 'frames': num(a + 2, 2)})
        for name, k, step, a, pictures in animations(rom)])
    out['hud'] = (['panel'], [((name,), None, {'tiles': nums(a, n, 2)})
                              for name, a, n in HUD])
    out['motion'] = (['motion'], [(('place_drop',), None, {
        'y': signed_bytes(DROP, DROP_FRAMES)})])
    found = worldscreen.lists(rom, [(name, bank) for name, _, bank in ANIMS])
    slots = [s for _, _, s in found]
    out['pieces'] = (['list', 'picture'], [
        ((name, i), None, {'pieces': piece_list(slot, slots)})
        for name, i, slot in found])
    out['palettes'] = (['mode', 'layer', 'row'], [
        ((mode, layer, row), None, {'colours': colours(
            worldscreen.palette_address(rom, mode, i, row))})
        for mode in range(worldscreen.MODES)
        for i, layer in enumerate(('bg', 'obj')) for row in range(16)])
    out['menus'] = (['menu', 'row'], [
        ((name, k), None, {'ui': num(a + 2 * k, 2, 0, 0x7FFF)})
        for name, a, n in MENUS for k in range(n)])
    out['rules'] = (['rule'], rules())
    out['words'] = (['id'], [((i,), None, {'text': word(WORDS + 4 * i)})
                             for i in WORD_IDS])
    out['cardlabels'] = (['id'], [((i,), None, {
        'text': word(CARD_LABELS[0] + 4 * i)})
        for i in range(CARD_LABELS[1])])
    out['lawmaps'] = (['map', 'kind', 'line'], law_maps(rom))
    out['titles'] = (['title'], [((i,), None, {
        'tiles': num(TITLES + 4 * i, 1, 0, 6),
        'first': num(TITLES + 4 * i + 1),
        'picture': num(TITLES + 4 * i + 2, 1, 0, worldpics.TITLE_COUNT - 1)})
        for i in range(1, TITLE_COUNT + 1)])
    # dispatched missions: the score's weights (080CF310), a grade's chance
    # and bonus (080D0B48, 08047870), jobs' keys, the random reward items
    out['dispatch_weights'] = (['stat'], [((stat,), None, {
        'divide_by': num(WEIGHTS + 2 * i, 1, 1), 'times': num(WEIGHTS + 2 * i + 1)})
        for i, stat in enumerate(WEIGHT_NAMES)])
    out['dispatch_grades'] = (['grade'], [((g,), None, {
        'chance_in_256': num(ODDS + 4 * g),
        'gil_bonus_percent': num(BONUS + 4 * (g - 1) + 1),
        'ap_bonus_percent': num(BONUS + 4 * (g - 1) + 2)})
        for g in range(1, 6)])
    out['place_help'] = (['location'], [
        ((n,), names[NAME_BASE + n],
         {'message': num(PLACE_HELP + 2 * n, 2)}) for n in locs])
    base, count = MESSAGE_BANKS
    out['message_banks'] = (['entry'], [((n,), None, {
        'bank': num(base + 8 * n, 1, 0, 26),
        'first': num(base + 8 * n + 2, 2),
        'last': num(base + 8 * n + 4, 2)}) for n in range(count)])
    out['item_icons'] = (['item'], [((n,), None, {
        'kind': num(ITEM_ICONS[0] + 16 * n)})
        for n in range(ITEM_ICONS[1], ITEM_ICONS[2])])
    out['rumors'] = (['rumor'], [((n,), None, {
        'title': num(RUMORS[0] + 8 * n, 1, 0, 91),
        'pub': num(RUMORS[0] + 8 * n + 1, 1, 0, N),
        'flag': num(RUMORS[0] + 8 * n + 2, 2),
        'value': num(RUMORS[0] + 8 * n + 4),
        'until_flag': num(RUMORS[0] + 8 * n + 5, 2),
        'until_value': num(RUMORS[0] + 8 * n + 7)})
        for n in range(1, RUMORS[1])])
    out['pub_windows'] = (['window'], [((n,), None, {
        'x': num(PUB_WINDOWS[0] + 16 * n, 1, 0, 29),
        'y': num(PUB_WINDOWS[0] + 16 * n + 1, 1, 0, 19),
        'width': num(PUB_WINDOWS[0] + 16 * n + 2, 1, 1, 28),
        'rows': num(PUB_WINDOWS[0] + 16 * n + 3, 1, 1, 8)})
        for n in range(1, PUB_WINDOWS[1])])
    out['pub_heights'] = (['lines'], [((n,), None, {
        'y': num(PUB_HEIGHTS[0] + n, 1, 0, 17)})
        for n in range(PUB_HEIGHTS[1])])
    out['job_keys'] = (['job'], [((j,), None, {
        'key': num(JOB_KEYS + 2 * j + 1, 1, 0, 63)}) for j in range(43)])
    out['reward_pools'] = (['pool'], [((n,), None, {
        'items': nums(POOLS + 40 * n, 20, 2, 0, ITEMS - 1)})
        for n in range(8)])
    out['digits'] = (['digit'], [
        ((d,), None, {'width': num(
            worldscreen.WIDTHS + worldscreen.DIGIT_GLYPH + d, 1, 0, 16)})
        for d in range(10)])
    return out


def dump_tables(rom, outdir):
    os.makedirs(outdir, exist_ok=True)
    for name, (keys, rows) in tables(rom).items():
        cols = []
        for _, _, fields in rows:
            cols += [c for c in fields if c not in cols]
        named = rows[0][1] is not None
        path = os.path.join(outdir, name + '.tsv')
        with open(path, 'w', encoding='utf-8', newline='') as f:
            w = csv.writer(f, delimiter='\t', lineterminator='\n')
            w.writerow(keys + ['name'] * named + cols)
            for key, label, fields in rows:
                w.writerow(list(key) + [label] * named + [
                    fields[c].show(fields[c].read(rom)) if c in fields else ''
                    for c in cols])
        print('%-12s %3d rows -> %s' % (name, len(rows), path))
    worldpics.export(rom, outdir)
    with open(os.path.join(outdir, 'screen.tsv'), 'w', encoding='utf-8',
              newline='') as f:
        f.write(PLAYER_ONLY + 'name\tvalues\twhat\n')
        f.writelines('%s\t%s\t%s\n' % row for row in SCREEN)


def check_edit(rom, new):
    """Refuse what the game's code could not survive."""
    band = {name: f['value'] for (name,), _, f in rules()
            if name.startswith('camera_')}
    if band['camera_top'].read(new) > band['camera_bottom'].read(new):
        raise SystemExit('rules.tsv: camera_top is below camera_bottom')
    now = {name: f['value'].read(new) for (name,), _, f in rules()
           if name.endswith(('_x', '_y', '_width', '_rows'))}
    for kind, x in (('foot', None), ('system', 11), ('info', None),
                    ('town', None)):
        x = now[kind + '_x'] if x is None else x
        if x + now[kind + '_width'] > 30:
            raise SystemExit('rules.tsv: the %s window leaves the screen'
                             % kind)
    if now['list_y'] + 3 + 2 * now['list_rows'] > 20:
        raise SystemExit('rules.tsv: the Area List leaves the screen')
    if at(new, SLOT, SLOT_STRIDE * N) != at(rom, SLOT, SLOT_STRIDE * N):
        links = {}
        for i in range(N):
            r = at(new, SLOT + SLOT_STRIDE * i, SLOT_STRIDE)
            for k in range(4):
                if r[2 + 4 * k]:
                    links.setdefault(r[2 + 4 * k], []).append((i, r[3 + 4 * k]))
        for p, v in sorted(links.items()):
            if len(v) != 2 or v[0] != v[1][::-1]:
                raise SystemExit('slots.tsv: path %d must be named by two '
                                 'slots that name each other' % p)
    # 080CBF34 redraws until it gets a non-zero card
    for row in read_cards(new):
        for tier, _, _ in CARD_TIERS[:3]:
            if not any(row[tier]):
                raise SystemExit('cards.tsv: stage %d %s is all zero, the '
                                 'game would loop' % (row['stage'], tier))
    slots = read_slots(new)
    for p in read_paths(new):
        ends = [s for s in slots
                if any(x['path'] == p['path'] for x in s['links'])]
        if len(ends) == 2:
            a, b = ends
            dx = b['x'] - a['x'] - p['points'][-1][0]
            dy = b['y'] - a['y'] - p['points'][-1][1]
            if abs(dx) > 1 or abs(dy) > 1:
                print('warning: path %d ends %d,%d px short of slot %d'
                      % (p['path'], dx, dy, b['slot']))


def apply_tables(builder, indir):
    """Apply every DIR/<table>.tsv present.  Returns the cells that changed."""
    source, source_rom = bytes(builder.buf), builder.src
    changed, seen = [], 0
    for name, (keys, rows) in tables(source).items():
        path = os.path.join(indir, name + '.tsv')
        if not os.path.exists(path):
            continue
        seen += 1
        known = {tuple(map(str, k)): f for k, _, f in rows}
        with open(path, encoding='utf-8-sig', newline='') as f:
            for line, row in enumerate(csv.DictReader(f, delimiter='\t'), 2):
                try:
                    key = tuple(row.pop(k) for k in keys)
                    row.pop('name', None)
                    fields = known[key]
                    for col, text in row.items():
                        if col not in fields:
                            if text:
                                raise ValueError('no %r in this row' % col)
                            continue
                        field = fields[col]
                        value = field.parse(text or '')
                        # against the source: an unedited cell must not
                        # undo an earlier step of the same build
                        if field.read(source_rom) != value:
                            field.write(builder, value)
                            changed.append((name, key, col, text))
                except (ValueError, KeyError, TypeError, struct.error) as e:
                    raise SystemExit('%s line %d: %s' % (path, line, e))
    pictures = [d for d in ('banners', 'months', 'titles')
                if os.path.isdir(os.path.join(indir, d))]
    if not (seen or pictures
            or os.path.exists(os.path.join(indir, 'digits.png'))):
        raise SystemExit('no world map TSV or picture in %s' % indir)
    try:
        changed += worldpics.apply(builder, indir)
    except ValueError as e:
        raise SystemExit(str(e))
    check_edit(source, bytes(builder.buf))
    return changed


def main(argv):
    if len(argv) == 3 and argv[1] == 'dump':
        with open(argv[0], 'rb') as f:
            dump_tables(f.read(), argv[2])
        return 0
    if len(argv) == 4 and argv[1] == 'apply':
        with open(argv[0], 'rb') as f:
            builder = RomBuilder(f.read())
        out = argv[3]
        if os.path.exists(out) and os.path.samefile(out, argv[0]):
            raise SystemExit('refusing to overwrite the source ROM')
        changed = apply_tables(builder, argv[2])
        with open(out, 'wb') as f:
            f.write(builder.result())
        for name, key, col, text in changed:
            print('  %s %s %s = %s' % (name, ':'.join(key), col, text))
        print('%d cell(s) changed -> %s' % (len(changed), out))
        return 0
    if not 1 <= len(argv) <= 2 or argv[-1] in ('dump', 'apply'):
        print(__doc__)
        return 2
    with open(argv[0], 'rb') as f:
        rom = f.read()
    out = argv[1] if len(argv) > 1 else OUT
    data, extra = decode_all(rom)
    failed = run_checks(rom, data, extra)
    write(data, extra, out)
    print('%d locations, %d slots, %d paths -> %s'
          % (len(data['locations']), len(data['slots']), len(data['paths']), out))
    if failed:
        print('%d check(s) FAILED' % failed)
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
