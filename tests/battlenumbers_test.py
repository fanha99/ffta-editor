"""The battle numbers sheet: what it says of the game, that building it
changes only the bytes of an edited number, what it refuses, and one routine
of the game run on a changed image."""
import os
import shutil
import struct

import testlib as t
from ffta import campaign
from ffta.core import files
from ffta.core.build import B, RomBuilder
from ffta.gamedata import battlenumbers as bn
from ffta.gamedata import stats

FACING = range(0x083A8444, 0x083A8448), range(0x083A8448, 0x083A844C)
# name -> (new value, the addresses it may write)
EDITS = {
    'accuracy_concentrate': ('41', [0x0812C61E]),
    'accuracy_turbo_mp': ('21', [0x0812C62C]),
    'accuracy_target_blind': ('33', [0x0812C648]),
    'accuracy_target_confused': ('12', [0x0812C656]),
    'accuracy_attacker_blind': ('44', [0x0812C664]),
    'status_concentrate': ('25', [0x0812D1C6]),
    'status_turbo_mp': ('11', [0x0812D1D4]),
    'facing_evade_divisor': ('2 3 4 5', FACING[0]),
    'facing_status_resist': ('5 -5 -6 -30', FACING[1]),
    'level_cap': ('99', [0x080C9BAA, 0x080C9BAE, 0x0812E672, 0x08133120]),
    'exp_base': ('15', [0x0812E652, 0x0812E654, 0x0812E655]),
    'exp_least': ('3', [0x0812E65E]),
    'exp_most': ('80', [0x0812E664, 0x0812E668]),
    'mission_fee_step': ('150', [0x080CE80C]),
    'mp_per_turn': ('8', [0x08093096, 0x08093098, 0x08093099]),
    'half_hp_shift': ('2', [0x08131A6A, 0x08131A6B]),
}
FIRST, SECOND = 0x0203E000, 0x0203E200      # two units for a called routine
BLIND = 0xE9                                # the status byte of Blind


def build(rom, folder, _on=None, **values):
    """The image (`_on`, or the ROM) built with the sheet's `values` changed;
    the sheet is put back."""
    path = os.path.join(folder, bn.FILE)
    with open(path, 'rb') as f:
        kept = f.read()
    sheet = [dict(r, value=values.get(r['name'], r['value']))
             for r in files.read(path)]
    with open(path, 'w', encoding='utf-8', newline='') as f:
        f.writelines('\t'.join(r[c] for c in bn.COLUMNS) + '\n'
                     for r in [dict(zip(bn.COLUMNS, bn.COLUMNS))] + sheet)
    try:
        b = RomBuilder(rom)
        if _on:
            b.buf[:len(_on)] = _on
        campaign._stats(b, folder)
        return bytes(b.buf)
    finally:
        with open(path, 'wb') as f:
            f.write(kept)


def refused(rom, folder, _on=None, **values):
    try:
        build(rom, folder, _on, **values)
    except SystemExit as e:
        return str(e)
    return ''


def main():
    rom = t.rom()
    folder = t.work('battlenumbers', 'stats')
    shutil.rmtree(folder, ignore_errors=True)
    stats.dump(rom, folder)
    bn.export(rom, folder)
    sheet = {r['name']: r['value']
             for r in files.read(os.path.join(folder, bn.FILE))}
    t.check('every number is read, with the game\'s values',
            set(sheet) == set(EDITS) and sheet['level_cap'] == '50'
            and sheet['facing_evade_divisor'] == '1 2 2 4'
            and sheet['facing_status_resist'] == '0 -10 -10 -20', sheet)
    plain = build(rom, folder)
    t.check('an unedited sheet changes no byte', plain[:len(rom)] == rom)
    for name, (value, sites) in EDITS.items():
        image = build(rom, folder, **{name: value})
        wrote = {B + i for i in t.diff_offsets(plain, image)}
        got = bn.NUMBERS[name].read(image)
        t.check('%s writes only its own bytes and reads back' % name,
                wrote and wrote <= set(sites)
                and got == bn.parse(name, value),
                (sorted(map(hex, wrote)), got))
    for name, value in (('facing_evade_divisor', '1 0 2 4'),
                        ('facing_evade_divisor', '1 2 4'),
                        ('level_cap', '100'), ('level_cap', '0'),
                        ('half_hp_shift', '0'), ('exp_base', '101')):
        t.check('%s = %s is refused' % (name, value),
                name in refused(rom, folder, **{name: value}))
    for name, at in (('accuracy_turbo_mp', 0x0812C62D),
                     ('facing_status_resist', 0x0812D2EC),
                     ('exp_base', 0x0812E655)):
        other = bytearray(rom)
        other[at - B] ^= 0x40
        t.check('%s is refused on another instruction' % name,
                'not the one expected' in refused(
                    rom, folder, bytes(other), **{name: EDITS[name][0]}))

    if os.path.isfile(t.mgba.CORE):
        path = t.work('battlenumbers', 'changed.gba')
        with open(path, 'wb') as f:
            f.write(build(rom, folder, accuracy_target_blind='33'))
        for image, where, expected in ((rom, t.ROM, -20), (None, path, -33)):
            game = t.Machine(where, image or rom)
            game.put(FIRST, bytes(0x200))
            game.put(SECOND, bytes(0x200))
            game.write(SECOND + BLIND, 0xFF)
            got = struct.unpack('<i', struct.pack(
                '<I', game.call(0x0812C634, FIRST, SECOND) & 0xFFFFFFFF))[0]
            t.check('the game takes %d from the evasion of a blind target'
                    % -expected, got == expected, got)
    else:
        print('no mGBA core: the routine is not run')
    t.finish()


if __name__ == '__main__':
    main()
