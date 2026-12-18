#!/usr/bin/env python3
"""Proof that scriptasm turns cutscene bytes into text and back exactly.

Run:  python tests/script_roundtrip.py "path/to/Final Fantasy Tactics Advance (USA).gba"

Every figure is measured here, not remembered, and each claim is followed by
the control that would catch it being wrong.  A passing round trip proves only
that the text is a faithful container; it does not prove any operand *name* is
right - docs/formats.md records how those were verified separately.
"""
import collections
import os
import random
import re
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools'))

import cutscenes as cs                                       # noqa: E402
import scriptasm as sa                                       # noqa: E402
import probe_script_end as pe                                # noqa: E402

FAIL = []


def check(label, got, want):
    ok = got == want
    print('%-62s %s' % (label + ':', got if ok else '%s (expected %s)'
                        % (got, want)))
    if not ok:
        FAIL.append(label)


def report(label, value):
    print('%-62s %s' % (label + ':', value))


def must_raise(label, fn):
    try:
        fn()
    except Exception:
        print('%-62s refused' % (label + ':'))
        return
    print('%-62s NOT REFUSED' % (label + ':'))
    FAIL.append(label)


def main(path):
    rom = open(path, 'rb').read()
    lens = sa.lengths(rom)

    print('\n1. the opcode table comes from the ROM')
    check('opcodes in the dispatch table at 0x083A7EE4', len(lens), 114)
    report('lengths seen', '%d..%d' % (min(lens), max(lens)))

    print('\n2. every named operand layout matches the width the ROM gives')
    check('named opcodes', len(sa.OPERANDS), 114)
    check('and no two share a name',
          len({n for n, _ in sa.OPERANDS.values()}), 114)
    check('an old dump\'s jump is still understood',
          sa.loads('jump 5 0', lens), sa.loads('spawn_as 5 0', lens))
    check('signed byte operands go round',
          sa.dumps(sa.loads('slide_to 1 -1 -128 0 512', lens), lens),
          '0000: slide_to 1 -1 -128 0 512')
    check('op_XX is still accepted for a named opcode',
          sa.loads('op_24 0f', lens), sa.loads('hide 15', lens))
    check('check_spec accepts the spec', sa.check_spec(lens), True)
    saved = sa.OPERANDS[0x15]
    try:
        sa.OPERANDS[0x15] = ('wait', ('u8', 'u8'))
        must_raise('a spec one byte too wide', lambda: sa.check_spec(lens))
    finally:
        sa.OPERANDS[0x15] = saved
    check('spec restored', sa.check_spec(lens), True)

    print('\n3. the archive, sliced by pointer')
    scripts = cs.raw_scripts(rom)
    uniq = {}
    for s in scripts:
        uniq.setdefault(s['addr'], s['bytes'])
    check('slots', len(scripts), 233)
    check('distinct extents', len(uniq), 213)
    report('bytes in distinct extents', sum(len(b) for b in uniq.values()))

    print('\n4. text and bytes are exact inverses')
    bad = [a for a, b in uniq.items() if sa.loads(sa.dumps(b, lens), lens) != b]
    check('extents where loads(dumps(x)) != x', len(bad), 0)

    print('\n5. every byte is accounted for')
    short = 0
    for b in uniq.values():
        total = sum(1 if it[0] == 'raw' else 1 + len(it[2])
                    for it in sa.items(b, lens))
        if total != len(b):
            short += 1
    check('extents whose item widths do not sum to their length', short, 0)

    print('\n6. the text is canonical - dumping a reassembly is identical')
    noncanon = [a for a, b in uniq.items()
                if sa.dumps(sa.loads(sa.dumps(b, lens), lens), lens)
                != sa.dumps(b, lens)]
    check('extents whose text is not canonical', len(noncanon), 0)

    print('\n7. how much of the archive is actually named')
    kinds = collections.Counter()
    for b in uniq.values():
        for it in sa.items(b, lens):
            if it[0] == 'raw':
                kinds['.byte'] += 1
            elif it[1] in sa.OPERANDS:
                kinds['named'] += 1
            else:
                kinds['op_XX'] += 1
    tot = sum(kinds.values())
    report('instructions', tot)
    for k in ('named', 'op_XX', '.byte'):
        report('  %s' % k, '%d (%.1f%%)' % (kinds[k], 100 * kinds[k] / tot))
    check('instructions left as op_XX', kinds['op_XX'], 0)
    report('distinct opcodes used', len({it[1] for b in uniq.values()
                                         for it in sa.items(b, lens)
                                         if it[0] == 'op'}))

    print('\n8. offsets are informative only')
    one = next(iter(uniq.values()))
    stripped = '\n'.join(line.split(': ', 1)[-1]      # labels have no offset
                         for line in sa.dumps(one, lens).splitlines())
    check('text without offsets assembles the same bytes',
          sa.loads(stripped, lens) == sa.loads(sa.dumps(one, lens), lens), True)
    check('and those bytes are the original extent',
          sa.loads(stripped, lens) == one, True)

    print('\n9. the archive document round trips as a whole')
    doc = sa.dump_archive(rom)
    back = sa.load_archive(doc, lens)
    check('extents in the document', len(back), len(uniq))
    check('extents that differ after a document round trip',
          sum(1 for a, b in back.items() if b != uniq[a]), 0)

    print('\n10. negative controls - each of these must be refused')
    must_raise('an unknown mnemonic',
               lambda: sa.loads('frobnicate 1', lens))
    must_raise('too few operands for message',
               lambda: sa.loads('message 1 2', lens))
    must_raise('too many operands for wait',
               lambda: sa.loads('wait 1 2', lens))
    must_raise('a byte value over 255',
               lambda: sa.loads('wait 300', lens))
    must_raise('a nibble pair out of range',
               lambda: sa.loads('place 1 3/99 0 0/0 1', lens))
    must_raise('a nibble field without a slash',
               lambda: sa.loads('place 1 35 0 0/0 1', lens))
    must_raise('.byte with a non-hex value',
               lambda: sa.loads('.byte zz', lens))
    must_raise('an opcode outside the ROM table',
               lambda: sa.loads('op_FF 00', lens))
    must_raise('op_XX with the wrong operand count',
               lambda: sa.loads('op_4D 01', lens))
    must_raise('a document whose extent changed length, relocation off',
               lambda: sa.load_archive(
                   '[script 1:0 addr=0x089A5E6C len=4]\nwait 1\n', lens,
                   allow_growth=False))
    must_raise('an address the archive does not contain',
               lambda: sa.apply(
                   rom, '[script 1:0 addr=0x08123456 len=1]\nend\n'))

    print('\n11. the authoring path: growing an extent, and refusing to')
    OPENING = 0x089A5E6C
    doc = sa.dump_archive(rom)
    orig = {}
    for r in cs.raw_scripts(rom):
        orig.setdefault(r['addr'], r['bytes'])

    def edit(addr, fn):
        out = []
        for blk in re.split(r'(?m)^(?=\[script )', doc):
            if not blk.strip():
                continue
            h = sa.HEAD.match(blk.splitlines()[0])
            out.append(fn(blk) if int(h.group(3), 16) == addr else blk)
        return ''.join(out)

    img, rep = sa.apply(rom, doc)
    check('an unedited document reproduces the ROM', img == rom, True)
    check('and relocates nothing', rep['relocated'], False)

    def tail(blk):
        return blk.rstrip('\n') + '\nFFFF: .byte 0x02\n' * 16

    img, rep = sa.apply(rom, edit(OPENING, tail))
    check('16 bytes appended to one extent: it relocated',
          rep['relocated'], True)
    check('and only that extent grew', (rep['resized'], rep['grew']), (1, 16))
    check('the archive is reachable through its literal',
          '0x%08X' % cs.archive_base(img), '0x%08X' % rep['base'])
    must_raise('reading a relocated archive with the shipped end address',
               lambda: cs.raw_scripts(img))
    before = cs.raw_scripts(rom)
    after = cs.raw_scripts(img, end=rep['base'] + rep['size'])
    check('the slot count is unchanged', (len(before), len(after)),
          (233, 233))
    # Slots that shared an extent get their own copy when the archive is
    # rebuilt: 233 slots over 213 addresses becomes 233 over 233.  Nothing
    # reads an extent's identity, only its bytes, which is why `scriptgrow0`
    # played frame-identically after the same change.
    check('distinct addresses: sharing is not preserved',
          (len({r['addr'] for r in before}), len({r['addr'] for r in after})),
          (213, 233))
    # padding of a resized group is taken off and put back, so compare without
    bare = lambda b: len(sa.strip_padding(b, lens))
    check('slots whose unpadded length changed (+16 for the grown one)',
          sum(1 for x, y in zip(before, after)
              if bare(y['bytes']) != bare(x['bytes'])
              + (16 if x['addr'] == OPENING else 0)), 0)
    check('and the grown slots are the ones that shared that address',
          sum(1 for x in before if x['addr'] == OPENING),
          sum(1 for a, b in zip(before, after)
              if len(b['bytes']) == len(a['bytes']) + 16))

    # the middle: with labels every jump follows; with numbers it is refused
    def middle(blk):
        lines = blk.splitlines()
        h = len(lines) // 2
        return '\n'.join(lines[:h] + ['FFFF: wait 10'] + lines[h:]) + '\n'

    check('relative jumps in the opening extent',
          len(sa.relative_jumps(orig[OPENING], lens)), 32)

    def landing(body):
        """For each jump, the bytes of the instruction it lands on."""
        t = sa.jump_targets(body, lens)
        return [(body[a], body[b:b + (lens[body[b]] if body[b] < len(lens)
                                      else 1)][:1]) for a, b in sorted(t.items())]

    img, rep = sa.apply(rom, edit(OPENING, middle))
    grown = next(r['bytes'] for r in cs.raw_scripts(img,
                 end=rep['base'] + rep['size']) if r['group'] == 1
                 and r['script'] == 0)
    check('labels: a middle insertion is accepted', rep['risky'], [])
    check('labels: every jump lands on the same kind of instruction',
          landing(grown) == landing(orig[OPENING]), True)
    moved = sum(a != b for a, b in zip(
        sorted(y - x for x, y in sa.jump_targets(orig[OPENING], lens).items()),
        sorted(y - x for x, y in sa.jump_targets(grown, lens).items())))
    check('labels: jumps spanning the insertion were recomputed', moved > 0, True)
    check('group bases stay 4-byte aligned after a 2-byte insertion',
          {g % 4 for g in cs.groups(img, rep['base'])}, {0})
    ends = cs.extent_ends(img, rep['base'])
    was = cs.extent_ends(rom)
    empty = {(g, k) for g, k, a in cs.slots(rom, cs.ARCHIVE) if was[a] == a}
    # an empty slot gets a copy of table bytes in a rebuild, which is not code
    check('every script of the rebuilt archive still walks cleanly',
          [(g, k) for g, k, a in cs.slots(img, rep['base'])
           if (g, k) not in empty and ends[a] is not None
           and not cs.disassemble(img, a, lens, ends[a])[1]], [])

    numbers = edit(OPENING, lambda blk: blk.splitlines()[0] + '\n'
                   + sa.dumps(orig[OPENING], lens, labels=False) + '\n\n')
    check('a document with numeric jumps reproduces the ROM',
          sa.apply(rom, numbers)[0] == rom, True)
    old, doc_labels = doc, doc
    doc = numbers
    must_raise('numbers: an insertion in the middle',
               lambda: sa.apply(rom, edit(OPENING, middle)))
    img, rep = sa.apply(rom, edit(OPENING, middle), force=True)
    check('force accepts it, and says which extent was risky',
          ['0x%08X' % a for a, _ in rep['risky']], ['0x%08X' % OPENING])
    doc = doc_labels

    # 0x65 jumps too; only 0x00/0x01 used to be recognised
    branch = sa.loads('op_65 01 00 @x\nwait 1\n@x:\nend', lens)
    check('growth_risk refuses a middle insertion across a 0x65',
          sa.growth_risk(branch, branch[:5] + b'\x15\x09' + branch[5:], lens)
          is not None, True)
    check('a backward label assembles',
          sa.loads('@top:\nwait 1\nop_19 @top', lens),
          b'\x15\x01\x19\xfb\xff')
    must_raise('an undefined label', lambda: sa.loads('op_19 @nowhere', lens))
    must_raise('a label defined twice',
               lambda: sa.loads('@a:\n@a:\nend', lens))
    must_raise('a label on an instruction that is not a jump',
               lambda: sa.loads('@a:\nwait @a', lens))
    check('growth_risk passes an append', sa.growth_risk(
        orig[OPENING], orig[OPENING] + b'\x02' * 4, lens), None)
    check('growth_risk passes a prepend', sa.growth_risk(
        orig[OPENING], b'\x15\xFF' + orig[OPENING], lens), None)
    check('growth_risk passes any resize with no relative jump',
          sa.growth_risk(b'\x15\x01\x15\x02', b'\x15\x03', lens), None)

    print('\n12. a changed instruction really changes the bytes')
    orig = sa.dumps(one, lens)
    edited = orig.replace('maptype 1', 'maptype 0', 1)
    check('the edit is present in the text', edited != orig, True)
    a1, a2 = sa.loads(orig, lens), sa.loads(edited, lens)
    check('assembled length is unchanged', len(a1), len(a2))
    check('bytes that differ', sum(x != y for x, y in zip(a1, a2)), 1)

    print('\n13. walking by extent: every script decodes to its end')
    check('handlers that return a task-finished status',
          [op for op in range(len(lens))
           if pe.statuses(rom, struct.unpack_from(
               '<I', rom, cs.OPCODES - cs.B + op * 6 + 2)[0] & ~1)],
          list(cs.TERMINATORS))
    ends = cs.extent_ends(rom)

    def walk(table):
        return {a: cs.disassemble(rom, a, table, e) for a, e in ends.items()}

    got = walk(lens)
    check('distinct addresses', len(got), 213)
    check('of which empty slots', sum(not i for i, _ in got.values()), 6)
    check('walks that fail', sum(not ok for _, ok in got.values()), 0)
    check('instructions', sum(len(i) for i, _ in got.values()), 34395)
    # Control: the same walk must be able to fail.
    rnd, worst = random.Random(1), []
    for _ in range(20):
        table = lens[:]
        rnd.shuffle(table)
        worst.append(sum(not ok for _, ok in walk(table).values()))
    report('control: fewest failures with shuffled lengths', min(worst))
    check('control: shuffled lengths fail on over half', min(worst) > 106, True)

    print()
    if FAIL:
        print('FAILED: %d check(s): %s' % (len(FAIL), ', '.join(FAIL)))
        return 1
    print('Every check passed: text <-> bytes is an exact inverse over all '
          '%d extents,' % len(uniq))
    print('%.1f%% of items are written under a name; the rest are loose bytes.'
          % (100 * kinds['named'] / tot))
    return 0


if __name__ == '__main__':
    if len(sys.argv) != 2:
        print(__doc__)
        raise SystemExit(2)
    raise SystemExit(main(sys.argv[1]))
