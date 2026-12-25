"""What the records of data/tables.tsv hold, for its `columns` column: the
table (the constant of the module that reads it, and the byte in it) and the
fields.  "unknown" where the reading routine does not say.

`describe` also gives the values a build holds back: the offsets of a structure
(not to be changed) and the counts that size a table (no more than shipped).
"""
import importlib
import pkgutil

_REACHED = {
    ('spell.map_cell', 'H'): ('where a cell of a BG model is, from its head',
                              (0,), ()),
    ('spell.affine_cell', 'H'): ('where a cell of a BG model is, from its '
                                 'head', (0,), ()),
    ('spell._burst_steps', 'H'): ('where a model\'s steps are', (0,), ()),
    ('spell.model_steps', 'H'): ('where a model\'s steps are', (0,), ()),
    **{(reader, 'H'): ('where a model\'s steps are', (0,), ())
       for reader in ('aero._burst_steps', 'barrier._steps', 'barrier.frames',
                      'death.reaper',
                      'holy._beam_steps', 'life._light', 'skills.sprite',
                      'timed._steps')},
    ('holy._turn', 'h'): ('sine table, by angle', (), ()),
    ('stop._turns', 'B'): ('a rotation of a palette script: its turns', (),
                           ()),
    ('spell.anim_steps', 'I'): ('a unit sprite\'s animations, or one of '
                                'them (pointer)', (), ()),
    ('spell.anim_steps', 'H'): ('frames of a unit animation', (), (0,)),
    ('spell.anim_steps', '3B'): ('a frame of a unit animation: duration, '
                                 'command (8: event), value', (), ()),
    ('heartrender.facing_particles', 'I'): ('particles of a facing '
                                           '(pointer)', (), ()),
    ('units.shadow', '32B'): ('the tile of the shadow under a unit', (), ()),
    ('units.flash', '2B'): ('flash of an effect id: mode (1: grey), colour',
                            (), ()),
    ('units.flash', 'H2B'): ('a flash colour: to, sixteenths of it, of its '
                             'own', (), ()),
    ('units.add', 'hBBhh'): ('a reaction: frame of the flash, its effect id, '
                             '-, frame of the action, action', (), ()),
    ('units.add', 'b'): ('side of the unit a weapon is on: -1 behind', (),
                         ()),
    ('spell.scripts', '2B'): ('operand of a rotation: turns, or colours; '
                              'up', (), ()),
    ('spell.scripts', '3h'): ('operand: added to red, green, blue', (), ()),
    ('spell.scripts', None): ('operand of a palette script command: colours, '
                              'BGR555', (), ()),
    ('gleamfx.cell', None): ('a BG cell of clip 22: size, and runs of tiles',
                             (), ()),
    ('spell.holds', '4B'): ('the caster\'s pose: type, event, repeat, frames '
                            'it stays', (), ()),
    ('plain._times', '4B'): ('the caster\'s pose: type, event, repeat, frames '
                             'it stays', (), ()),
    ('plain.sounds', 'H2B2H'): ('a sound: frame, -, -, song, -', (), ()),
    ('timed.songs', 'H2B2H'): ('a sound: frame, -, -, song, -', (), ()),
    ('swords.__init__', 'H'): ('effect id of the reaction of 113, 114, 115',
                               (), ()),
    ('swords.load', 'I'): ('the loader sequence of a sword skill (pointer)',
                           (), ()),
    ('swords.blade', 'I'): ('the sprite of a sword skill (pointer)', (), ()),
    ('swords.blade', 'B'): ('sequence of the sword sprite, by facing', (), ()),
    ('swords.blade', 'H'): ('first object tile of the sword sprite', (), ()),
    ('swords.routine', 'I'): ('a palette script (pointer)', (), ()),
    ('skills.song', 'H2B2H'): ('a sound: frame, -, -, song, -', (), ()),
    **{(reader, '4B'): ('the caster\'s pose: type, event, repeat, frames it '
                        'stays', (), ())
       for reader in ('skills.__init__', 'skills.resume')},
    ('skills.routine', 'IH'): ('a palette script (pointer) and its delay', (),
                               ()),
    ('skills.routine', 'B'): ('frames before each flower falls', (), ()),
    ('skills.routine', 'b'): ('how far the arrow flies, by facing', (), ()),
    ('skills.routine', '2h'): ('the picture\'s place off the attacker, by '
                               'facing: x, y', (), ()),
    ('skills.turn', 'B'): ('the point a picture turns about, by variant: x, '
                           'or y', (), ()),
    ('skills.box', '4B'): ('a map picture: -, -, anchor x, y', (), ()),
    ('skills.rocks', 'b'): ('sequence or order of a rock, by facing', (), ()),
    ('death.routine', 'H'): ('frames before the reaction of Death: killed, '
                             'else', (), ()),
    ('death.soul', '2I'): ('a unit frame record: tiles, cells', (0, 1), ()),
    ('death.soul', '2h'): ('a unit frame record: offset', (), ()),
    ('summon.load', 'I'): ('the loader sequence or the card sprite of a '
                           'summon (pointer)', (), ()),
    ('summon.load', 'B'): ('entries of the summon\'s loader sequence', (), ()),
    ('summon.orbit', 'h'): ('sine table, by angle', (), ()),
    ('summon.leave', 'B'): ('when the four last cards start and stop', (), ()),
    ('summon.leave', 'h'): ('height of each of the four last cards', (), ()),
}

_TABLES = {
    'PIECES': 'two particle objects (24 bytes each), as bytes',
    'SONG': 'a sound: frame, -, -, song, -',
    'POSES': 'the attacker\'s two {type, event, repeat, delay}',
    'SONGS': 'a sound or song of each variant',
    'SOUND': 'a sound: frame, -, -, song, -',
    'SOUNDS': 'sound of each variant',
    'FIRST_SOUNDS': 'sounds: frame, -, -, song, -',
    'PICTURE_SOUND': 'a sound: frame, -, -, song, -',
    'ARROW_SOUND': 'a sound: frame, -, -, song, -',
    'DOME_SOUND': 'a sound: frame, -, -, song, -',
    'SECOND': 'second loader sequence or sound of each variant',
    'FIRST': 'first loader sequence of each variant (pointer)',
    'SEQUENCE': 'loader sequence (pointer)',
    'SEQUENCES': 'loader sequence of each variant (pointer)',
    'LOADERS': 'loader sequence of each variant (pointer)',
    'LOADER': 'loader sequence, as bytes',
    'KINDS': 'loader sequence of each kind (pointer)',
    'LOADED': 'loader entries of each variant: count',
    'COUNTS': 'particle objects of each variant: count',
    'CAST_COUNTS': 'particle objects at the cast: count',
    'HIT_COUNTS': 'particle objects at the target: count',
    'PARTICLES': 'particle objects of each variant (pointer)',
    'TABLES': 'particle objects of each casting effect (pointer)',
    'CASTS': 'particle objects at the cast (pointer)',
    'HITS': 'particle objects at the target (pointer)',
    'HIT': 'where the cells and steps of an object are: two offsets',
    'OPENING': 'particle objects before the picture (pointer)',
    'TURNS': 'height of a picture as it turns over: 256 / scale',
    'BASES': 'first tile of each variant',
    'MODELS': 'BG model of each variant (pointer)',
    'WINDOWS': 'particle objects of each variant (pointer)',
    'PICTURES': 'picture of each variant (pointer)',
    'SPRITES': 'sprite model of each kind (pointer)',
    'MAPS': 'BG map head of each variant (pointer)',
    'COLOURS': 'colours of each variant (pointer)',
    'ROWS': 'palette row of each variant',
    'BUBBLE': "Aim's bubble: an object resource",
    'COIN': "Aim: Wallet's coin: an object resource",
    'TARGET': 'particle objects at the target after the picture',
    'COINS': 'the coins falling from the target',
    'SCRIPT': 'palette script (pointer or data)',
    'FOUND': 'a sound: frame, -, -, song, -',
    'COINSOUND': 'a sound: frame, -, -, song, -',
    'REACTIONS': "the target's reaction script of each kind",
    'UNIT_COLOURS': 'unit palettes, 16 colours each',
    'SCRIPTS': 'palette script of each variant (pointer)',
    'SCRIPTS1': 'first palette script of each variant (pointer)',
    'SCRIPTS2': 'second palette script of each variant (pointer)',
    'FLASHES': 'palette script of each variant (pointer)',
    'BLENDS': 'blend sequence of each variant (pointer)',
    'DELAYS': 'frames each variant waits',
    'DELAYS2': 'frames the second script of each variant waits',
    'WAITS': 'frames each variant waits',
    'LASTS': 'frames each variant\'s glow lasts',
    'GLOW': 'a picture: wide, high, x, y',
    'GLOW_MAP': 'the glow\'s map entry (pointer)',
    'LIFTS': 'pixels each variant is lifted',
    'SINES': 'sine table, 256 to a turn',
    'SCALES': 'scale of each step',
    'STRETCH': 'screen lines of a line of the picture',
    'POINTS': 'start of a flight: x, y of the map picture',
    'CUES': 'units of a clip\'s record: kind, actors',
    'BEGINS': 'tick of each burst',
    'SWAPS': 'tick each unit changes',
    'SETS': 'sprite set each unit changes to',
    'OFFSETS': 'x of the picture by the unit\'s facing',
    'GAPS': 'frames after each unit starts',
    'WAVES': 'a wave: frame step, line step, amplitude, phase',
    'WOBBLE': 'offsets of a wobbling edge',
    'HEIGHTS': 'frames before the sound of each way',
    'GROW': 'how far the dome grows',
    'RADIUS': 'radius of the dome',
    'POSE': "the attacker's pose: type, event, repeat, delay",
    'PLACE': "a box's map record",
    'BLEND': 'blend sequence',
    'WAYS': 'x, y of the three legs of a box, by variant and facing',
    'DURATIONS': 'frames of each leg',
    'REACTION_SCRIPT': "the target's reaction script",
    'SPANS': 'screen lines of the water: how many, then first and past last '
             'of each',
}
_COUNTS = ('COUNTS', 'CAST_COUNTS', 'HIT_COUNTS', 'LOADED')
_constants = None


def _found():
    """[(address, module, name)] of the players' ROM address constants."""
    global _constants
    if _constants is not None:
        return _constants
    import ffta.gfx.spells
    import ffta.scene
    _constants = []
    for package in (ffta.gfx.spells, ffta.scene):
        for info in pkgutil.iter_modules(package.__path__):
            if info.name.startswith('__') or not (
                    package is ffta.gfx.spells or info.name.endswith('fx')):
                continue
            module = importlib.import_module(
                '%s.%s' % (package.__name__, info.name))
            holders = [module] + [c for c in vars(module).values()
                                  if isinstance(c, type)
                                  and c.__module__ == module.__name__]
            for holder in holders:
                for name, value in vars(holder).items():
                    if not name.isupper():
                        continue
                    many = isinstance(value, (tuple, list))
                    for i, at in enumerate(value if many else [value]):
                        if type(at) is int and 0x08000000 < at < 0x09000000:
                            _constants.append((at, info.name, name,
                                               '[%d]' % i if many else ''))
    return _constants


def describe(address, form, reader, rom, read):
    """(text, fixed value indices, count value indices) of a record; `read`
    the (offset, format) of every logged read."""
    key = _REACHED.get((reader, form))
    if key is None and reader in ('spell.scripts', 'gleamfx.cell'):
        key = _REACHED[(reader, None)]
    if key:
        text, fixed, counts = key
        if (reader, form) == ('spell.scripts', '2B'):
            n = rom[address - 0x08000000]
            if (address - 0x08000000 + 2, '<%dH' % n) in read:
                counts = 0,
        return text, fixed, counts
    module = reader.split('.')[0]
    near = [c for c in _found() if 0 <= address - c[0] < 0x200]
    near = [c for c in near if c[1] == module] or near
    if reader == '-' or not near:
        return 'unknown', (), ()
    at, where, name, index = max(near)
    what = _TABLES.get(name)
    if what is None:
        return 'unknown (after %s.%s)' % (where, name), (), ()
    text = '%s.%s%s+%d: %s' % (where, name, index, address - at, what)
    if name == 'SPANS' and address == at:
        return text, (), (0,)
    return text, (), (0,) if name in _COUNTS else ()
