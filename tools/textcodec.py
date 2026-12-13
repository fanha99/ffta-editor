#!/usr/bin/env python3
"""FFTA text codec: the inverse of the reader in messages.py.

read_bank() turns an archive entry into readable text and throws away the
detail; to author a new campaign we need the other direction, byte for byte.
This module is that direction, plus a lossless textual form to edit in.

The expanded (format 0) stream, as the renderer func_0801407C consumes it:

    0x8N <code>        one glyph, index (N << 8) | code - sixteen banks
    0x40 <ctrl> ...    a control, 2, 3 or 4 bytes wide (see WIDTH)
    0x00               end of entry

The glyph banks are the correction that made this work.  messages.py knew
0x80 and 0x81 and treated 0x82..0x8F as stray bytes; walking the corpus that
way desynchronises and misreads letters as controls.  Reading all of 0x80..0x8F
as <bank><code> pairs takes the corpus from 71.90% to 100% of well-formed
entries.  378 distinct glyphs are in use, spread over banks 0..12.

Control widths are not guesswork: expand_format1() in messages.py emits each
control from the ROM's own format-1 table, so what it emits fixes the width.
NO_PARAM -> 2 bytes, ONE_PARAM -> 3, and 0x83/0x84 -> 4 (an @f with a fixed
L/R discriminator then a parameter).

The textual form
----------------
Spaces are written as spaces, not as @s - a space has exactly one encoding
(0x40 0x73), so this stays reversible and the text stays readable.  Everything
else is explicit:

    @n @c @a @p @b @k @u @w @x @y      controls with no parameter
    @r(0A) @%(01) @<(04) @>(02) ...    controls with one parameter
    @f(L,07)                           the two-part control
    @@                                 a literal '@'
    {5:1F}                             glyph 0x51F, bank 5 code 0x1F
    {0:3A}                             a bank-0 glyph we cannot yet name
    @0                                 the 0x00 terminator

Most glyphs now have a character, because the font itself was rendered and
read (tools/font.py).  Bank 0 turns out to be a Japanese font with Latin added:
hiragana, katakana, punctuation, digits, then A-Z and a-z.  Kanji start at
0x123.  Anything still unnamed appears as a {bank:code} escape, which is ugly
but lossless, so a message can be carried through the file and back without
understanding every glyph in it.
"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from text import char as glyph_char                      # noqa: E402
from messages import CONTROL, TWO_PART, expand_format1    # noqa: E402

# control byte -> width of the whole control, in bytes
WIDTH = {}
for _c in b'abcknpsuwxy':
    WIDTH[_c] = 2
for _c in b'%gltr<>!':
    WIDTH[_c] = 3
WIDTH[ord('f')] = 4

NO_PARAM = {c for c, w in WIDTH.items() if w == 2}
ONE_PARAM = {c for c, w in WIDTH.items() if w == 3}

# format-1 byte <- the control it expands to.  CONTROL maps the other way.
FMT1_NO_PARAM = {v: k for k, v in CONTROL.items() if k not in TWO_PART
                 and v in NO_PARAM}
FMT1_ONE_PARAM = {v: k for k, v in CONTROL.items() if k not in TWO_PART
                  and v in ONE_PARAM}
# @f carries its discriminator in the opcode: 0x83 -> 'L', 0x84 -> 'R'
FMT1_TWO_PART = {d: k for k, d in TWO_PART.items()}

SPACE = 0x73          # @s
TERMINATOR = 0x00


class TextError(ValueError):
    """The stream or the text does not fit the format."""


# --------------------------------------------------------------- tokenise

def tokens(buf):
    """Expanded bytes -> a list of tokens, losslessly.

    ('glyph', index) | ('ctrl', byte, params...) | ('end',)
    Raises TextError on anything the format cannot explain, so a caller can
    tell a real message from a table slot pointing into the middle of one.
    """
    out = []
    i, n = 0, len(buf)
    while i < n:
        b = buf[i]
        if b == TERMINATOR:
            out.append(('end',))
            return out
        if 0x80 <= b <= 0x8F:
            if i + 1 >= n:
                raise TextError('glyph truncated at %d' % i)
            out.append(('glyph', ((b & 0x0F) << 8) | buf[i + 1]))
            i += 2
        elif b == 0x40:
            if i + 1 >= n:
                raise TextError('control truncated at %d' % i)
            c = buf[i + 1]
            w = WIDTH.get(c)
            if w is None:
                raise TextError('unknown control 0x%02X at %d' % (c, i))
            if i + w > n:
                raise TextError('control 0x%02X runs past the end' % c)
            out.append(('ctrl', c) + tuple(buf[i + 2:i + w]))
            i += w
        else:
            raise TextError('stray byte 0x%02X at %d' % (b, i))
    return out


def scan(buf):
    """Tokens plus the number of bytes the message occupies.

    An entry decompressed from LZSS can carry padding past its terminator -
    859 entries in the ROM carry exactly one zero byte - so the message is
    buf[:consumed] and the rest is not ours to reproduce.
    """
    toks = tokens(buf)
    return toks, len(untokens(toks))


def padding(buf):
    """The bytes after the message's terminator."""
    return buf[scan(buf)[1]:]


def untokens(toks):
    """Tokens -> expanded bytes."""
    out = bytearray()
    for t in toks:
        if t[0] == 'end':
            out.append(TERMINATOR)
        elif t[0] == 'glyph':
            idx = t[1]
            if not 0 <= idx <= 0xFFF:
                raise TextError('glyph index 0x%X out of range' % idx)
            out += bytes((0x80 | (idx >> 8), idx & 0xFF))
        elif t[0] == 'ctrl':
            c = t[1]
            w = WIDTH.get(c)
            if w is None:
                raise TextError('unknown control 0x%02X' % c)
            if len(t) != w:
                raise TextError('control @%s takes %d parameter(s), got %d'
                                % (chr(c), w - 2, len(t) - 2))
            out += bytes((0x40, c)) + bytes(t[2:])
        else:
            raise TextError('unknown token %r' % (t,))
    return bytes(out)


# ------------------------------------------------------------ textual form

#: glyph index -> character, read off the font itself (tools/font.py).
#:
#: The font settled what context could only guess, and overturned one guess.
#: `text.char` maps 0x30..0x39 to the digits '0'..'9' - a frequency-analysis
#: result that happened to look like ASCII. Rendering those ten glyphs shows
#: hiragana (pa hi bi pi fu bu pu he be pe), and `func_080142DC` builds numbers
#: out of glyphs 0x118..0x121 instead. 52 glyphs of dialogue were decoding as
#: digits that are nothing of the kind, so that mapping is dropped here.
#:
#: Bank 0 is a Japanese font with Latin bolted on: 81 hiragana at 0x00..0x50,
#: the same 81 katakana at 0x51..0xA1 (both in JIS order, minus the archaic
#: wi and we), punctuation, the digits at 0xA6..0xAF, then A-Z and a-z where
#: text.char already had them. Kanji begin at 0x123 and run to the end.
HIRAGANA = 'ぁあぃいぅうぇえぉおかがきぎくぐけげこごさざしじすずせぜそぞただちぢっつづてでとどなにぬねのはばぱひびぴふぶぷへべぺほぼぽまみむめもゃやゅゆょよらりるれろゎわをん'
KATAKANA = 'ァアィイゥウェエォオカガキギクグケゲコゴサザシジスズセゼソゾタダチヂッツヅテデトドナニヌネノハバパヒビピフブプヘベペホボポマミムメモャヤュユョヨラリルレロヮワヲン'

#: read off the rendered sheets; the ordering was predicted first and then
#: checked at 0x3D, 0x47, 0x50, 0x51, 0x5B, 0x98 and 0xA1, which all agree
FONT = {}
for _i, _c in enumerate(HIRAGANA):
    FONT[_i] = _c
for _i, _c in enumerate(KATAKANA):
    FONT[0x51 + _i] = _c
FONT.update({
    0x0A2: '\u30f4',   # vu - a katakana, width 11 like the rest of them
    0x0A3: '\u3001',   # ideographic comma, distinct from 0xEC
    0x0A4: '\u3002',   # ideographic full stop, distinct from 0xE4
    0x0A5: '\u30fc',   # long vowel mark
    0x0E5: '\u300c',   # opening corner bracket
    0x0E6: '\u300d',   # closing corner bracket
    0x0E9: '\u2026',   # three dots on the baseline
    0x0EE: ':',        # NOT an ellipsis: "let me explain:" / "I ask again:"
    0x0F1: '/',        # "Turn attack name display ... ON/OFF."
    0x0F6: '"',        # always paired: "little girls" who can kick
    0x0F7: '(',        # "...never mind. (Ritz and ...)"
    0x0F8: ')',        # "...this is over?)"
    0x0FB: '[',
    0x0FC: ']',
    0x109: '*',        # always paired: No problem! *hick* I feel great!
    0x0ED: '\u30fb',   # centre dot: SENTO . IVARIISU  (Saint Ivalice)
    0x0F2: '\uff5e',   # wave dash, width 11: hidoi kupo ~~~ !!
})
#: kanji, read off the rendered sheet.  Only the ones whose shape is
#: unambiguous at 16x16; two more in the top twelve by use are left as escapes
#: because 618 and 628 could each be one of a couple of characters and a wrong
#: guess buys nothing.  They appear only in Japanese text that survived in the
#: US cartridge - development cut labels and untranslated lines - so none of
#: this is needed to write an English campaign; it just makes the dump legible.
FONT.update({
    0x9F2: '\u756a',   # ban   - KATTO BANGOU 001, "cut number 001"
    0x512: '\u53f7',   # gou
    0x1AA: '\u524d',   # mae
    0x670: '\u52dd',   # shou  - with 0xBAD below: shouri, victory
    0xBAD: '\u5229',   # ri
    0x667: '\u52a9',   # jo
    0x16F: '\u6570',   # suu
    0x2D0: '\u89e3',   # kai   - with 0xABD below: kaihou, liberation
    0xABD: '\u653e',   # hou
    0x1D3: '\u4f8d',   # samurai, a job class
})
for _i in range(10):
    FONT[0x0A6 + _i] = chr(ord('0') + _i)

CHARS = {}
for _i in range(0x100):
    _ch = glyph_char(_i)
    if not _ch.startswith('{') and not 0x30 <= _i <= 0x39:
        CHARS[_i] = _ch
CHARS.update(FONT)
CODES = {v: k for k, v in CHARS.items()}
assert len(CODES) == len(CHARS), 'two glyph codes claim the same character'
assert not (set(CHARS.values()) & set('@{}')), 'a glyph collides with an escape'


def dumps(buf):
    """Expanded bytes -> the editable textual form."""
    return render_tokens(tokens(buf))


def render_tokens(toks):
    out = []
    for t in toks:
        if t[0] == 'end':
            out.append('@0')
        elif t[0] == 'glyph':
            idx = t[1]
            ch = CHARS.get(idx)
            out.append(('@@' if ch == '@' else ch) if ch
                       else '{%X:%02X}' % (idx >> 8, idx & 0xFF))
        elif t[0] == 'ctrl':
            c, ps = t[1], t[2:]
            if c == SPACE:
                out.append(' ')
            elif c == ord('f'):
                out.append('@f(%s,%02X)' % (chr(ps[0]), ps[1]))
            elif ps:
                out.append('@%s(%s)' % (chr(c), ','.join('%02X' % p for p in ps)))
            else:
                out.append('@' + chr(c))
    return ''.join(out)


def loads(s):
    """The editable textual form -> expanded bytes."""
    return untokens(parse(s))


def parse(s):
    toks = []
    i, n = 0, len(s)
    while i < n:
        ch = s[i]
        if ch == '{':
            j = s.find('}', i)
            if j < 0:
                raise TextError('unclosed { at %d' % i)
            body = s[i + 1:j]
            if ':' not in body:
                raise TextError('glyph escape %r needs bank:code' % body)
            bank, code = body.split(':', 1)
            try:
                idx = (int(bank, 16) << 8) | int(code, 16)
            except ValueError:
                raise TextError('glyph escape %r is not hex' % body)
            toks.append(('glyph', idx))
            i = j + 1
        elif ch == '@':
            if i + 1 >= n:
                raise TextError('trailing @ at %d' % i)
            k = s[i + 1]
            if k == '@':
                toks.append(('glyph', CODES['@']))
                i += 2
                continue
            if k == '0':
                toks.append(('end',))
                i += 2
                continue
            c = ord(k)
            w = WIDTH.get(c)
            if w is None:
                raise TextError('unknown control @%s at %d' % (k, i))
            i += 2
            if w == 2:
                toks.append(('ctrl', c))
                continue
            if i >= n or s[i] != '(':
                raise TextError('control @%s needs (parameters) at %d' % (k, i))
            j = s.find(')', i)
            if j < 0:
                raise TextError('unclosed ( at %d' % i)
            parts = s[i + 1:j].split(',')
            if len(parts) != w - 2:
                raise TextError('@%s takes %d parameter(s), got %d'
                                % (k, w - 2, len(parts)))
            vals = []
            for p in parts:
                p = p.strip()
                vals.append(ord(p) if len(p) == 1 and p.isalpha()
                            else int(p, 16))
            toks.append(('ctrl', c) + tuple(vals))
            i = j + 1
        elif ch == ' ':
            toks.append(('ctrl', SPACE))
            i += 1
        else:
            if ch not in CODES:
                raise TextError('no glyph for %r at %d; write it as {0:xx}'
                                % (ch, i))
            toks.append(('glyph', CODES[ch]))
            i += 1
    return toks


# ---------------------------------------------------------- format 1 back

def expand(payload):
    """Format-1 bytes -> expanded bytes, terminator included.

    expand_format1() mirrors func_08013F20 but stops at the 0xFF terminator
    without emitting the 0x00 that the format-0 renderer needs, so it is not
    on its own an inverse of compact().  Restoring that byte here makes the
    pair exact and leaves the reader in messages.py untouched.
    """
    out = expand_format1(payload)
    if payload.endswith(b'\xff'):
        out += b'\x00'
    return out


def compact(buf):
    """Expanded bytes -> format-1 bytes.

    Format 1 is NOT a supported output.  func_08013F20, as messages.py models
    it, turns a format-1 byte below 0x80 into glyph code <b> itself - but
    bank-0 letters live at 0xB0..0xE3, so under that reading format 1 cannot
    express a single letter.  Either the reader's character case is wrong or
    format 1 carries no prose; 226 in-family entries use it and we have not
    settled which.  So this refuses any glyph it cannot prove, rather than
    emitting bytes that merely look plausible.  New dialogue is written as
    format 0, which is proven byte for byte; untouched format-1 entries keep
    their original bytes.
    """
    out = bytearray()
    for t in tokens(buf):
        if t[0] == 'end':
            out.append(0xFF)
        elif t[0] == 'glyph':
            if t[1] >= 0x80:
                raise TextError('format 1 cannot encode glyph 0x%03X: '
                                'func_08013F20 only takes codes below 0x80'
                                % t[1])
            out.append(t[1])
        else:
            c, ps = t[1], t[2:]
            if c == ord('f'):
                op = FMT1_TWO_PART.get(ps[0])
                if op is None:
                    raise TextError('@f discriminator %r is not L or R'
                                    % chr(ps[0]))
                out += bytes((op, ps[1]))
            elif c in FMT1_NO_PARAM:
                out.append(FMT1_NO_PARAM[c])
            elif c in FMT1_ONE_PARAM:
                out += bytes((FMT1_ONE_PARAM[c], ps[0]))
            else:
                raise TextError('control @%s has no format-1 opcode' % chr(c))
    return bytes(out)
