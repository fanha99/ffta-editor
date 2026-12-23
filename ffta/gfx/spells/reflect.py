"""Reflect (animation 36): routine 0x080E93B4.  A barrier, a box of tiles
mirrored into four, with objects around it.
"""
from ffta.gfx.spell import Box
from ffta.gfx.spells.numbers import Num


class Reflect(Box):
    ANIMATION = 36
    SEQUENCE, LOADED = 0x083984FC, 5
    MODEL = 0x088F4F80
    SCRIPTS = ((0x0894932C, None), (0x0894AC90,
                Num(0x080E9492, what='map script delay')))
    BLEND, SOUND = 0x0894D6A8, 0x08398598
    PARTICLES = 0x08398538
    COUNT = Num(0x080E946A, what='particles count')
