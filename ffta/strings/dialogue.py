#!/usr/bin/env python3
"""Export every message to an editable file, and put edits back.

    python -m ffta.strings.dialogue dump  <rom> assets/text/dialogue.txt
    python -m ffta.strings.dialogue check <rom> assets/text/dialogue.txt
    python -m ffta.strings.dialogue apply <rom> assets/text/dialogue.txt out.gba
                                      [--no-relocate] [--wipe]

The file is one record per message:

    [story 12:34 flags=30 comp=1]
    Marche, we can't go back. @nNot now.@a@c@0

`[battle E:L ...]` is line L (0..23) of the generic battle at battle entry E
(docs/formats/text.md, "Bank 61").  Empty lines are not dumped; add a header
and a text line to give one words.

`[table N:M]` and `[fixed N:M]` are message M of a bank outside the archives
(textbanks.py).  Such a bank moves by itself when a line no longer fits.

Only format-0 entries are exported, because only those re-encode byte for
byte (see textcodec.compact).  Every other entry - format 1, the table slots
that point into the middle of a message, the 0xFF padding entries - is left
alone and keeps its original bytes, so a dump-and-rebuild with no edits must
reproduce the ROM exactly.  `check` is that test.

Length changes, and how `apply` decides
--------------------------------------
A line that keeps its length can be written where it sits: a glyph is two
bytes whatever it says, so substituting characters one for one moves nothing.
A longer line changes its entry's offset, every later offset in its bank, and
the bank offsets above that - so the whole archive has to be rebuilt somewhere
else and found through its single literal.

`apply` now does both, and picks between them by itself:

* every edit keeps its length and is uncompressed -> written in place, and the
  patch stays a few bytes;
* anything else -> the **story** archive is rebuilt around the new payloads by
  `dlgarc.rebuild()`, dropped in free space by `build.rebuild_dialogue()`, and
  reached through 0x08009A88.  `make_mod.py dlggrow` is that mechanism running
  with the result on screen, and `selftest.py` section [7] checks that going
  through this module produces that exact image.

Once the archive is relocated the original bytes are dead, so **all** story
edits go through the rebuild in that case, not just the ones that grew -
otherwise a same-length edit would be written to a region nothing reads any
more.  `--no-relocate` forces the old behaviour and refuses a length change
instead.

Two things are still refused rather than relocated:

* **The config archive** (0x084E8FD4, 10 option descriptions) may change
  length only if the new text is no longer than the old.  It is reached
  through exactly one literal, 0x080094B8 - measured, one hit in the whole
  ROM - so the same relocation would work; it is simply not boot-tested, and
  a mechanism nobody has run is not something to put behind a default.
* **Format 1** entries, which `textcodec` does not claim to invert.

Compressed entries are *not* refused any more.  1,094 of the 2,892 editable
entries are compressed, and re-compressing all of them gives a stream of
exactly the shipped size in 1,087 cases and one byte longer in 7 - so they
round trip, and through the relocator their size does not have to match
anyway.
"""
import os
import re
import struct
import sys


from ffta.core.memo import of_rom
from ffta.core.ffta_lzss import compress, decompress          # noqa: E402
from ffta.strings.dlgarc import archive_base, bank_offsets       # noqa: E402
from ffta.strings.messages import entry_slots                    # noqa: E402
from ffta.strings import dlgarc                                      # noqa: E402
from ffta.strings import textcodec as tc                              # noqa: E402
from ffta.strings import textbanks                                    # noqa: E402

B = 0x08000000
LINES = 24                  # generic-battle lines per battle entry
EMPTY_TEXT = '@a@c@0'
TEXT_FLAGS = 0x30           # format 0, uncompressed, mode 3
CONFIG = 0x084E8FD4
SENTINEL = 0xFFFF


def archives(rom):
    """(label, base, two_level) for each archive, story read via its literal.

    The story base is **followed, not assumed**: once the archive has been
    relocated, 0x089C1484 holds nothing but 0xFF, and a reader that still
    points there would report an empty archive rather than the edits it was
    supposed to check.  This is the same rule cutscenes.archive_base() uses,
    and it is what lets selftest.py re-read a relocated build the way the
    game reads it.
    """
    return (('config', CONFIG, False), ('story', archive_base(rom), True))
BANKED = ('table', 'fixed')        # textbanks.py
HEAD = re.compile(r'^\[(\w+) (\d+):(\d+) flags=([0-9A-Fa-f]+) comp=([01])\]$')


def _plain(rom, at, fmt):
    """The payload of an uncompressed entry, from offset `at`.  A format 0 one
    does not end at its first NUL: that may be a parameter, as in @%(00)."""
    if not fmt:
        try:
            return rom[at:at + tc.scan(rom[at:at + 0x4000])[1]]
        except tc.TextError:
            pass                                # not a message
    end = rom.find(b'\xff' if fmt else b'\x00', at, at + 0x4000)
    return rom[at:end + 1 if end >= 0 else at + 0x4000]


def entries(rom):
    """Every unique archive entry, with the payload and where it came from."""
    out = []
    for label, base, two in archives(rom):
        if two:
            banks = list(enumerate(base + o
                                   for o in bank_offsets(rom, base)))
        else:
            banks = [(0, base)]
        for bi, bb in banks:
            if two and bi == dlgarc.GENERIC:
                continue            # a directory; its lines are below
            seen = set()
            # entry_slots() drops the 0xFFFF sentinels and the offsets that
            # point inside a bank's own slot table.  Decoding those put 11
            # phantom messages in this dump - slot 9:9 read as
            # 'decision.@a@c@0', the tail of a real message in the next bank -
            # and `make_mod.py text` was writing to one of them.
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
                        payload, used = decompress(rom, e + 2)
                    else:
                        payload = _plain(rom, e + 2, fmt)
                        used = len(payload)
                    out.append({'archive': label, 'bank': bi, 'index': k,
                                'addr': bb + off, 'flags': flags, 'fmt': fmt,
                                'compressed': comp, 'payload': bytes(payload),
                                'stored': used})
                except Exception:
                    continue
    return out + generic_entries(rom) + textbanks.entries(rom)


def generic_entries(rom):
    """The generic battles' lines: bank is the battle entry, index the line."""
    out = []
    for sub, base in enumerate(dlgarc.generic_banks(rom)):
        for slot, off in entry_slots(rom, base):
            e = base - B + off
            flags = struct.unpack_from('<H', rom, e)[0]
            fmt, comp = flags & 1, (flags >> 1) & 1
            if comp:
                payload, used = decompress(rom, e + 2)
            else:
                payload = _plain(rom, e + 2, fmt)
                used = len(payload)
            out.append({'archive': 'battle', 'bank': sub * 10 + slot // LINES + 1,
                        'index': slot % LINES, 'slot': (dlgarc.GENERIC, sub, slot),
                        'addr': base + off, 'flags': flags, 'fmt': fmt,
                        'compressed': comp, 'payload': bytes(payload),
                        'stored': used})
    return out


@of_rom
def editable(rom):
    """The entries dialogue.py is willing to rewrite, with their text."""
    out = []
    for e in entries(rom):
        if e['fmt']:
            # format 1 is not re-encoded, but an empty battle line may be
            # replaced by a format-0 one
            if (e['archive'] == 'battle'
                    and e['payload'] == b'\x8d\x8a\xff'):
                out.append(dict(e, empty=True, flags=TEXT_FLAGS, fmt=0,
                                used=0, text=EMPTY_TEXT))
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
    recs = [e for e in editable(rom) if not e.get('empty')]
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


def entry_bytes(e, text):
    """One archive entry's bytes for `text`: the flags word, then the payload.

    This is the unit `dlgarc.rebuild()` takes, and it is why a compressed
    entry is now editable: the payload is re-compressed here, and the result
    does not have to fit the stream it replaces.  The compressor is checked
    against its own decompressor on the spot - a stream that does not decode
    back to the text we meant is a bug worth raising at the point it is made,
    not a corrupt message to find on screen later.
    """
    raw = tc.loads(text)
    if not e['compressed']:
        return struct.pack('<H', e['flags']) + raw, len(raw)
    body = compress(raw)
    back, used = decompress(body, 0)
    if used != len(body) or bytes(back)[:len(raw)] != raw:
        raise ValueError('re-compressing %s %d:%d does not decode back to the '
                         'text it was made from'
                         % (e['archive'], e['bank'], e['index']))
    return struct.pack('<H', e['flags']) + body, len(body)


def story_extents(rom):
    """{(bank_slot, entry_slot): bytes the entry occupies now}.

    The entry's *extent*, not its payload: an entry runs to the next one, so
    this is what a replacement has to be measured against if the predicted
    growth is to equal the archive's actual growth.  The two came apart the
    first time this was written, because `used` counts decoded text bytes and
    a compressed entry stores far fewer of them.
    """
    base = archive_base(rom)
    top = bank_offsets(rom, base)
    blocks = dict(dlgarc.banks(rom, base))
    out = {}
    for bslot, off in enumerate(top):
        sl, ent = dlgarc.entries(blocks[off])
        for k, sv in enumerate(sl):
            if sv in ent:
                out[(bslot, k)] = len(ent[sv])
    return out


def generic_extents(rom):
    """{(61, sub, slot): bytes the line occupies now}."""
    base = archive_base(rom)
    top = bank_offsets(rom, base)
    block = dict(dlgarc.banks(rom, base))[top[dlgarc.GENERIC]]
    starts = [a - base - top[dlgarc.GENERIC] for a in dlgarc.generic_banks(rom)]
    out = {}
    for sub, (lo, hi) in enumerate(zip(starts, starts[1:] + [len(block)])):
        sl, ent = dlgarc.entries(block[lo:hi])
        for k, sv in enumerate(sl):
            if sv in ent:
                out[(dlgarc.GENERIC, sub, k)] = len(ent[sv])
    return out


def slot_count(rom, bank):
    """How many messages story bank `bank` numbers; a new one takes the next
    number.  None for a number that is no story bank."""
    base = archive_base(rom)
    tops = dlgarc.bank_offsets(rom, base)
    if not 0 <= bank < len(tops) or bank == dlgarc.GENERIC:
        return None
    return struct.unpack_from('<H', rom, base - 0x08000000 + tops[bank])[0] // 2


def added(rom, want):
    """The keys of `want` that are new messages of a story bank.  A message
    opcode names at most 0xF0 of them."""
    out, counts = [], {}
    for key in sorted(want):
        if key[0] == 'story':
            if key[1] not in counts:
                counts[key[1]] = slot_count(rom, key[1])
            count = counts[key[1]]
            if count is not None and count <= key[2] < 0xF0:
                out.append(key)
    return out


def plan(rom, path, relocate='auto'):
    """What `apply` would do, without doing it.

    Returns a report with `inplace` (entry, payload bytes), `arc`
    ({(bank_slot, entry_slot): entry bytes} for the relocator), `refused`
    ((key, reason)), and the byte counts.  `relocate` is 'auto', 'always' or
    'never'.
    """
    if relocate not in ('auto', 'always', 'never'):
        raise ValueError("relocate must be 'auto', 'always' or 'never'")
    want = load(path)
    rep = {'inplace': [], 'arc': {}, 'refused': [], 'skipped': 0,
           'edited': 0, 'payload_grew': 0, 'relocate': False,
           'compressed': 0, 'banks': {}}
    banked = []                     # (entry, entry bytes, fits in place)
    extent = story_extents(rom)
    generic = generic_extents(rom)
    base = archive_base(rom)
    alias = bank_offsets(rom, base)
    story, delta = [], {}           # (entry, entry bytes, fits in place)
    for e in editable(rom):
        key = (e['archive'], e['bank'], e['index'])
        if key not in want:
            rep['skipped'] += 1
            continue
        if want[key] == e['text']:
            continue
        rep['edited'] += 1
        new, stored = entry_bytes(e, want[key])
        fits = not e['compressed'] and stored == e['used']
        relocatable = e['archive'] in ('story', 'battle')
        if e['compressed']:
            rep['compressed'] += 1
        if e['archive'] in BANKED:
            banked.append((e, new, fits))
            continue
        if not relocatable:
            # single-level archive, no relocation path that has been run
            if not fits:
                rep['refused'].append(
                    (key, 'the %s archive is not relocated, and this edit '
                     'needs %d stored byte(s) where the entry holds %d'
                     % (e['archive'], stored, e['used'])))
            else:
                rep['inplace'].append((e, new[2:]))
            continue
        story.append((e, new, fits))
        # keyed by the *distinct* bank, so two slots aliasing one block and
        # carrying the same edit are one change, not two
        if e['archive'] == 'battle':
            delta[e['slot']] = len(new) - generic[e['slot']]
        else:
            delta[(alias[e['bank']], e['index'])] = (
                len(new) - extent[(e['bank'], e['index'])])
    new_keys = added(rom, want)
    for key in new_keys:
        e = {'archive': 'story', 'bank': key[1], 'index': key[2],
             'flags': TEXT_FLAGS, 'compressed': 0, 'used': 0}
        new, _ = entry_bytes(e, want[key])
        rep['edited'] += 1
        story.append((e, new, False))
        delta[(alias[key[1]], key[2])] = len(new)
    # a bank moves on its own: only the ones that must, unless told otherwise
    moving = {(e['archive'], e['bank']) for e, _, fits in banked
              if relocate == 'always' or (relocate == 'auto' and not fits)}
    for e, new, fits in banked:
        if (e['archive'], e['bank']) in moving:
            rep['banks'].setdefault((e['archive'], e['bank']),
                                    {})[e['index']] = new
        elif fits:
            rep['inplace'].append((e, new[2:]))
        else:
            rep['refused'].append(
                ((e['archive'], e['bank'], e['index']),
                 'needs %d stored byte(s) where the entry holds %d, and '
                 'relocation is off' % (len(new) - 2, e['used'])))
    move = relocate == 'always' or (relocate == 'auto'
                                    and any(not f for _, _, f in story))
    for e, new, fits in story:
        if move:
            rep['arc'][e.get('slot', (e['bank'], e['index']))] = new
        elif fits:
            rep['inplace'].append((e, new[2:]))
        else:
            rep['refused'].append(
                ((e['archive'], e['bank'], e['index']),
                 'needs %d stored byte(s) where the entry holds %d, and '
                 'relocation is off' % (len(new) - 2, e['used'])))
    known = {(e['archive'], e['bank'], e['index']) for e in editable(rom)}
    rep['refused'] += [(key, 'there is no such editable message')
                       for key in sorted(set(want) - known - set(new_keys))]
    rep['relocate'] = bool(rep['arc'])
    if move:
        rep['payload_grew'] = sum(delta.values())
    return rep


def apply(rom, path, relocate='auto', wipe=False, builder=None):
    """Write the edited text back.  Returns (image, report).

    In place where every edit keeps its length, and otherwise by rebuilding
    the story archive somewhere else - see the module docstring.  `wipe`
    fills the original archive with 0xFF, which is a control for proving the
    relocation is the live copy, not housekeeping.
    """
    from ffta.core.build import RomBuilder
    b = builder or RomBuilder(rom)
    rep = plan(rom, path, relocate)
    for e, payload in rep['inplace']:
        b.write(e['addr'] + 2, payload)
    if rep['arc']:
        at, arc = b.rebuild_dialogue(rep['arc'], wipe=wipe)
        rep['base'], rep['archive'] = at, arc
    for (archive, number), edits in sorted(rep['banks'].items()):
        textbanks.relocate(b, archive, number, edits)
    rep['changed'] = (len(rep['inplace']) + len(rep['arc'])
                      + sum(map(len, rep['banks'].values())))
    return b.result(), rep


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
    if cmd == 'apply':
        rest = [a for a in argv[3:] if not a.startswith('--')]
        flags = {a for a in argv[3:] if a.startswith('--')}
        bad = flags - {'--no-relocate', '--wipe', '--always-relocate'}
        if bad:
            raise SystemExit('unknown flag(s) %s' % ', '.join(sorted(bad)))
        if not rest:
            raise SystemExit('apply needs an output path')
        mode = ('never' if '--no-relocate' in flags else
                'always' if '--always-relocate' in flags else 'auto')
        img, rep = apply(rom, argv[2], relocate=mode,
                         wipe='--wipe' in flags)
        for key, why in rep['refused'][:10]:
            print('refused %s %d:%d - %s' % (key[0], key[1], key[2], why))
        if rep['refused']:
            print('%d edit(s) refused; see the module docstring for what is '
                  'relocatable and what is not.' % len(rep['refused']))
        print('%d message(s) edited (%d compressed), %d written in place, '
              '%d through the archive'
              % (rep['edited'], rep['compressed'], len(rep['inplace']),
                 len(rep['arc'])))
        for (archive, number), edits in sorted(rep['banks'].items()):
            print('bank %s %d moved to free space with %d edit(s)'
                  % (archive, number, len(edits)))
        if rep['relocate']:
            a = rep['archive']
            print('story archive rebuilt at 0x%08X, %d bytes (%+d), literal '
                  '0x08009A88 repointed; %d of %d bank(s) taken apart, the '
                  'rest copied verbatim'
                  % (rep['base'], a['size'], a['grew'], len(a['rebuilt']),
                     a['banks']))
            # A bound, not an equality, and the difference is alignment:
            # entries are packed to 2-byte boundaries, so each rebuilt entry
            # can take or give back one padding byte and so can its bank.
            # The point of checking at all is that an edit landing in the
            # wrong slot is out by tens or hundreds of bytes, not by one.
            slack = a['grew'] - rep['payload_grew']
            if abs(slack) > len(rep['arc']) + 1:
                raise SystemExit(
                    'the archive grew %d bytes, the edits account for %d, and '
                    'alignment explains at most %d of the %d-byte difference '
                    '- stop here'
                    % (a['grew'], rep['payload_grew'], len(rep['arc']) + 1,
                       slack))
            print('the edits account for %+d byte(s) of that; %+d is 2-byte '
                  'alignment' % (rep['payload_grew'], slack))
        diff = sum(1 for x, y in zip(rom, img) if x != y)
        print('%d byte(s) differ from the source' % diff)
        if rep['changed']:
            with open(rest[0], 'wb') as fh:
                fh.write(img)
            print('wrote %s' % rest[0])
        return 1 if rep['refused'] else 0
    raise SystemExit('unknown command %r' % cmd)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
