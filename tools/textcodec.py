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

Only 68 of the 210 bank-0 glyphs in use come with names from text.char, plus
four more read off their context (see INFERRED); the rest appear as {bank:code}
escapes.  That is ugly but lossless: naming the remainder means rendering the
font and reading the characters off it, which is a separate job and does not
block writing dialogue.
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

#: glyph index -> character.  text.char names the letters, digits and six
#: punctuation marks; the rest below were read off their context in otherwise
#: fully readable messages, which is weaker evidence than rendering the font
#: and is marked as such.  Getting one wrong costs nothing but a wrong-looking
#: character in the dump - the escape it replaces was already lossless, and
#: the round-trip test still has to pass either way.
CHARS = {}
for _i in range(0x100):
    _ch = glyph_char(_i)
    if not _ch.startswith('{'):
        CHARS[_i] = _ch

#: inferred from context, with the message that shows it
INFERRED = {
    0x0F6: '"',    # paired, 132 uses:  I know some "little girls" who can kick
    0x0F1: '/',    # 3 uses:            Turn attack name display ... ON/OFF.
    0x0EE: '\u2026',   # 3 uses:            I ask again...  /  let me explain...
    0x109: '*',    # paired, 14 uses:   No problem! *hick* I feel great!
}
CHARS.update(INFERRED)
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
