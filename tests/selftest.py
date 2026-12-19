#!/usr/bin/env python3
"""End-to-end check of the write side: edit, patch, then read it back.

This is the write-side counterpart of extract_all.py.  It makes a real set of
edits, emits both patch formats, and then re-reads the *modified* ROM with the
same readers that validated the original - following the same pointer literals
the game follows, so a relocated archive is found the way the game finds it.

The archive is rebuilt from **verbatim script bytes**, sliced by extent from
the pointers.  Re-serialising disassembled instructions instead silently drops
everything past each script's first 0x02 - 41% of this archive - because a
script does not end there.  The game boots either way and then freezes on the
opening cutscene; only running it in an emulator found this.  See
cutscenes.raw_scripts().

Run:  python tests/selftest.py "path/to/Final Fantasy Tactics Advance (USA).gba"

**This verifies internal consistency only.**  It does not run the game.  A
patch that passes here is not known to boot - use tests/boot_test.py for
that, and read its note on controls before trusting a green result.
"""
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ffta.core.build import RomBuilder, B
from ffta.scene.cutscenes import (read_archive, archive_base, opcode_lengths,
                       raw_scripts)
from ffta.strings.dialogue import editable
from ffta.strings.dlgarc import archive_base as dlg_base
from ffta.battle.encounters import read_encounters, check_layout
from ffta.core.patch import apply_bps, apply_ips
from ffta.strings import textcodec as tc

ENC = 20            # the encounter we retarget
NEW_MAP = 51        # it ships as map 7, so 7 would assert nothing
GROUP, SCRIPT = 4, 0
SCRIPT_NEW_MAP = 7  # that script's opcode 0x0C ships as 0
NEW_MESSAGE = 5
DLG_BANK, DLG_SLOT = 1, 5           # the opening line, uncompressed format 0
DLG_NEW = ("What's your problem,@nnew kid? Lost in@nthe snow, are you?"
           "@a@c@0")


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
    check('the new map id differs from the shipped one', old['map'] != NEW_MAP, True)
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
    raws = raw_scripts(rom)
    groups = [[] for _ in range(arc['groups'])]
    for r in raws:
        groups[r['group'] - 1].append(bytearray(r['bytes']))
    kept = sum(len(x) for g in groups for x in g)
    check('rebuild carries the whole archive, not just the parsed prefix',
          kept > 110000, True)
    # retarget one script's map and change one line of its dialogue
    raw = groups[GROUP - 1][SCRIPT]
    p = 0
    changed_map = changed_msg = False
    while p < len(raw) and not (changed_map and changed_msg):
        op = raw[p]
        if op >= len(lengths) or lengths[op] == 0:
            break
        if op == 0x0C and not changed_map:
            check('the script does not already select map %d' % SCRIPT_NEW_MAP,
                  raw[p + 1] != SCRIPT_NEW_MAP, True)
            raw[p + 1] = SCRIPT_NEW_MAP; changed_map = True
        if op == 0x0F and not changed_msg:
            check('the script does not already show message %d' % NEW_MESSAGE,
                  raw[p + 1] != NEW_MESSAGE, True)
            raw[p + 1] = NEW_MESSAGE; changed_msg = True
        p += lengths[op]
    check('both script edits were placed', changed_map and changed_msg, True)
    addr = b.rebuild_two_level('cutscenes',
                               [[bytes(x) for x in g] for g in groups], width=4)
    print('    archive rebuilt at 0x%08X, literal 0x081223C0 repointed' % addr)

    print('\n[3b] rebuild and relocate the dialogue archive, with a LONGER line')
    before_msgs = {(e['archive'], e['bank'], e['index']): e['text']
                   for e in editable(rom)}
    src = next(e for e in editable(rom) if e['archive'] == 'story'
               and e['bank'] == DLG_BANK and e['index'] == DLG_SLOT)
    newraw = tc.loads(DLG_NEW)
    check('the replacement line is longer than the one that shipped',
          len(newraw) > len(src['payload']), True)
    dlg_at, rep = b.rebuild_dialogue(
        {(DLG_BANK, DLG_SLOT): struct.pack('<H', src['flags']) + newraw},
        wipe=True)
    print('    story %d:%d payload %d -> %d bytes'
          % (DLG_BANK, DLG_SLOT, len(src['payload']), len(newraw)))
    print('    archive rebuilt at 0x%08X (%d bytes, %+d), literal 0x08009A88 '
          'repointed' % (dlg_at, rep['size'], rep['grew']))
    print('    %d bank slot(s) over %d distinct bank(s); %d rebuilt'
          % (rep['bank_slots'], rep['banks'], len(rep['rebuilt'])))
    check('the archive grew by exactly what the line gained',
          rep['grew'], len(newraw) - len(src['payload']))
    print('    the original archive is wiped, so nothing can read it by '
          'accident')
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
    # NOT checked: how many slots "terminate on 0x02". Walking a script is
    # unbounded, so in the original that count included walks that ran out of
    # their own script and found a 0x02 in the next one. It measures the
    # archive's byte layout, not script termination, and changes meaning the
    # moment anything is repacked. The byte-for-byte check below is the real
    # one.
    # Read the rebuilt archive's scripts back by extent and compare bytes.
    # This is the check that would have caught the truncated rebuild: the one
    # that froze the opening cutscene passed every other check in this file.
    want = [bytes(x) for g in groups for x in g]
    size = 4 * len(groups) + sum(4 * len(g) for g in groups) + sum(map(len, want))
    back = [x['bytes'] for x in raw_scripts(new, base=addr, end=addr + size)]
    check('slot count read back', len(back), len(want))
    bad = [i for i, (g, w) in enumerate(zip(back, want)) if g != w]
    check('every script reads back byte for byte', bad[:5], [])
    check('rebuilt archive is the size we wrote', sum(map(len, back)),
          sum(map(len, want)))
    s2 = next(s for s in arc2['scripts']
              if s['group'] == GROUP and s['script'] == SCRIPT)
    sel = [int(i['operands'][:2], 16) for i in s2['instructions'] if i['op'] == 0x0C]
    check('edited script selects map %d' % SCRIPT_NEW_MAP,
          sel[0], SCRIPT_NEW_MAP)
    msg = [i['message']['index'] for i in s2['instructions'] if i['op'] == 0x0F]
    check('edited script shows message %d' % NEW_MESSAGE, msg[0], NEW_MESSAGE)
    check('event directory still agrees with the walk',
          [(e['group'], e['script']) for e in arc2['events']],
          [(s['group'], s['script']) for s in arc2['scripts']])

    print('\n[6] read the relocated dialogue archive back, through its literal')
    check('dialogue base followed from the literal', dlg_base(new), dlg_at)
    after_msgs = {(e['archive'], e['bank'], e['index']): e['text']
                  for e in editable(new)}
    check('every message still readable', len(after_msgs), len(before_msgs))
    check('the edited line reads back as written',
          after_msgs.get(('story', DLG_BANK, DLG_SLOT)), DLG_NEW)
    moved_text = {k for k in before_msgs
                  if before_msgs[k] != after_msgs.get(k)}
    check('exactly one message changed', moved_text,
          {('story', DLG_BANK, DLG_SLOT)})
    # The slot a script names must still point at the same line. Growth moves
    # every later entry in the bank, so this is the check that would catch an
    # off-by-one in the offset table - and it is slot *indices*, not
    # addresses, that every 0x0F operand in the archive depends on.
    check('no message landed under a different slot index',
          sorted(after_msgs), sorted(before_msgs))

    print('\n[7] the authoring path lands on the images that were boot-tested')
    # The two growth images in make_mod.py are the ones that were run in an
    # emulator and watched frame by frame.  So the useful question about the
    # dump-edit-apply cycle is not whether it is internally consistent - it is
    # whether it produces *those bytes*.  If it does, it inherits their boot
    # test instead of needing one of its own.
    import hashlib
    import tempfile
    from research import make_mod as mm
    from ffta.scene import scriptasm as sa
    from ffta.strings import dialogue as dlg

    def sha1(x):
        return hashlib.sha1(x).hexdigest()

    with tempfile.TemporaryDirectory() as tmp:
        txt = os.path.join(tmp, 'dialogue.txt')
        dlg.dump(rom, txt)
        doc = open(txt, encoding='utf-8').read()
        was = "What's your problem,@nnew kid?@a@c@0"
        check('the opening line is in the dump', was + '\n' in doc, True)
        open(txt, 'w', encoding='utf-8', newline='\n').write(
            doc.replace(was + '\n', DLG_NEW + '\n', 1))
        authored, rep = dlg.apply(rom, txt, wipe=True)
        hand, _ = mm.build(rom, 'dlggrow')
        check('one message went through the archive', len(rep['arc']), 1)
        check('authored dialogue == the boot-tested dlggrow image',
              sha1(authored), sha1(hand))

        doc = sa.dump_archive(rom)
        grown = ''.join(
            blk.rstrip('\n') + '\nFFFF: .byte 0x02\n' * mm.GROW_PAD
            for blk in re.split(r'(?m)^(?=\[script )', doc) if blk.strip())
        authored, rep = sa.apply(rom, grown, wipe=True)
        hand, _ = mm.build(rom, 'scriptgrow0')
        check('every extent grew', rep['resized'], 213)
        check('authored scripts == the boot-tested scriptgrow0 image',
              sha1(authored), sha1(hand))

        # A *compressed* entry made longer.  `apply` used to refuse these
        # outright: an equal-length payload is not an equal-length entry once
        # it is re-compressed, so there was nowhere to put it.
        dlg.dump(rom, txt)
        doc = open(txt, encoding='utf-8').read()
        src = {(e['archive'], e['bank'], e['index']): e
               for e in dlg.editable(rom)}
        ck = next(k for k, e in sorted(src.items())
                  if e['archive'] == 'story' and e['compressed']
                  and '@a@c@0' in e['text'])
        longer = src[ck]['text'].replace('@a@c@0', ' indeed.@a@c@0')
        open(txt, 'w', encoding='utf-8', newline='\n').write(
            doc.replace(src[ck]['text'] + '\n', longer + '\n', 1))
        img, rep = dlg.apply(rom, txt)
        check('a compressed message was re-compressed longer',
              rep['compressed'], 1)
        check('one bank was taken apart, the other 53 copied',
              len(rep['archive']['rebuilt']), 1)
        after = {(e['archive'], e['bank'], e['index']): e['text']
                 for e in dlg.editable(img)}
        check('it reads back as written', after.get(ck), longer)
        # Editing one bank slot edits every slot that aliases it - slots 0 and
        # 60 are one block, as are 36, 40, 41, 43, 54, 56, 57, 58 and 59.  So
        # the set that changed is not {the slot named}; it is {every slot that
        # reaches the same bytes}, and anything outside that set is a bug.
        from ffta.strings import dlgarc as _da
        _top = _da.bank_offsets(rom)
        _aliases = {('story', bi, ck[2]) for bi, o in enumerate(_top)
                    if o == _top[ck[1]]}
        check('%d alias(es) of that bank slot' % len(_aliases),
              sorted(b for _, b, _ in _aliases), [0, 60])
        check('and nothing outside them moved',
              {k for k in src if src[k]['text'] != after.get(k)}, _aliases)

        img, rep = dlg.apply(rom, txt, relocate='never')
        check('with relocation off the same edit is refused',
              len(rep['refused']), 1)

    # Nine bank slots are aliases for one block, so two edits can name
    # different "banks" and mean the same bytes.  Taking the last one quietly
    # is how an edit to bank 40 stops being an edit to bank 41.
    from ffta.strings import dlgarc
    try:
        dlgarc.rebuild(rom, edits={(36, 2): b'\x20\x00\x00',
                                   (41, 2): b'\x20\x00\x01'})
        check('conflicting edits to two aliases of one bank', 'accepted',
              'refused')
    except ValueError:
        check('conflicting edits to two aliases of one bank', 'refused',
              'refused')

    print('\n[8] move the encounter table, and make it longer')
    # The archives each hang off one literal.  This table does not: 31
    # pointers reach it, and the scan that finds them is the whole mechanism.
    from ffta.core import literals
    from ffta.battle import encounters as en
    from ffta.core.build import TABLES, ENC_REC

    spec = TABLES['encounters']
    at_base, inside, rejected = literals.table_pointers(
        rom, spec['base'], spec['stride'], spec['records'])
    check('pointers holding the encounter base', len(at_base), 27)
    check('pointers into the middle of it', len(inside), 4)
    check('words in range that no load reaches', len(rejected), 0)
    check('the interior ones name records 1 and 29',
          sorted({(v - spec['base']) // spec['stride'] for _, v, _ in inside}),
          [1, 29])
    mspec = TABLES['maps']
    mb, mi, mr = literals.table_pointers(
        rom, mspec['base'], mspec['stride'], mspec['records'])
    check('pointers holding the map archive base', len(mb), 29)
    check('pointers into the middle of it', len(mi), 0)

    b8 = RomBuilder(rom)
    at, trep = b8.relocate_table('encounters', wipe=True)
    moved = b8.result()
    check('every pointer was repointed', trep['pointers'], 31)
    check('the table is found through a literal', en.table_base(moved), at)
    before_enc = en.read_encounters(rom, base=spec['base'])
    check('all 442 records read back identical',
          en.read_encounters(moved), before_enc)
    check('the unit-pointer invariant still holds',
          en.check_layout(moved), [])
    # Slot 0 is coordinate data, not a record: five absolute pointers reach
    # it, so the wipe must not touch it and the bytes must still be there.
    check('slot 0 is left where it was',
          moved[spec['base'] - B:spec['base'] - B + ENC_REC],
          rom[spec['base'] - B:spec['base'] - B + ENC_REC])
    check('records 1.. are wiped at the old address',
          set(moved[spec['base'] - B + ENC_REC:
                    spec['base'] - B + spec['records'] * ENC_REC]), {0xFF})

    b9 = RomBuilder(rom)
    tmpl = rom[spec['base'] - B + ENC_REC:spec['base'] - B + 2 * ENC_REC]
    at9, grep = b9.relocate_table('encounters', extra=[tmpl] * 8, wipe=True)
    grown = b9.result()
    check('8 appended records', (grep['records'], grep['added']), (451, 8))
    check('the builder now addresses encounter 450', b9.enc_count, 450)
    check('records 1..442 are untouched by the growth',
          en.read_encounters(grown, count=442), before_enc)
    check('record 443 is the clone of encounter 1',
          grown[at9 - B + 443 * ENC_REC:at9 - B + 444 * ENC_REC], tmpl)

    try:
        RomBuilder(rom).relocate_table('maps')
        check('moving the map archive without a field list', 'accepted',
              'refused')
    except ValueError:
        check('moving the map archive without a field list', 'refused',
              'refused')

    print('\n[9] the data tables through the spreadsheet')
    from ffta.gamedata import stats
    with tempfile.TemporaryDirectory() as d:
        stats.dump(rom, d)
        b10 = RomBuilder(rom)
        check('applying an unedited dump changes nothing',
              (stats.apply(b10, d), bytes(b10.result()) == rom), (0, True))
    b11 = RomBuilder(rom)
    stats.edit(b11, 'jobs', 2, move=7, resist_fire=3, attack=999)
    stats.edit(b11, 'items', 1, attack=-5)
    out = bytes(b11.result())
    soldier = stats.rows(out, 'jobs')[2]
    check('three job fields read back',
          (soldier['move'], soldier['resist_fire'], soldier['attack']),
          (7, 3, 999))
    check('a negative item stat reads back',
          stats.rows(out, 'items')[1]['attack'], -5)
    check('neighbouring bit fields are untouched',
          (soldier['resist_wind'], soldier['defence']),
          (stats.rows(rom, 'jobs')[2]['resist_wind'],
           stats.rows(rom, 'jobs')[2]['defence']))
    try:
        stats.edit(RomBuilder(rom), 'jobs', 2, resist_fire=4)
        check('a value that does not fit its field', 'accepted', 'refused')
    except ValueError:
        check('a value that does not fit its field', 'refused', 'refused')

    print('\n[10] the unit record keeps its whole ability mask')
    # 20 bytes, +0x14..+0x27 (func_080C9F88).  No shipped unit sets the last
    # two, so only a made-up record can tell a short read from a full one.
    unit = bytearray(en.UNIT)
    unit[0x14], unit[0x27], unit[0x28] = 0x01, 0x80, 0xAA
    check('first and last mask bit read, reaction byte left out',
          en.read_unit(bytes(unit))['abilities'], '01' + '00' * 18 + '80')

    print('\n' + '=' * 64)
    if fail:
        print('FAILED %d check(s): %s' % (len(fail), ', '.join(fail)))
        return 1
    print('All write-side checks passed. The edits survive a patch round trip')
    print('and read back through the pointer literals the game uses.')
    print('Not verified here: that the game boots - run tests/boot_test.py.')
    return 0


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
