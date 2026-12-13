#!/usr/bin/env python3
"""Proof that scriptasm turns cutscene bytes into text and back exactly.

Run:  python tools/script_roundtrip.py "path/to/Final Fantasy Tactics Advance (USA).gba"

Every figure is measured here, not remembered, and each claim is followed by
the control that would catch it being wrong.  A passing round trip proves only
that the text is a faithful container; it does not prove any operand *name* is
right - docs/formats.md records how those were verified separately.
"""
import collections
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cutscenes as cs                                       # noqa: E402
import scriptasm as sa                                       # noqa: E402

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
    check('named opcodes', len(sa.OPERANDS), 20)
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
    report('distinct opcodes used', len({it[1] for b in uniq.values()
                                         for it in sa.items(b, lens)
                                         if it[0] == 'op'}))

    print('\n8. offsets are informative only')
    one = next(iter(uniq.values()))
    stripped = '\n'.join(line.split(': ', 1)[1]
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
    must_raise('a document whose extent changed length',
               lambda: sa.load_archive(
                   '[script 1:0 addr=0x089A5E6C len=4]\nwait 1\n', lens))

    print('\n11. a changed instruction really changes the bytes')
    orig = sa.dumps(one, lens)
    edited = orig.replace('maptype 1', 'maptype 0', 1)
    check('the edit is present in the text', edited != orig, True)
    a1, a2 = sa.loads(orig, lens), sa.loads(edited, lens)
    check('assembled length is unchanged', len(a1), len(a2))
    check('bytes that differ', sum(x != y for x, y in zip(a1, a2)), 1)

    print()
    if FAIL:
        print('FAILED: %d check(s): %s' % (len(FAIL), ', '.join(FAIL)))
        return 1
    print('Every check passed: text <-> bytes is an exact inverse over all '
          '%d extents,' % len(uniq))
    print('%.1f%% of instructions carry a verified name, and the rest come '
          'back verbatim.' % (100 * kinds['named'] / tot))
    return 0


if __name__ == '__main__':
    if len(sys.argv) != 2:
        print(__doc__)
        raise SystemExit(2)
    raise SystemExit(main(sys.argv[1]))
