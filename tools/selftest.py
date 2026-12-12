#!/usr/bin/env python3
"""End-to-end check of the write side: edit, patch, then read it back.

This is the write-side counterpart of extract_all.py.  It makes a real set of
edits, emits both patch formats, and then re-reads the *modified* ROM with the
same readers that validated the original - following the same pointer literals
the game follows, so a relocated archive is found the way the game finds it.

The rebuild replaces the archive's 34 unused slots (the ones whose offsets
point into 0xFF filler) with an explicit single 0x02 terminator.  That is a
deliberate change, not a faithful copy: it makes every slot parse.

Run:  python tools/selftest.py "path/to/Final Fantasy Tactics Advance (USA).gba"

**This verifies internal consistency only.**  It does not run the game.  A
patch that passes here is not known to boot.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from build import RomBuilder
from cutscenes import read_archive, archive_base, opcode_lengths
from encounters import read_encounters, check_layout
from patch import apply_bps, apply_ips

ENC = 20            # the encounter we retarget
NEW_MAP = 7
GROUP, SCRIPT = 4, 0
NEW_MESSAGE = 5


def script_bytes(entry):
    out = bytearray()
    for i in entry['instructions']:
        out.append(i['op'])
        out += bytes.fromhex(i['operands'])
    return bytes(out)


def main(path):
    rom = open(path, 'rb').read()
    lengths = opcode_lengths(rom)
    fail = []

    def check(label, got, want):
        ok = got == want
        if not ok:
            fail.append(label)
        print('    %-58s %s' % (label + ':', 'ok' if ok else 'FAIL %r != %r' % (got, want)))

    print('[1] load and verify the source ROM')
    b = RomBuilder(rom)
    hits, control = b.arena_reference_estimate()
    print('    SHA-1 matches; arena verified to be all 0xFF')
    print('    apparent arena pointers in code: %d (control window: %d)'
          % (hits, control))

    print('\n[2] edit an encounter in place')
    before = read_encounters(rom)
    old = next(e for e in before if e['index'] == ENC)
    print('    encounter %d was map %d with %d units'
          % (ENC, old['map'], old['unit_count']))
    b.set_map(ENC, NEW_MAP)
    tmpl = b.get_units(ENC)
    squad = [RomBuilder.unit(job=0x2A, level=30, x=3 + k, y=4,
                             facing=2, template=tmpl[0])
             for k in range(len(tmpl) + 2)]      # two MORE units than before
    b.set_units(ENC, squad)
    blk = b.commit_units()
    print('    -> map %d with %d units (grew by 2); all 442 lists rewritten'
          % (NEW_MAP, len(squad)))
    print('    contiguously at 0x%08X so the pointer-gap invariant still holds'
          % blk)

    print('\n[3] rebuild and relocate the cutscene archive')
    arc = read_archive(rom)
    groups = [[] for _ in range(arc['groups'])]
    for s in arc['scripts']:
        groups[s['group'] - 1].append(script_bytes(s) if s['ok'] else b'\x02')
    # retarget one script's map and change one line of its dialogue
    raw = bytearray(groups[GROUP - 1][SCRIPT])
    p = 0
    changed_map = changed_msg = False
    while p < len(raw):
        op = raw[p]
        if op == 0x0C and not changed_map:
            raw[p + 1] = NEW_MAP; changed_map = True
        if op == 0x0F and not changed_msg:
            raw[p + 1] = NEW_MESSAGE; changed_msg = True
        if op == 0x02:
            break
        p += lengths[op]
    groups[GROUP - 1][SCRIPT] = bytes(raw)
    addr = b.rebuild_two_level('cutscenes', groups, width=4)
    print('    archive rebuilt at 0x%08X, literal 0x081223C0 repointed' % addr)
    print('    %s' % b.summary())

    print('\n[4] emit patches (each one is applied back and compared)')
    bps = b.patch('bps')
    ips = b.patch('ips')
    print('    BPS %7d bytes   IPS %7d bytes' % (len(bps), len(ips)))
    check('BPS applied to the source reproduces the build',
          apply_bps(rom, bps) == b.result(), True)
    check('IPS applied to the source reproduces the build',
          apply_ips(rom, ips) == b.result(), True)

    print('\n[5] read the MODIFIED rom back with the same readers')
    new = b.result()
    check('encounter table layout still self-consistent', len(check_layout(new)), 0)
    after = read_encounters(new)
    got = next(e for e in after if e['index'] == ENC)
    check('encounter %d map' % ENC, got['map'], NEW_MAP)
    check('encounter %d unit count' % ENC, got['unit_count'], len(squad))
    check('encounter %d first unit job' % ENC, got['units'][0]['job_id'], 0x2A)
    check('encounter %d first unit level' % ENC, got['units'][0]['level'], 30)
    check('every other encounter unchanged',
          [e['map'] for e in after if e['index'] != ENC],
          [e['map'] for e in before if e['index'] != ENC])

    arc2 = read_archive(new)
    check('archive base followed from the literal', archive_base(new), addr)
    check('group count preserved', arc2['groups'], arc['groups'])
    check('slot count preserved', len(arc2['scripts']), len(arc['scripts']))
    check('every slot now parses and terminates',
          sum(1 for s in arc2['scripts'] if s['ok']), len(arc2['scripts']))
    s2 = next(s for s in arc2['scripts']
              if s['group'] == GROUP and s['script'] == SCRIPT)
    sel = [int(i['operands'][:2], 16) for i in s2['instructions'] if i['op'] == 0x0C]
    check('edited script selects map %d' % NEW_MAP, sel[0], NEW_MAP)
    msg = [i['message']['index'] for i in s2['instructions'] if i['op'] == 0x0F]
    check('edited script shows message %d' % NEW_MESSAGE, msg[0], NEW_MESSAGE)
    check('event directory still agrees with the walk',
          [(e['group'], e['script']) for e in arc2['events']],
          [(s['group'], s['script']) for s in arc2['scripts']])

    print('\n' + '=' * 64)
    if fail:
        print('FAILED %d check(s): %s' % (len(fail), ', '.join(fail)))
        return 1
    print('All write-side checks passed. The edits survive a patch round trip')
    print('and read back through the pointer literals the game uses.')
    print('Not verified: that the game boots. No emulator was run.')
    return 0


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
