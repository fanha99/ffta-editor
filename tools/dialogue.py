#!/usr/bin/env python3
"""Export every message to an editable file, and put edits back.

    python -I tools/dialogue.py dump  <rom> assets/text/dialogue.txt
    python -I tools/dialogue.py check <rom> assets/text/dialogue.txt

The file is one record per message:

    [story 12:34 flags=30 comp=1]
    Marche, we can't go back. @nNot now.@a@c@0

Only format-0 entries are exported, because only those re-encode byte for
byte (see textcodec.compact).  Every other entry - format 1, the table slots
that point into the middle of a message, the 0xFF padding entries - is left
alone and keeps its original bytes, so a dump-and-rebuild with no edits must
reproduce the ROM exactly.  `check` is that test.
"""
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ffta_lzss import compress, decompress          # noqa: E402
from messages import _implied_count                 # noqa: E402
import textcodec as tc                              # noqa: E402

B = 0x08000000
ARCHIVES = (('config', 0x084E8FD4, False), ('story', 0x089C1484, True))
HEAD = re.compile(r'^\[(\w+) (\d+):(\d+) flags=([0-9A-Fa-f]+) comp=([01])\]$')


def entries(rom):
    """Every unique archive entry, with the payload and where it came from."""
    out = []
    for label, base, two in ARCHIVES:
        if two:
            banks = [(i, base + struct.unpack_from('<I', rom, base - B + i * 4)[0])
                     for i in range(_implied_count(rom, base, 4))]
        else:
            banks = [(0, base)]
        for bi, bb in banks:
            first = struct.unpack_from('<H', rom, bb - B)[0]
            seen = set()
            for k in range(first // 2):
                off = struct.unpack_from('<H', rom, bb - B + k * 2)[0]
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
                        payload, used = decompress(rom, e + 2)
                    else:
                        term = rom.find(b'\xff' if fmt else b'\x00',
                                        e + 2, e + 2 + 0x4000)
                        payload = rom[e + 2:(term + 1) if term >= 0
                                      else e + 2 + 0x4000]
                        used = len(payload)
                    out.append({'archive': label, 'bank': bi, 'index': k,
                                'addr': bb + off, 'flags': flags, 'fmt': fmt,
                                'compressed': comp, 'payload': bytes(payload),
                                'stored': used})
                except Exception:
                    continue
    return out


def editable(rom):
    """The entries dialogue.py is willing to rewrite, with their text."""
    out = []
    for e in entries(rom):
        if e['fmt']:
            continue
        try:
            toks, used = tc.scan(e['payload'])
        except tc.TextError:
            continue
        e['tokens'] = toks
        e['used'] = used
        e['text'] = tc.render_tokens(toks)
        out.append(e)
    return out


def dump(rom, path):
    recs = editable(rom)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('# FFTA dialogue, %d editable messages.\n'
                '# Edit the text lines only; keep every header line as it is.\n'
                '# Controls: @n newline, @p page, @a@c end, @0 terminator,\n'
                '# @r(NN) a substituted name, {B:CC} a glyph with no name yet.\n\n'
                % len(recs))
        for e in recs:
            f.write('[%s %d:%d flags=%02X comp=%d]\n%s\n\n'
                    % (e['archive'], e['bank'], e['index'], e['flags'],
                       e['compressed'], e['text']))
    return recs


def load(path):
    """Read the dump back: (archive, bank, index) -> text."""
    out, key = {}, None
    for n, line in enumerate(open(path, encoding='utf-8'), 1):
        line = line.rstrip('\n')
        if not line or line.startswith('#'):
            continue
        m = HEAD.match(line)
        if m:
            key = (m.group(1), int(m.group(2)), int(m.group(3)))
            if key in out:
                raise SystemExit('line %d: %s appears twice' % (n, key))
            out[key] = None
            continue
        if key is None:
            raise SystemExit('line %d: text before any header' % n)
        if out[key] is not None:
            raise SystemExit('line %d: two text lines under one header' % n)
        out[key] = line
    missing = [k for k, v in out.items() if v is None]
    if missing:
        raise SystemExit('%d header(s) with no text, first %s'
                         % (len(missing), missing[0]))
    return out


def encode(text, compressed):
    """Text -> the bytes that go in the archive, after the flags word."""
    raw = tc.loads(text)
    return compress(raw) if compressed else raw


def main(argv):
    if len(argv) < 3:
        raise SystemExit(__doc__)
    cmd, rompath = argv[0], argv[1]
    rom = open(rompath, 'rb').read()
    if cmd == 'dump':
        recs = dump(rom, argv[2])
        named = sum(1 for e in recs
                    if any(t[0] == 'glyph' for t in e['tokens'])
                    and all(t[1] in tc.CHARS
                            for t in e['tokens'] if t[0] == 'glyph'))
        print('%d messages -> %s' % (len(recs), argv[2]))
        print('%d of them use only glyphs we can name' % named)
        return 0
    if cmd == 'check':
        recs = dump(rom, argv[2])
        back = load(argv[2])
        bad = [e for e in recs
               if back[(e['archive'], e['bank'], e['index'])] != e['text']]
        print('messages dumped and re-read: %d' % len(recs))
        print('text that did not survive the file: %d' % len(bad))
        wrong = []
        for e in recs:
            got = encode(e['text'], 0)
            if got != e['payload'][:e['used']]:
                wrong.append(e)
        print('messages that do not re-encode to their own bytes: %d'
              % len(wrong))
        for e in wrong[:5]:
            print('   %s %d:%d' % (e['archive'], e['bank'], e['index']))
        return 1 if (bad or wrong) else 0
    raise SystemExit('unknown command %r' % cmd)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
