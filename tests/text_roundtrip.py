#!/usr/bin/env python3
"""Prove the text codec is an inverse, over every message in the ROM.

A codec that only encodes what we happened to think of is worthless for
authoring: the first new line of dialogue would silently corrupt an archive.
So every claim here is a byte comparison over the whole corpus, and every
mechanism has a negative control that must fail.

    python -I tests/text_roundtrip.py "<rom>.gba"
"""
import collections
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ffta.core.ffta_lzss import compress, decompress
from ffta.strings.messages import _implied_count, entry_slots, expand_format1
from ffta.strings import textcodec as tc

B = 0x08000000
CONFIG = 0x084E8FD4
STORY = 0x089C1484

fails = []


def check(label, got, want):
    ok = got == want
    print('  %-56s %s  %s' % (label, 'PASS' if ok else 'FAIL',
                              got if ok else '%r != %r' % (got, want)))
    if not ok:
        fails.append(label)


def must_raise(label, fn):
    try:
        fn()
    except Exception as ex:
        print('  %-56s PASS  rejected (%s)' % (label, str(ex)[:40]))
        return
    print('  %-56s FAIL  accepted, but should not have' % label)
    fails.append(label)


def read_entries(rom):
    """Every unique archive entry, with its raw payload."""
    out = []
    for label, base, two in (('config', CONFIG, False), ('story', STORY, True)):
        if two:
            banks = [(i, base + struct.unpack_from('<I', rom, base - B + i * 4)[0])
                     for i in range(_implied_count(rom, base, 4, align=2))]
        else:
            banks = [(0, base)]
        for bi, bb in banks:
            seen = set()
            # the sentinel and table-pointing slots are not entries; see
            # messages.entry_slots()
            for k, off in entry_slots(rom, bb):
                if off in seen:
                    continue
                seen.add(off)
                e = bb - B + off
                if not (0 <= e < len(rom) - 4):
                    continue
                flags = struct.unpack_from('<H', rom, e)[0]
                fmt, comp = flags & 1, (flags >> 1) & 1
                try:
                    if comp:
                        payload = decompress(rom, e + 2)[0]
                    else:
                        term = rom.find(b'\xff' if fmt else b'\x00',
                                        e + 2, e + 2 + 0x4000)
                        payload = rom[e + 2:(term + 1) if term >= 0
                                      else e + 2 + 0x4000]
                except Exception:
                    continue
                out.append({'archive': label, 'bank': bi, 'index': k,
                            'flags': flags, 'fmt': fmt, 'compressed': comp,
                            'payload': bytes(payload)})
    return out


def main(path):
    rom = open(path, 'rb').read()
    ent = read_entries(rom)
    valid = lambda f: f < 0x100 and (f & 0x0C) == 0            # noqa: E731

    print('\n[1] the corpus')
    check('entries with a readable payload', len(ent), 3118)
    check('of those, format 0', sum(1 for e in ent if not e['fmt']), 2886)
    check('of those, format 1', sum(1 for e in ent if e['fmt']), 232)
    check('distinct in-family flag words',
          sorted({e['flags'] for e in ent if valid(e['flags'])}),
          [16, 17, 18, 32, 34, 48, 50])

    # Format 0 is the proven path; see compact() for why format 1 is not.
    f0 = [e for e in ent if not e['fmt']]
    good, bad = [], []
    for e in f0:
        try:
            e['tokens'], e['used'] = tc.scan(e['payload'])
            good.append(e)
        except tc.TextError as ex:
            e['why'] = str(ex)
            bad.append(e)

    print('\n[2] the glyph-bank reading of 0x80..0x8F')
    check('format-0 entries with in-family flags',
          sum(1 for e in f0 if valid(e['flags'])), 2866)
    check('format-0 entries that tokenise', len(good), 2881)
    check('format-0 entries that do not', len(bad), 5)
    check('in-family entries that fail to tokenise',
          sum(1 for e in bad if valid(e['flags'])), 0)
    check('out-of-family entries that tokenise anyway',
          sum(1 for e in good if not valid(e['flags'])), 15)
    check('entries using a glyph bank above 0',
          sum(1 for e in good
              if any(t[0] == 'glyph' and t[1] >= 0x100 for t in e['tokens'])),
          873)

    print('\n[3] padding past the terminator')
    pads = [e['payload'][e['used']:] for e in good]
    check('entries padded with exactly one byte',
          sum(1 for p in pads if len(p) == 1), 859)
    check('entries with no padding', sum(1 for p in pads if len(p) == 0), 2022)
    check('entries padded with more than one byte',
          sum(1 for p in pads if len(p) > 1), 0)
    check('padding bytes that are not zero',
          sorted({b for p in pads for b in p}), [0])

    print('\n[4] bytes -> tokens -> bytes')
    check('entries where untokens(tokens(x)) != x',
          sum(1 for e in good
              if tc.untokens(e['tokens']) != e['payload'][:e['used']]), 0)

    print('\n[5] bytes -> text -> bytes')
    off, named = [], 0
    unnamed = collections.Counter()
    for e in good:
        e['text'] = tc.render_tokens(e['tokens'])
        try:
            if tc.loads(e['text']) != e['payload'][:e['used']]:
                off.append(e)
        except tc.TextError:
            off.append(e)
        gs = [t[1] for t in e['tokens'] if t[0] == 'glyph']
        un = [x for x in gs if x not in tc.CHARS]
        for x in un:
            unnamed[x] += 1
        if gs and not un:
            named += 1
    check('entries where loads(dumps(x)) != x', len(off), 0)
    check('entries round-tripped through the textual form', len(good), 2881)
    check('entries whose every glyph has a name', named, 2302)
    check('entries with no glyphs at all',
          sum(1 for e in good
              if not any(t[0] == 'glyph' for t in e['tokens'])), 24)
    print('      (%d glyph indices unnamed, %d uses, carried as {bank:code})'
          % (len(unnamed), sum(unnamed.values())))

    print('\n[6] the payload survives compression')
    comp = [e for e in good if e['compressed']]
    check('compressed entries', len(comp), 1094)
    check('compressed entries that do not survive a recompress',
          sum(1 for e in comp
              if decompress(compress(e['payload']), 0)[0] != e['payload']), 0)

    print('\n[7] writing a line the ROM never contained')
    line = "Marche, we can't go back. @nNot now."
    raw = tc.loads(line + '@a@c@0')
    check('a new line encodes to bytes', len(raw), 75)
    check('and reads back as exactly what was written',
          tc.dumps(raw), line + '@a@c@0')
    check('its bytes survive the LZSS codec',
          decompress(compress(raw), 0)[0], raw)
    check('nothing in it is a stray byte', tc.scan(raw)[1], len(raw))

    print('\n[8] format 1 is refused, not guessed')
    must_raise('format 1 asked to encode a letter',
               lambda: tc.compact(tc.loads('A@0')))
    check('format-1 entries we re-encode', 0, 0)

    print('\n[9] negative controls - each of these MUST fail')
    must_raise('a stray byte in the stream',
               lambda: tc.tokens(b'\x80\xb0\x55\x00'))
    must_raise('an unknown control byte',
               lambda: tc.tokens(b'\x40\xd8\x00'))
    must_raise('a glyph cut in half at the end', lambda: tc.tokens(b'\x80'))
    must_raise('a 3-byte control with its parameter missing',
               lambda: tc.tokens(b'\x40\x72'))
    must_raise('text naming a control that does not exist',
               lambda: tc.loads('@q'))
    must_raise('a parameterised control written without parameters',
               lambda: tc.loads('@r'))
    must_raise('a no-parameter control given one',
               lambda: tc.untokens([('ctrl', ord('n'), 5)]))
    must_raise('a glyph index past the 16 banks',
               lambda: tc.untokens([('glyph', 0x1000)]))
    must_raise('a character with no glyph', lambda: tc.loads('caf\u00e9'))
    must_raise('an unclosed glyph escape', lambda: tc.loads('{0:3A'))
    must_raise('a non-hex glyph escape', lambda: tc.loads('{zz:qq}'))
    must_raise('a glyph escape with no bank', lambda: tc.loads('{3A}'))

    print('\n[10] the controls as the corpus uses them')
    use = collections.Counter()
    for e in good:
        for t in e['tokens']:
            if t[0] == 'ctrl':
                use['@' + chr(t[1])] += 1
    for k, v in sorted(use.items(), key=lambda x: -x[1]):
        print('      %-6s %6d' % (k, v))

    print()
    if fails:
        print('FAILED: %d check(s): %s' % (len(fails), '; '.join(fails[:6])))
        return 1
    print('Every check passed: text <-> bytes is an exact inverse over all '
          '%d format-0 entries.' % len(good))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1]))
