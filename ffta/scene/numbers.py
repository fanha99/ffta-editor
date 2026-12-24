"""The scene player's numbers, in the export's scene/numbers.tsv.

    name    value    where    what

`where` is `rom` for a number the game holds (an instruction's immediate):
read at export and written back by the build, only over the
expected instruction, nothing when unchanged.  `player` is a number measured on
mGBA, or one of our player's own: a build ignores it.  A value is a number or
several split by spaces.

    of(data)        the numbers of a scene's data source
    from_rom(rom)   the game's, with the player's as shipped
    export(rom, folder), apply(builder, folder)
"""
import os

from ffta.core.build import B
from ffta.core import files

FOLDER, FILE = 'scene', 'numbers.tsv'

# high byte of a Thumb instruction with an 8 bit immediate, by register
MOV, CMP, ADD, SUB = 0x20, 0x28, 0x30, 0x38

# name: (sites [(high byte, address)], added to the immediate, least, most,
#        what)
ROM = {
    'rain.every': ([(0x20, 0x080BCB98)], 0, 1, 255,
        'weather 1: frames between drops, less 1'),
    'rain.slow': ([(0x3A, 0x080BCB56)], 0, 1, 255,
        "weather 1: the drop's dx falls by this a frame, 1/256 pixel"),
    'rain.fall': ([(0x30, 0x080BCB5A)], 0, 1, 255,
        'weather 1: its dy grows by this'),
    'rain.bottom': ([(0x28, 0x080BCB6C)], 0, 1, 255,
        'weather 1: a drop below this row ends'),
    'rain.dx_range': ([(0x21, 0x080BCC38)], 0, 1, 255,
        'weather 1: the spread of dx at the start'),
    'rain.dx': ([(0x30, 0x080BCC42)], 0, 1, 255,
        'weather 1: the least of -dx at the start'),
    'rain.dy_range': ([(0x21, 0x080BCC50)], 0, 1, 255,
        'weather 1: the spread of dy at the start'),
    'snow.every': ([(0x20, 0x080BCD24)], 0, 1, 255,
        'weather 2: frames between flakes, less 1'),
    'snow.swing': ([(0x39, 0x080BCC9C), (0x31, 0x080BCCBA)], 0, 1, 255,
        'weather 2: dx changes by this a frame'),
    'snow.fall': ([(0x32, 0x080BCCCC)], 0, 1, 255,
        'weather 2: dy grows by this'),
    'snow.bottom': ([(0x28, 0x080BCCF4)], 0, 1, 255,
        'weather 2: a flake below this row ends'),
    'snow.across': ([(0x21, 0x080BCDAC)], 0, 1, 255,
        'weather 2: flakes start this far across'),
    'snow.dx_range': ([(0x21, 0x080BCDC4)], 0, 1, 255,
        'weather 2: the spread of dx at the start'),
    'snow.dx': ([(0x21, 0x080BCDCE)], 0, 1, 255,
        'weather 2: the most dx at the start'),
    'snow.dy_range': ([(0x21, 0x080BCDDC)], 0, 1, 255,
        'weather 2: the spread of dy at the start'),
    'banner.timer': ([(MOV, 0x081283CE)], 0, 0, 255,
                     'mission banner: the count of its stay'),
    'banner.skip': ([(CMP, 0x081284A8)], 1, 1, 256,
                    'mission banner: A ends the stay once the count is below'),
    'ritual.above': ([(SUB, 0x0811D264)], 0, 0, 255,
                     'clip 30: the rings are this far above the unit'),
    'ritual.pose': ([(MOV + 1, 0x0811D26A), (MOV + 1, 0x0811D5A4)], 0, 0, 255,
                    'clip 30: the units\' action'),
    'ritual.wait': ([(MOV, 0x0811D288)], 0, 1, 255,
                    'clip 30: from the pose\'s event to the rings'),
    'ritual.outer': ([(MOV + 1, 0x0811D37E)], 0, 0, 255,
                     'clip 30: outer radius'),
    'ritual.inner': ([(MOV + 1, 0x0811D38C)], 0, 0, 255,
                     'clip 30: inner radius'),
    'ritual.shrink': ([(MOV + 3, 0x0811D382), (MOV + 3, 0x0811D390)], 0, 1,
                      255, 'clip 30: frames the rings close'),
    'ritual.pillar': ([(MOV, 0x0811D53C)], 0, 1, 255,
                      'clip 30: from the rings to the pillar'),
    'ritual.swap': ([(MOV, 0x0811D570)], 0, 1, 255,
                    'clip 30: from the pillar to the other unit'),
    'ritual.tail': ([(MOV, 0x0811D5CE)], 0, 1, 255,
                    'clip 30: frames after the pillar'),
    'depart.wait': ([(MOV, 0x0811D782)], 0, 1, 255,
                    'clip 31: from the dissolve\'s start to the sparks'),
    'depart.white': ([(MOV + 3, 0x0811D808)], 0, 0, 16,
                     'clip 31: sixteenths the unit whitens'),
    'depart.whiten': ([(MOV + 2, 0x0811D806)], 0, 1, 255,
                      'clip 31: frames it whitens'),
    'depart.up': ([(SUB + 2, 0x0811D81A)], 0, 0, 255,
                  'clip 31: pixels it rises'),
    'depart.rise': ([(MOV + 3, 0x0811D820)], 0, 1, 255,
                    'clip 31: frames it rises'),
    'depart.map_y': ([(SUB + 1, 0x0811D8F4)], 0, 0, 255,
                     'clip 31: the light is this far above'),
    'depart.first_y': ([(SUB + 1, 0x0811D916)], 0, 0, 255,
                       'clip 31: and its first burst'),
    'depart.second_y': ([(SUB + 1, 0x0811D984), (SUB + 1, 0x0811D9E2)], 0, 0,
                        255, 'clip 31: and the others'),
    'recolour.radius': ([(MOV + 2, 0x0811B31C)], 0, 1, 255,
                        'clip 6: the circle\'s last radius'),
    'recolour.grow': ([(MOV + 3, 0x0811B31E)], 0, 1, 255,
                      'clip 6: frames the circle grows'),
    'recolour.x': ([(MOV + 1, 0x0811B34E)], 0, 0, 240,
                   'clip 6: the circle\'s middle'),
    'recolour.y': ([(MOV + 2, 0x0811B350)], 0, 0, 160,
                   'clip 6: and its line'),
    'recolour.sweep_x': ([(MOV, 0x0811B5BE)], 0, 0, 240,
                         'clip 7: where the edge\'s objects are'),
    'ripple.x': ([(MOV, 0x0811BA02)], 0, 0, 240,
                 "clip 9: the ring's middle on the map"),
    'ripple.half_y': ([(MOV + 1, 0x0811B9FA)], 0, 0, 255,
                      'clip 9: half its line on the map'),
    'ripple.outer': ([(MOV + 2, 0x0811B9D2)], 0, 1, 255,
                     "clip 9: the ring's last radius"),
    'ripple.outer_grow': ([(MOV + 3, 0x0811B9D4)], 0, 1, 255,
                          'clip 9: frames it grows'),
    'ripple.inner': ([(MOV + 2, 0x0811B9E0)], 0, 1, 255,
                     "clip 9: the hole's last radius"),
    'ripple.inner_grow': ([(MOV + 3, 0x0811B9E2)], 0, 1, 255,
                          'clip 9: frames it grows'),
    'ripple.wait': ([(MOV, 0x0811B9E8)], 0, 0, 255,
                    'clip 9: frames before the hole opens'),
    'ripple.rise': ([(MOV + 2, 0x0811B9F2)], 0, 0, 255,
                    'clip 9: lines the hole rises'),
    'shatter.song_wait': ([(MOV + 3, 0x0811B0D0)], 0, 0, 255,
                          'clip 1..4: from the pictures to the sound'),
    'vanish.sfx': ([(MOV, 0x0812B884)], 0, 0, 255,
                   'sound of vanish'),
    'vanish.flips': ([(CMP, 0x0812B8F8)], 1, 2, 256,
                     'frames a vanishing actor flickers'),
    'judge.drop': ([(ADD, 0x0812BB68)], 0, 1, 255,
                   'height units the judge comes down'),
    'judge.sfx': ([(MOV, 0x0812BB82)], 0, 0, 255, 'sound of the judge'),
    'leave.sfx': ([(MOV, 0x08121B34)], 0, 0, 255, 'sound of leave_scene'),
    'descent.radius': ([(MOV + 2, 0x0811BCD2), (MOV + 1, 0x0811BDD8)], 0, 1,
                       255, 'clip 10 11: the window\'s radius'),
    'descent.grow': ([(MOV + 3, 0x0811BCD4), (MOV + 3, 0x0811BDDC)], 0, 1,
                     255, 'clip 10 11: frames it opens and closes'),
    'descent.wait': ([(MOV, 0x0811BCDA)], 0, 1, 255,
                     'clip 10 11: frames before the unit comes down'),
    'descent.fall': ([(MOV + 3, 0x0811BCF8), (MOV + 3, 0x0811BD1C)], 0, 1,
                     255, 'clip 10 11: frames it comes down'),
    'descent.below': ([(ADD, 0x0811BC1C), (ADD + 1, 0x0811BD06),
                       (ADD + 2, 0x0811BD16)], 0, 0, 255,
                      'clip 10 11: the unit is this far under the middle'),
    'fly.glide': ([(MOV + 3, 0x0811C41C), (MOV + 3, 0x0811C42E)], 0, 1, 255,
                  'clip 14 15 18: frames of the flight'),
    'fly.wait': ([(MOV, 0x0811C4AE)], 0, 1, 255,
                 'clip 14 15 18: frames it waits before the flight'),
    'fly.rise': ([(ADD, 0x0811C3D2)], 0, 0, 255,
                 'clip 14 15 18: the start is this much higher'),
    'gleam.wait': ([(MOV, 0x0811CB38)], 0, 1, 255,
                   'clip 22: frames before the light turns'),
    'gleam.turn': ([(MOV + 3, 0x0811CBB4)], 0, 1, 28,
                   'clip 22: frames it turns, at most its 28 scales'),
    'gleam.rise': ([(SUB, 0x0811CAEA)], 0, 0, 255,
                   'clip 22: above the unit'),
    'swap.tick': ([(MOV, 0x0811E840)], 0, 1, 255,
                  'clip 41: frames before the unit changes'),
    'swap.set': ([(MOV, 0x0811E862)], 0, 0, 255,
                 'clip 41: the sprite set it changes to'),
    'swipe.length': ([(MOV, 0x0811E45E)], 0, 1, 255,
                     'clip 35..44: frames of the lines'),
    'swipe.speed': ([(ADD, 0x0811E4DE), (ADD, 0x0811E4E8),
                     (ADD, 0x0811E4F0), (SUB, 0x0811E4FA),
                     (SUB, 0x0811E504), (SUB, 0x0811E50C)], 0, 1, 255,
                    'clip 35..44: pixels a frame'),
    'grey.grow': ([(MOV + 3, 0x0811CF8C)], 0, 1, 255,
                  'clip 24..28: frames the circle grows'),
    'grey.radius': ([(MOV + 2, 0x0811CF8A), (MOV + 2, 0x0811D058)], 0, 1, 255,
                    'clip 24..28: the circle\'s last radius'),
    'grey.back': ([(MOV + 3, 0x0811D05A)], 0, 1, 255,
                  'clip 24..28: frames of the second circle'),
    'grey.delay': ([(MOV, 0x0811D060)], 0, 1, 255,
                   'clip 24..28: frames between the circles'),
    'grey.x': ([(MOV + 1, 0x0811CFC2), (MOV + 1, 0x0811D114)], 0, 0, 240,
               'clip 24..28: the circle\'s centre'),
    'grey.y': ([(MOV + 2, 0x0811CFC4), (MOV + 2, 0x0811D116)], 0, 0, 160,
               'clip 24..28: the circle\'s centre'),
    'path.crouch': ([(MOV + 1, 0x0809C5F6)], 0, 0, 255,
                    'a path: the crouch of a jump of two levels or more'),
    'shadow.first': ([(SUB + 6, 0x081243DA)], 0, 0, 255,
                     'no shadow apart: the first such actor `place` puts'),
    'shadow.count': ([(CMP, 0x08124456)], 1, 1, 256,
                     'no shadow apart: how many actors from the first'),
    'item.lift': ([(MOV, 0x080E1836)], 0, 0, 255,
                  'clip 50: how far over the unit the item stands'),
    'item.hold': ([(MOV + 2, 0x080E18DE)], 0, 1, 255,
                  'clip 50: frames the pose holds'),
    'item.wait': ([(MOV, 0x080E191E)], 0, 1, 255,
                  'clip 50: from the item to the burst'),
    'item.after': ([(MOV, 0x080E1992)], 0, 1, 255,
                   'clip 50: from the burst to the item gone'),
    'beam.light': ([(MOV + 3, 0x080DF4E0)], 0, 0, 16,
                   'clip 19: sixteenths towards white of the copy'),
    'beam.copy': ([(MOV, 0x080DF5D4)], 0, 1, 255,
                  'clip 19: frames the copy stays after the unit is hidden'),
    'swallow.light': ([(MOV, 0x0811DEE4)], 0, 1, 255,
                      'clip 23: frames from the sparks to the light'),
    'swallow.gone': ([(MOV, 0x0811DF38)], 0, 1, 255,
                     'clip 23: frames of the light before the units go'),
    'swallow.wait': ([(MOV, 0x0811DE8C)], 0, 1, 255,
                     'clip 23: frames of the pose before the sparks'),
    'swallow.x': ([(ADD, 0x0811DEAC), (ADD + 3, 0x0811DF0A)], 0, 0, 255,
                  'clip 23: the light is this far right of the unit'),
    'swallow.y': ([(SUB + 1, 0x0811DEB4), (SUB + 1, 0x0811DF12)], 0, 0, 255,
                  'clip 23: and this far above it'),
    'arrival.drop': ([(SUB + 1, 0x0811DC4A), (SUB + 1, 0x0811DC9E)], 0, 0,
                     255, 'clip 32: the light starts this far above'),
    'arrival.fall': ([(MOV + 3, 0x0811DCA8)], 0, 1, 255,
                     'clip 32: frames it comes down'),
    'arrival.burst': ([(SUB + 1, 0x0811DD0C)], 0, 0, 255,
                      'clip 32: the burst is this far above the unit'),
    'arrival.wait': ([(MOV, 0x0811DD54)], 0, 1, 255,
                     'clip 32: frames of the burst before the units show'),
    'rays.wait': ([(MOV, 0x0811C5B6)], 0, 1, 255,
                  'clip 20: frames of the light before the unit changes'),
    'rays.set': ([(MOV + 1, 0x0811C5DE)], 0, 0, 255,
                 'clip 20: the sprite set it changes to'),
    'rays.after': ([(MOV + 1, 0x0811C5E4)], 0, 0, 252,
                   'clip 20: its action then, 4 an animation'),
    'orbit.wait': ([(MOV, 0x0811C6F0)], 1, 1, 255,
                   'clip 21: frames after the rays before the things show'),
    'orbit.radius': ([(MOV + 2, 0x0811C75C), (MOV + 1, 0x0811C7F6)], 0, 0,
                     255, 'clip 21: the circle\'s last radius'),
    'orbit.out': ([(MOV + 3, 0x0811C75E), (MOV + 3, 0x0811C7FA)], 0, 1, 255,
                  'clip 21: frames the circle grows, and closes'),
    'orbit.turn': ([(ADD, 0x0811C696)], 0, 0, 255,
                   'clip 21: 256ths of a turn a frame'),
    'orbit.across': ([(MOV + 1, 0x0811C680)], 0, 0, 254,
                     'clip 21: twice the x of the circle\'s centre'),
    'orbit.y': ([(ADD + 2, 0x0811C68A)], 0, 0, 160,
                'clip 21: its y'),
    'orbit.camera.x': ([(MOV, 0x0811C790)], 0, 0, 255,
                       'clip 21: where the camera goes'),
    'orbit.camera.y': ([(MOV + 1, 0x0811C792)], 0, 0, 255,
                       'clip 21: where the camera goes'),
    'orbit.pan': ([(MOV + 2, 0x0811C794)], 0, 1, 255,
                  'clip 21: frames the camera takes'),
    'grimoire.x': ([(MOV + 1, 0x0811F032), (MOV, 0x0811F050),
                    (MOV + 3, 0x0811EFE6)], 0, 0, 240,
                   'clip 51: the book appears at this x'),
    'grimoire.y': ([(MOV + 1, 0x0811F040), (MOV + 5, 0x0811EFDC)], 0, 0, 160,
                   'clip 51: and this y'),
    'grimoire.to_x': ([(MOV + 2, 0x0811F034)], 0, 0, 240,
                      'clip 51: the book flies to this x'),
    'grimoire.to_y': ([(MOV + 2, 0x0811F042)], 0, 0, 160,
                      'clip 51: and this y'),
    'grimoire.spark_x': ([(ADD, 0x0811F0B4)], 0, 0, 255,
                         'clip 51: sparks start this far right of the book'),
    'grimoire.spark_y': ([(ADD, 0x0811F0BC)], 0, 0, 255,
                         'clip 51: and below it'),
    'grimoire.trail_x': ([(ADD, 0x0811F17C)], 0, 0, 255,
                         'clip 51: the trail starts this far right'),
    'grimoire.trail_y': ([(ADD, 0x0811F184)], 0, 0, 255,
                         'clip 51: and below'),
    'grimoire.every': ([(MOV, 0x0811F090), (MOV, 0x0811F174)], 0, 1, 255,
                       'clip 51: frames between the motes of the trail'),
    'grimoire.hold': ([(MOV, 0x0811F744)], 0, 1, 255,
                      'clip 51: frames the seal stays when full'),
    'grimoire.last': ([(MOV, 0x0811F8DE)], 0, 1, 255,
                      'clip 51: frames from the last shape to the pages'),
    'grimoire.fade': ([(SUB + 1, 0x0811F336)], 0, 0, 255,
                      'clip 51: a shape starts to go this long before its end'),
    'grimoire.after': ([(MOV, 0x0811FD38)], 0, 1, 255,
                      'clip 51: from a title gone to its drawing'),
    'grimoire.wipe': ([(MOV, 0x081200E2), (MOV, 0x08120288)], 0, 1, 255,
                      'clip 51: frames of a wipe'),
    'grimoire.drawing': ([(ADD, 0x08120604)], 0, 1, 196,
                      'clip 51: before a page\'s small drawings'),
    'grimoire.darken_from': ([(MOV + 1, 0x0812012C)], 0, 0, 16,
                      'clip 51: the shadow\'s weight of what is under: at first'),
    'grimoire.darken': ([(MOV + 2, 0x0812012E), (MOV + 1, 0x08120218)], 0, 0, 16,
                      'clip 51: darkest'),
    'grimoire.darken_frames': ([(MOV + 3, 0x08120122), (MOV + 3, 0x08120130)],
                               0, 1, 200,
                      'clip 51: frames of it'),
    'grimoire.lift': ([(MOV + 2, 0x0812021A), (MOV + 1, 0x081202C4)], 0, 0, 16,
                      'clip 51: the shadow\'s weight after'),
    'grimoire.lift_frames': ([(MOV + 3, 0x08120210), (MOV + 3, 0x0812021C)], 0, 1, 40,
                      'clip 51: frames of it'),
    'grimoire.lift_to': ([(MOV + 2, 0x081202C6)], 0, 0, 16,
                      'clip 51: the shadow\'s weight at the end'),
    'grimoire.fade_at': ([(CMP, 0x081202B0)], 1, 100, 256,
                      'clip 51: when the shadow goes'),
    'grimoire.fade_frames': ([(MOV + 3, 0x081202BA), (MOV + 3, 0x081202C8)], 0, 1, 200,
                      'clip 51: frames it takes'),
}

_SHAPE = (          # the banner: tick, then 18 thirds of rows, of 16
    (6, (0,) * 18),
    (14, (5, 7, 7, 9, 7, 5, 5, 10, 14, 14, 9, 7, 3, 3, 5, 4, 3, 0)),
    (20, (4, 6, 6, 9, 4, 6, 9, 13, 15, 15, 13, 11, 5, 3, 3, 3, 3, 1)),
    (26, (2, 2, 2, 4, 6, 8, 10, 12, 15, 15, 15, 12, 11, 7, 4, 2, 0, 0)),
    (32, (1, 4, 6, 9, 10, 12, 14, 16, 16, 16, 16, 14, 12, 9, 7, 4, 2, 0)),
    (38, (5, 8, 10, 13, 14, 16, 16, 16, 16, 16, 16, 16, 16, 14, 12, 9, 8, 4)),
    (44, (10, 12, 14, 16, 16, 16, 16, 16, 16, 16, 16, 16, 16, 16, 16, 14, 12,
          10)),
    (50, (16,) * 18),
    (136, (16,) * 18),
    (142, (1, 3, 6, 8, 11, 14, 16, 16, 16, 16, 16, 16, 16, 14, 12, 9, 7, 4)),
    (150, (0, 0, 0, 3, 6, 7, 10, 12, 15, 16, 15, 13, 10, 8, 5, 2, 0, 0)),
    (158, (0, 0, 0, 1, 2, 0, 5, 10, 14, 15, 12, 8, 5, 1, 0, 0, 0, 0)),
    (164, (0, 0, 0, 0, 0, 0, 0, 0, 12, 14, 8, 2, 0, 0, 0, 0, 0, 0)),
    (170, (0,) * 18),
)

_WAITS = {'setmap': 15, 'leave_scene': 4, 'clip_open': 11, 'clip_close': 7,
          'fade_default': 19, 'recruit': 177}
_CLIPS = {1: 126, 2: 126, 3: 126, 4: 126, 5: 113, 6: 70, 7: 106, 8: 257, 9: 55,
          10: 226, 11: 226, 12: 132, 13: 72, 14: 179, 15: 179, 18: 179,
          19: 182, 20: 388, 21: 231, 22: 62, 23: 278, 24: 329, 25: 304,
          26: 313, 27: 294, 28: 312, 29: 80, 30: 280, 31: 495, 32: 140,
          33: 161, 34: 83, 35: 158, 36: 158, 37: 158, 38: 158, 39: 158,
          40: 90, 41: 49, 42: 158, 43: 158, 44: 158, 45: 24, 46: 24, 47: 424,
          48: 57, 49: 66, 51: 2688}

# name: (value, what)
PLAYER = {
    'estimate': (30, 'frames of a waiting action with no number of its own'),
    **{'wait.' + k: (v, 'frames of %s' % k) for k, v in _WAITS.items()},
    **{'clip.%d' % k: (v, 'frames of clip %d' % k)
       for k, v in _CLIPS.items()},
    'animate.lag': (3, 'frames animate takes besides its pictures'),
    'path.lag': (3, 'frames a path command takes besides the way'),
    'auto.open': (21, 'auto_advance: a box opening'),
    'auto.letter': (2, 'auto_advance: frames a letter'),
    'auto.close': (30, 'auto_advance: a box closing'),
    'vanish.load': (25, 'vanish: before the flicker'),
    'vanish.drain': (16, 'vanish: after it'),
    'judge.lead': (3, 'judge_entrance: before the fall'),
    'judge.turn': (8, 'judge_entrance: frames of each facing'),
    'sky.off': (3, 'leave_scene: frames until the sky changes'),
    'shadow.jobs': ((44, 63, 65), 'jobs with the wider shadow'),
    'shadow.sets': ((102, 103, 104, 108, 110, 111),
                    'sprite sets with the wider shadow'),
    'shadow.rows': ((4, 7, 8, 8, 8, 7, 4), 'half widths of the shadow'),
    'shadow.large': ((3, 6, 8, 9, 9, 8, 6, 3), 'and of the wider one'),
    'quench.lead': (3, 'clip 5: before the palette script'),
    'descent.lead': (13, 'clip 10 11: before the first blend step'),
    'darken.frames': (20, 'clip 45 46: steps'),
    'darken.late': (2, 'clip 45 46: frames to step 0'),
    **{'banner.shape%02d' % i: ((t, *rows), 'mission banner: frame, then how '
                                'opaque of 16 each third row is from row 54')
       for i, (t, rows) in enumerate(_SHAPE)},
    'banner.top': (54, 'mission banner: the screen row of the shape'),
    'banner.name_in': (54, 'mission banner: frame the name starts'),
    'banner.name_out': (110, 'mission banner: frame it starts to go'),
    'banner.name_fade': (13, 'mission banner: frames of each'),
    'banner.late': ((0, 3), 'mission banner: the start of each kind'),
    'banner.open': (60, 'mission banner: frames before its count starts'),
    'banner.after': (71, 'mission banner: frames after the count ends'),
    'banner.leave': (110, 'mission banner: the shape\'s frame the count ends on'),
    'rain.across': (271, 'weather 1: drops start this far across'),
    'rain.dy': (384, 'weather 1: the least dy at the start'),
    'snow.dy': (256, 'weather 2: the most dy at the start'),
    'snow.most': (512, 'weather 2: dx turns back past this'),
    'snow.edge': (32, 'weather 2: a flake this far off a side ends'),
    'player.auto': (40, 'frames the editor\'s player waits to answer a box'),
    'fly.lead': (8, 'clip 14 15 18: frames before the picture'),
    'fly.solid': (40, 'clip 14 15 18: frames to turn solid after it'),
    'gleam.lead': (12, 'clip 22: frames before the pose'),
    'grey.lead': (14, 'clip 24..28: frames before the casting'),
    'grey.gap': (7, 'clip 24..28: from the casting to the circle'),
    'grey.fade': (12, 'clip 24..28: frames a unit takes its colours back'),
    'portal.lead': (7, 'clip 12 13: frames before the hole'),
    'portal.peak': (32, 'clip 12: the radius'),
    'portal.grow': (30, 'clip 12: frames to it and back'),
    'portal.hold': (60, 'clip 12: frames at it'),
    'portal.full': (145, 'clip 13: the radius'),
    'portal.full_grow': (60, 'clip 13: frames to it'),
    'swipe.lead': (4, 'clip 35..44: frames before the lines'),
    'swipe.far': (660, 'clip 42..44: how far the lines start'),
    'swipe.wait': (40, 'clip 35..44: the outer rows\' wait'),
    'swipe.rows': (80, 'clip 35..44: rows from it to none'),
    'clipfx.lead': ((14, 13), 'clip 48 49: frames before the sparks'),
    'clipfx.swap': (21, 'clip 48 49: to the unit shown or hidden'),
    'clipfx.length': ((51, 42), 'clip 49, 48: frames of the sparks'),
    'change.lead': ((10, 0), 'clip 40 41: frames before the first change'),
    'change.shown': ((1, 2), 'clip 40 41: a change to its pictures'),
    'cast.lead': (14, 'clip 47: frames before the casting'),
    'cast.stop': (124, 'clip 47: frame Stop begins'),
    'cast.next': (50, 'clip 47: from one target to the next (in the game\'s '
                      'code, not written)'),
    'spell.lead': ((14, 16, 14), 'clip 29 33 34: frames before the effect'),
    'item.lead': (39, 'clip 50: frames before the pose'),
    'item.seen': (2, 'clip 50: from the pose\'s event to the item'),
    'item.gap': (14, 'clip 50: from the casting to the Potion'),
    'strike.set': (124, 'clip 29: the sprite set of the weapon swung'),
    'strike.palette': (0, 'clip 29: its palette'),
    'beam.rays': (26, 'clip 19: the scripts begin'),
    'beam.shown': (52, 'clip 19: frames of rays'),
    'beam.whiten': (86, 'clip 19: the white copy begins'),
    'beam.hide': (104, 'clip 19: the unit is hidden'),
    'beam.length': (183, 'clip 19: frames of the clip'),
    'swallow.lead': (22, 'clip 23: frames of the loading'),
    'arrival.lead': (15, 'clip 32: frames of the loading'),
    'rays.lead': (26, 'clip 20, 21: frames of the loading'),
    'ritual.lead': (42, 'clip 30: frames of the loading'),
    'ritual.teardown': (6, 'clip 30: a part\'s end to the next step'),
    'ritual.lag': (1, 'clip 30: frames dropped as the unit changes'),
    'recolour.lead': (6, 'clip 6: frames of the loading'),
    'recolour.sweep': (15, 'clip 7: frames of the loading'),
    'whiteout.lead': (10, 'clip 8: frames of the loading'),
    'ripple.lead': (8, 'clip 9: frames of the loading'),
    'shatter.lead': (17, 'clip 1..4: frames of the loading'),
    'depart.lead': (36, 'clip 31: frames of the loading'),
    'depart.tint': ((12, 12, 20), 'clip 31: the flash: sixteenths towards a '
                    'level, of its own, the level'),
    'depart.copy': (4, 'clip 31: from the rays to the dissolving'),
    'depart.light': (4, 'clip 31: from the sparks\' end to the light'),
    'depart.turn': (2, 'clip 31: from a burst\'s end to the next'),
    **{'depart.shadow%d' % i: (rows, 'clip 31: half widths of the shadow, '
                               'step %d' % i)
       for i, rows in enumerate(((2, 5, 7, 7, 7, 5, 2),
                                 (0, 3, 5, 5, 5, 3, 0),
                                 (0, 0, 2, 3, 2, 0, 0),
                                 (0, 0, 0, 1, 0, 0, 0)), 1)},
    'grimoire.lead': (34, 'clip 51: frames of the loading'),
    'grimoire.shapes': (445, 'clip 51: the frame the seal shows'),
    'grimoire.late': ((612, 650), 'clip 51: the paper\'s colours show a '
                      'frame later from these frames on (the game drops '
                      'frames)'),
    'grimoire.page': (684, 'clip 51: the frame the first title shows'),
    'grimoire.scroll': (260, 'clip 51: frames a drawing crosses (the game '
                        'holds it shifted)'),
    'grimoire.turn': (7, 'clip 51: frames from a drawing gone to the next '
                      'title'),
}


class Numbers:
    """An attribute a number, its name's dot a '_': n.fly_glide.  `clip` and
    `wait` are {n or action: frames}, `banner` the shape's rows."""

    def __init__(self, values):
        for name, value in values.items():
            setattr(self, name.replace('.', '_'), value)
        self.clip = {int(n[5:]): v for n, v in values.items()
                     if n.startswith('clip.')}
        self.wait = {n[5:]: v for n, v in values.items()
                     if n.startswith('wait.')}
        self.banner = [(v[0], v[1:]) for n, v in sorted(values.items())
                       if n.startswith('banner.shape')]


def _read(rom, name):
    """The value of a ROM number, None when its instruction is not the one
    expected (a modded image)."""
    sites, bias = ROM[name][:2]
    found = set()
    for high, at in sites:
        if rom[at - B + 1] == high:
            found.add(rom[at - B] + bias)
        else:
            return None
    return found.pop() if len(found) == 1 else None


def _shipped():
    """Values for what a ROM or an older export does not say."""
    out = {name: value for name, (value, _) in PLAYER.items()}
    out.update({
        'rain.every': 3,
        'rain.slow': 12,
        'rain.fall': 23,
        'rain.bottom': 160,
        'rain.dx_range': 65,
        'rain.dx': 128,
        'rain.dy_range': 129,
        'snow.every': 8,
        'snow.swing': 12,
        'snow.fall': 2,
        'snow.bottom': 160,
        'snow.across': 241,
        'snow.dx_range': 129,
        'snow.dx': 64,
        'snow.dy_range': 129,
        'banner.timer': 128,
        'banner.skip': 96,
        'recolour.radius': 145,
        'recolour.grow': 60,
        'recolour.x': 120,
        'recolour.y': 80,
        'recolour.sweep_x': 120,
        'ripple.x': 208,
        'ripple.half_y': 132,
        'ripple.outer': 120,
        'ripple.outer_grow': 40,
        'ripple.inner': 120,
        'ripple.inner_grow': 32,
        'ripple.wait': 8,
        'ripple.rise': 5,
        'shatter.song_wait': 64,
        'vanish.sfx': 221, 'vanish.flips': 32, 'judge.drop': 80,
        'judge.sfx': 200, 'leave.sfx': 162, 'fly.glide': 90, 'fly.wait': 40,
        'fly.rise': 8, 'gleam.wait': 20, 'gleam.turn': 28, 'gleam.rise': 38,
        'swap.tick': 10, 'swap.set': 43, 'swipe.length': 150,
        'swipe.speed': 6, 'grey.grow': 90, 'grey.radius': 159,
        'grey.back': 40, 'grey.delay': 50, 'grey.x': 120, 'grey.y': 56,
        'beam.light': 8, 'beam.copy': 70, 'item.lift': 32, 'path.crouch': 8,
        'shadow.first': 77, 'shadow.count': 4,
        'item.hold': 53, 'item.wait': 30, 'item.after': 6,
        'swallow.light': 12,
        'swallow.gone': 130, 'swallow.wait': 20, 'swallow.x': 11,
        'swallow.y': 31, 'arrival.drop': 16, 'arrival.fall': 60,
        'arrival.burst': 10, 'arrival.wait': 60, 'rays.wait': 26,
        'rays.set': 116, 'rays.after': 36, 'orbit.wait': 26,
        'orbit.radius': 64, 'orbit.out': 44, 'orbit.turn': 2,
        'orbit.across': 240, 'orbit.y': 64, 'orbit.camera.x': 56,
        'orbit.camera.y': 208, 'orbit.pan': 40, 'grimoire.x': 171,
        'grimoire.y': 15, 'grimoire.to_x': 48, 'grimoire.to_y': 110,
        'grimoire.spark_x': 32, 'grimoire.spark_y': 24,
        'grimoire.trail_x': 40, 'grimoire.trail_y': 24,
        'grimoire.every': 8, 'grimoire.hold': 20, 'grimoire.last': 12,
        'grimoire.fade': 11, 'grimoire.after': 20,
        'grimoire.wipe': 80, 'grimoire.drawing': 80,
        'grimoire.darken_from': 16, 'grimoire.darken': 6,
        'grimoire.darken_frames': 60, 'grimoire.lift': 12,
        'grimoire.lift_frames': 20, 'grimoire.lift_to': 16,
        'grimoire.fade_at': 240, 'grimoire.fade_frames': 20,
        'grimoire.fade': 11,
        'ritual.above': 32, 'ritual.pose': 60, 'ritual.wait': 20,
        'ritual.outer': 24, 'ritual.inner': 16, 'ritual.shrink': 28,
        'ritual.pillar': 10, 'ritual.swap': 20, 'ritual.tail': 40,
        'depart.wait': 25, 'depart.white': 8, 'depart.whiten': 150,
        'depart.up': 16, 'depart.rise': 150, 'depart.map_y': 24,
        'depart.first_y': 36, 'depart.second_y': 24,
        'descent.radius': 94, 'descent.grow': 40, 'descent.wait': 60,
        'descent.fall': 80, 'descent.below': 12})
    return out


def from_rom(rom):
    values = _shipped()
    for name in ROM:
        found = _read(rom, name)
        if found is not None:
            values[name] = found
    return Numbers(values)


def _value(text):
    parts = tuple(int(v, 0) for v in text.split())
    return parts[0] if len(parts) == 1 else parts


def load(found):
    """The numbers of a Files: its scene/numbers.tsv over the shipped."""
    values = _shipped()
    for row in found.rows('%s/%s' % (FOLDER, FILE), ('name',)):
        name = row['name']
        if name in values:
            value = _value(row['value'])
            if isinstance(values[name], tuple) \
                    and not isinstance(value, tuple):
                value = value,
            if not isinstance(values[name], tuple) \
                    and isinstance(value, tuple):
                raise ValueError('%s: %s is one number' % (FILE, name))
            if isinstance(values[name], tuple) \
                    and len(value) != len(values[name]):
                raise ValueError('%s: %s is %d numbers'
                                 % (FILE, name, len(values[name])))
            values[name] = value
    return Numbers(values)


def of(data):
    """The numbers of a RomData or an AssetData."""
    return data._once('numbers', lambda: load(data.files)
                      if hasattr(data, 'files') else from_rom(data.rom))


def export(rom, folder):
    """Write folder/numbers.tsv; the number of rows."""
    rows = [(name, value, 'rom', ROM[name][4]) for name, value in
            ((n, _read(rom, n)) for n in ROM) if value is not None]
    rows += [(name, ' '.join(map(str, value))
              if isinstance(value, tuple) else value, 'player', what)
             for name, (value, what) in PLAYER.items()]
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, FILE), 'w', encoding='utf-8',
              newline='\n') as f:
        f.write('# rom: written into a build.  player: the player\'s only, a '
                'build ignores it.\n')
        f.write('name\tvalue\twhere\twhat\n')
        f.writelines('%s\t%s\t%s\t%s\n' % row for row in rows)
    return len(rows)


def apply(b, folder):
    """Write the changed `rom` numbers of folder/numbers.tsv."""
    rom = bytes(b.buf)
    for row in files.read(os.path.join(folder, FILE)):
        name, text = row.get('name'), row.get('value')
        if name not in ROM or not text:
            continue
        sites, bias, least, most, _ = ROM[name]
        was, value = _read(rom, name), int(text, 0)
        if value == was:
            continue
        if was is None:
            raise SystemExit('%s: %s: the game\'s instruction is not the one '
                             'expected' % (FILE, name))
        if not least <= value <= most:
            raise SystemExit('%s: %s is %d..%d' % (FILE, name, least, most))
        for high, at in sites:
            b.write(at, bytes([value - bias]))
