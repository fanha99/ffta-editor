#!/usr/bin/env python3
"""Cutscene scripts out to text and back, byte for byte.

This is to the script archive what dialogue.py is to the message archive: the
readable form is authored, not just inspected, and `assemble(disassemble(x))`
is required to return `x` exactly for every extent in the archive.

Four rules keep it honest.

**Lengths come from the ROM, never from here.**  cutscenes.opcode_lengths()
reads the dispatch table at 0x083A7EE4, whose entries are a packed
{u16 length, handler} - see docs/formats/scripts.md.  OPERANDS below only *names* the
fields; check_spec() refuses to load if any named layout disagrees with the
width the ROM gives, so a wrong guess here is a startup error rather than a
silent corruption.

**An extent is not a script.**  A script does not end at its first 0x02, and
41% of this archive lies past those terminators (cutscenes.raw_scripts()).  So
the unit of work is the whole extent, sliced by pointer, and the walk continues
through `end` to whatever follows - usually another sub-script that a 0x01 or
0x00 jumps into.

**Every opcode has a name.**  Some say only what the handler calls, where
what it is for is not known (docs/formats/scripts.md marks them).  `op_XX` with hex
operands is still accepted, and a byte that cannot begin any instruction
becomes `.byte`.  Every byte is therefore accounted for,
and the round trip is exact over the whole archive, padding and the table
bytes of the empty slots included.

**Jumps are written as labels.**  Sixteen opcodes take, as their last two
bytes, a signed distance from the end of the instruction (RELATIVE below).
dumps() writes that operand as `@name` and puts a line `@name:` in front of the
instruction it lands on; loads() computes the distance again.  So instructions
can be added or removed anywhere and every jump follows.  A line added
*before* a `@name:` line is skipped by jumps to it; one added *after* it runs.

**A length change relocates.**  `apply` rebuilds the whole archive somewhere
else and repoints 0x081223C0, the one literal that finds it - the mechanism
`make_mod.py scriptgrow0` boot-tests, and `selftest.py` section [7] checks that
going through this module produces that exact image.  Group bases are kept on
4-byte boundaries, because the game reads their tables with a 32-bit load.

A jump may still be written as a number (documents dumped before labels are).
Nothing follows a number when bytes move, so for an extent that has one,
`growth_risk()` allows only appending and prepending, unless `force`.

Measured: all 4,926 targets in the shipped archive land on an instruction in
their own extent.
"""
import argparse
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cutscenes as cs                                       # noqa: E402

B = 0x08000000


class AsmError(Exception):
    """The text does not describe bytes this module can produce."""


# opcode -> (mnemonic, field types).  Field widths must add up to length - 1;
# check_spec() enforces that against the ROM.  What each one does, and how well
# that is known, is the table in docs/formats/scripts.md, "The 114 opcodes".
OPERANDS = {
    0x00: ('spawn_as', ('u8', 'i16')),
    0x01: ('spawn', ('i16',)),
    0x02: ('end', ()),
    0x03: ('wait_kind', ('u8',)),
    0x04: ('wait_all', ()),
    0x05: ('stop_children', ()),
    0x06: ('brightness', ('u8', 'u8', 'u8')),
    0x07: ('fade_default', ()),
    0x08: ('blend_on', ()),
    0x09: ('blend_off', ()),
    0x0A: ('actor_blend', ('u8', 'u8')),
    0x0B: ('fade_alpha', ('u8', 'u8', 'u8')),
    0x0C: ('setmap', ('map',)),
    0x0D: ('leave_scene', ()),
    0x0E: ('show_bg01', ('u8',)),
    0x0F: ('message', ('u8', 'u8', 'u8')),
    0x10: ('auto_advance', ('u16',)),
    0x11: ('message_centered', ('u8',)),
    0x12: ('notice', ('u8',)),
    0x13: ('to_title', ()),
    0x14: ('await_signal', ('u8',)),
    0x15: ('wait', ('u8',)),
    0x16: ('wait_long', ('u16',)),
    0x17: ('finish', ('u8',)),
    0x18: ('event', ('u8',)),
    0x19: ('goto', ('i16',)),
    0x1A: ('set_flag', ('u16', 'u8')),
    0x1B: ('set_var', ('u16', 'u8')),
    0x1C: ('queue_scene', ('u16',)),
    0x1D: ('set_byte_2190', ('u8',)),
    0x1E: ('set_location', ('u8',)),
    0x1F: ('place', ('u8', 'nib', 'u8', 'nib', 'u8')),
    0x20: ('place5', ('u8', 'nib', 'u8', 'u8')),
    0x21: ('actor_to_spot', ('u8', 'u8')),
    0x22: ('remove_actor', ('u8',)),
    0x23: ('show', ('u8',)),
    0x24: ('hide', ('u8',)),
    0x25: ('facing', ('u8', 'u8', 'u8')),
    0x26: ('lookat', ('u8', 'u8')),
    0x27: ('animate', ('u8', 'u16', 'u8')),
    0x28: ('refresh', ('u8',)),
    0x29: ('set_facing', ('u8', 'u8')),
    0x2A: ('restore', ('u8',)),
    0x2B: ('actor_palette', ('u8', 'u8', 'u8', 'u8')),
    0x2C: ('actor_palette_set', ('u8', 'u8', 'u8')),
    0x2D: ('set_unit_bit', ('u8', 'u8', 'u8')),
    0x2E: ('move_by', ('u8', 'i16', 'i16', 'i16')),
    0x2F: ('teleport', ('u8', 'keep', 'keep')),
    0x30: ('actor_flags', ('u8', 'u8', 'u8')),
    0x31: ('set_animation', ('u8', 'u16', 'u8')),
    0x32: ('reset_palette', ('u8',)),
    0x33: ('spawn_actor', ('u8', 'u8', 'u8', 'u8', 'u8', 'u8', 'u8', 'u8')),
    0x34: ('select_unit', ('u8', 'u8')),
    0x35: ('bind_selected', ('u8', 'u8')),
    0x36: ('recruit', ('u8',)),
    0x37: ('mark_unit', ('u8',)),
    0x38: ('change_height', ('u8', 'u16', 'u8', 'u16')),
    0x39: ('slide_by', ('u8', 'i16', 'i16', 'u8', 'u16')),
    0x3A: ('slide_to', ('u8', 'i8', 'i8', 'u8', 'u16')),
    0x3B: ('nop8', ('u8', 'u8', 'u8', 'u8', 'u8', 'u8', 'u8')),
    0x3C: ('nop6', ('u8', 'u8', 'u8', 'u8', 'u8')),
    0x3D: ('walk_by', ('u8', 'i16', 'i16', 'u8', 'u8', 'u16')),
    0x3E: ('walk_to', ('u8', 'u8', 'u8', 'u8', 'u8', 'u16')),
    0x3F: ('path_line', ('nib', 'nib', 'u8')),
    0x40: ('path_line_from', ('u8', 'nib', 'u8')),
    0x41: ('path_walk', ('u8', 'u8', 'u8')),
    0x42: ('path_walk_range', ('u8', 'u8', 'u8')),
    0x43: ('path_join', ('nib', 'u8')),
    0x44: ('path_move', ('u8', 'u8', 'u8', 'nib')),
    0x45: ('path_load', ('u16', 'u8')),
    0x46: ('camera_on', ('u8', 'u8', 'u8')),
    0x47: ('camera', ('u16', 'u16', 'u8', 'u8')),
    0x48: ('maptype', ('u8',)),
    0x49: ('restore_screen', ('u8',)),
    0x4A: ('spawn_encounter_units', ()),
    0x4B: ('bgm', ('ff',)),
    0x4C: ('sfx', ('u16', 'u8')),
    0x4D: ('volume', ('u8', 'u16', 'u8')),
    0x4E: ('load_units', ()),
    0x4F: ('units_pose', ('u8', 'u8')),
    0x50: ('mission_banner', ('u8',)),
    0x51: ('call_51', ()),
    0x52: ('clear_law_marks', ()),
    0x53: ('set_battle', ('u16',)),
    0x54: ('weather', ('u8',)),
    0x55: ('shake', ('u8', 'u8', 'u8', 'u8')),
    0x56: ('shake_off', ()),
    0x57: ('clip_open', ()),
    0x58: ('clip_close', ()),
    0x59: ('clip_actor', ('u8',)),
    0x5A: ('clip', ('u8',)),
    0x5B: ('clip_wait', ()),
    0x5C: ('gate', ('u16',)),
    0x5D: ('entrance_tile', ('u8', 'u8')),
    0x5E: ('judge_entrance', ()),
    0x5F: ('vanish', ('u8',)),
    0x60: ('wait_key', ()),
    0x61: ('var13_done', ()),
    0x62: ('picture', ('u8', 'u8', 'u8', 'u8', 'u8', 'u8', 'u8', 'u8')),
    0x63: ('reset_view', ()),
    0x64: ('if_unit_ok', ('u8', 'i16')),
    0x65: ('if_flag', ('u16', 'i16')),
    0x66: ('if_unit_bit', ('u8', 'u8', 'i16')),
    0x67: ('if_above_21b4', ('u8', 'i16')),
    0x68: ('if_location', ('u8', 'i16')),
    0x69: ('if_battle_bit0', ('i16',)),
    0x6A: ('unless_battle_bit1', ('i16',)),
    0x6B: ('nop', ()),
    0x6C: ('if_unit_free', ('u8', 'i16')),
    0x6D: ('if_no_enc22', ('i16',)),
    0x6E: ('if_var13', ('i16',)),
    0x6F: ('if_hp_above', ('u8', 'u8', 'i16')),
    0x70: ('if_none_left', ('i16',)),
    0x71: ('if_first_choice', ('i16',)),
}

WIDTH = {'u8': 1, 'i8': 1, 'i16': 2, 'u16': 2, 'map': 1, 'keep': 1, 'ff': 1, 'nib': 1}

BY_NAME = {name: op for op, (name, _) in OPERANDS.items()}
BY_NAME['jump'] = 0x00      # what spawn_as was called in older dumps
# names used before the opcode was understood; older dumps still assemble
for _old, _new in (
        ('brightness_default', 'fade_default'),
        ('actor_sprite_value', 'actor_blend'),
        ('scene_state_12', 'leave_scene'),
        ('set_state_a4', 'auto_advance'),
        ('message_advance', 'to_title'),
        ('actor_task_2c', 'actor_palette_set'),
        ('unit_result', 'recruit'),
        ('decompress', 'restore_screen'),
        ('units_refresh', 'units_pose'),
        ('task_50', 'mission_banner'),
        ('layer_effect', 'shake'),
        ('layer_effect_off', 'shake_off'),
        ('ui_5c', 'gate'),
        ('set_state_a6', 'entrance_tile'),
        ('ui_5e', 'judge_entrance'),
        ('ui_5f', 'vanish'),
        ('ui_60', 'wait_key'),
        ('ui_62', 'picture'),
):
    BY_NAME[_old] = BY_NAME[_new]


def lengths(rom):
    """Opcode lengths, read from the ROM's own dispatch table."""
    return cs.opcode_lengths(rom)


def check_spec(lens):
    """Refuse a named layout that disagrees with the ROM's length."""
    bad = []
    for op, (name, fields) in sorted(OPERANDS.items()):
        if op >= len(lens):
            bad.append('0x%02X (%s) is not in the ROM table' % (op, name))
            continue
        want = lens[op] - 1
        got = sum(WIDTH[f] for f in fields)
        if want != got:
            bad.append('0x%02X (%s): ROM says %d operand bytes, spec names %d'
                       % (op, name, want, got))
    if bad:
        raise AsmError('operand spec disagrees with the ROM:\n  '
                       + '\n  '.join(bad))
    return True


def _render(fields, ops):
    out, i = [], 0
    for f in fields:
        if f == 'u8':
            out.append(str(ops[i]))
        elif f == 'u16':
            out.append(str(ops[i] | (ops[i + 1] << 8)))
        elif f == 'i16':
            out.append(str(struct.unpack_from('<h', bytes(ops), i)[0]))
        elif f == 'i8':
            out.append(str(struct.unpack_from('<b', bytes(ops), i)[0]))
        elif f == 'map':
            out.append('scene' if ops[i] == 0 else str(ops[i]))
        elif f == 'keep':
            out.append('keep' if ops[i] == 0xFF else str(ops[i]))
        elif f == 'ff':
            out.append('default' if ops[i] == 0xFF else str(ops[i]))
        elif f == 'nib':
            out.append('%d/%d' % (ops[i] & 0xF, ops[i] >> 4))
        i += WIDTH[f]
    return out


def _parse(fields, words):
    if len(words) != len(fields):
        raise AsmError('expected %d operands, got %d' % (len(fields), len(words)))
    out = bytearray()
    for f, w in zip(fields, words):
        if f == 'nib':
            if '/' not in w:
                raise AsmError('%r is not a lo/hi nibble pair' % w)
            lo, hi = w.split('/', 1)
            lo, hi = int(lo), int(hi)
            if not (0 <= lo <= 15 and 0 <= hi <= 15):
                raise AsmError('nibbles out of range in %r' % w)
            out.append(lo | (hi << 4))
            continue
        if f == 'map' and w == 'scene':
            out.append(0); continue
        if f == 'keep' and w == 'keep':
            out.append(0xFF); continue
        if f == 'ff' and w == 'default':
            out.append(0xFF); continue
        v = int(w, 0)
        if f == 'i16':
            out += struct.pack('<h', v)
        elif f == 'i8':
            out += struct.pack('<b', v)
        elif f == 'u16':
            out += struct.pack('<H', v)
        else:
            if not 0 <= v <= 0xFF:
                raise AsmError('%d does not fit in a byte' % v)
            out.append(v)
    return bytes(out)


def items(buf, lens):
    """Split an extent into ('op', opcode, operands) and ('raw', byte)."""
    out, i, n = [], 0, len(buf)
    while i < n:
        op = buf[i]
        ln = lens[op] if op < len(lens) else 0
        if ln >= 1 and i + ln <= n:
            out.append(('op', op, bytes(buf[i + 1:i + ln])))
            i += ln
        else:
            out.append(('raw', buf[i]))
            i += 1
    return out


# The opcodes whose last two operand bytes are a signed distance from the end
# of the instruction.  0x19 jumps, 0x00/0x01 start a child script, the rest are
# conditional.  (0x6B is a one-byte no-op.)
RELATIVE = frozenset((0x00, 0x01, 0x19, *range(0x64, 0x6B), *range(0x6C, 0x72)))


def jump_targets(buf, lens):
    """{offset of a relative instruction: offset it lands on}."""
    out, off = {}, 0
    for it in items(buf, lens):
        size = 1 if it[0] == 'raw' else 1 + len(it[2])
        if it[0] == 'op' and it[1] in RELATIVE:
            out[off] = off + size + struct.unpack('<h', it[2][-2:])[0]
        off += size
    return out


def dumps(buf, lens, labels=True):
    """One extent -> text.  Offsets are informative; loads() ignores them.

    A jump that lands on the start of an item (or on the end of the extent) is
    written as a label; anything else stays a number.
    """
    lines, off = [], 0
    starts, at = set(), 0
    for it in items(buf, lens):
        starts.add(at)
        at += 1 if it[0] == 'raw' else 1 + len(it[2])
    starts.add(at)
    targets = jump_targets(buf, lens) if labels else {}
    marked = {t for t in targets.values() if t in starts}
    for it in items(buf, lens):
        if off in marked:
            lines.append('@L%04X:' % off)
        if it[0] == 'raw':
            lines.append('%04X: .byte 0x%02X' % (off, it[1]))
            off += 1
            continue
        _, op, ops = it
        if op in OPERANDS:
            name, fields = OPERANDS[op]
            words = [name] + _render(fields, ops)
        else:
            words = ['op_%02X' % op] + ['%02x' % x for x in ops]
        if targets.get(off) in marked:
            # the distance is one field of a named layout, two hex bytes else
            del words[-1 if op in OPERANDS else -2:]
            words.append('@L%04X' % targets[off])
        text = ' '.join(words)
        lines.append('%04X: %s' % (off, text))
        off += 1 + len(ops)
    if off in marked:
        lines.append('@L%04X:' % off)
    return '\n'.join(lines)


OFFSET = re.compile(r'^\s*[0-9A-Fa-f]{1,8}:\s*')
HEXBYTE = re.compile(r'^(?:0x)?[0-9A-Fa-f]{2}$')
DEFINE = re.compile(r'^@(\w+):$')
REFER = re.compile(r'^@(\w+)$')


def loads(text, lens, numeric=None):
    """Text -> bytes.  The inverse of dumps().

    The offset of every jump written as a number is added to `numeric`.
    """
    out = bytearray()
    labels, refs = {}, []       # name -> offset; (end of instruction, name)
    for raw in text.splitlines():
        line = OFFSET.sub('', raw).strip()
        if not line or line.startswith('#'):
            continue
        words = line.split()
        head, rest = words[0], words[1:]
        m = DEFINE.match(line)
        if m:
            if m.group(1) in labels:
                raise AsmError('label @%s is defined twice' % m.group(1))
            labels[m.group(1)] = len(out)
            continue
        label = REFER.match(rest[-1]) if rest else None
        if head == '.byte':
            if label:
                raise AsmError('.byte cannot take a label')
            for w in rest:
                if not HEXBYTE.match(w):
                    raise AsmError('.byte takes hex bytes, got %r' % w)
                out.append(int(w, 16))
            continue
        if head.startswith('op_'):
            try:
                op = int(head[3:], 16)
            except ValueError:
                raise AsmError('bad opcode in %r' % head)
            if op >= len(lens) or lens[op] < 1:
                raise AsmError('%s is not in the ROM opcode table' % head)
            if label:
                if op not in RELATIVE:
                    raise AsmError('%s is not a jump' % head)
                rest = rest[:-1] + ['00', '00']
            ops = bytearray()
            for w in rest:
                if not HEXBYTE.match(w):
                    raise AsmError('%s takes hex operands, got %r' % (head, w))
                ops.append(int(w, 16))
            if len(ops) != lens[op] - 1:
                raise AsmError('%s takes %d operand bytes, got %d'
                               % (head, lens[op] - 1, len(ops)))
            out.append(op)
            out += ops
            if label:
                refs.append((len(out), label.group(1)))
            elif op in RELATIVE and numeric is not None:
                numeric.append(len(out) - lens[op])
            continue
        if head not in BY_NAME:
            raise AsmError('unknown mnemonic %r' % head)
        op = BY_NAME[head]
        name, fields = OPERANDS[op]
        if label:
            if op not in RELATIVE:
                raise AsmError('%s is not a jump' % head)
            rest = rest[:-1] + ['0']
        out.append(op)
        out += _parse(fields, rest)
        if label:
            refs.append((len(out), label.group(1)))
        elif op in RELATIVE and numeric is not None:
            numeric.append(len(out) - lens[op])
    for end, name in refs:
        if name not in labels:
            raise AsmError('label @%s is not defined in this script' % name)
        delta = labels[name] - end
        if not -0x8000 <= delta <= 0x7FFF:
            raise AsmError('@%s is %d bytes away, too far for a jump'
                           % (name, delta))
        out[end - 2:end] = struct.pack('<h', delta)
    return bytes(out)


HEAD = re.compile(r'^\[script (\d+):(\d+) addr=0x([0-9A-Fa-f]{8}) '
                  r'len=(\d+)\]$')


def dump_archive(rom):
    """The whole archive as one editable document."""
    lens = lengths(rom)
    check_spec(lens)
    seen, parts = set(), []
    for s in cs.raw_scripts(rom):
        if s['addr'] in seen:
            continue
        seen.add(s['addr'])
        parts.append('[script %d:%d addr=0x%08X len=%d]\n%s'
                     % (s['group'], s['script'], s['addr'], len(s['bytes']),
                        dumps(s['bytes'], lens)))
    return '\n\n'.join(parts) + '\n'


def load_archive(text, lens, allow_growth=True, numeric=None):
    """The document -> {addr: bytes}.

    With `allow_growth` false an extent that no longer matches the length its
    header records is an error, which is what `apply(..., relocate='never')`
    wants.  With it true the length is still read and cross-checked against
    the ROM by `apply`, which is the stricter of the two tests - the header is
    only what the dump wrote down.

    The addresses of extents with a jump written as a number go into
    `numeric`.
    """
    out, addr, want, body = {}, None, None, []

    def flush():
        if addr is None:
            return
        nums = []
        got = loads('\n'.join(body), lens, nums)
        if nums and numeric is not None:
            numeric.add(addr)
        if len(got) != want and not allow_growth:
            raise AsmError('0x%08X: extent is %d bytes, assembled %d. '
                           'Scripts are sliced by pointer, so a length change '
                           'needs the archive relocated - refusing.'
                           % (addr, want, len(got)))
        out[addr] = got

    for line in text.splitlines():
        m = HEAD.match(line.strip())
        if m:
            flush()
            addr, want, body = int(m.group(3), 16), int(m.group(4)), []
        else:
            body.append(line)
    flush()
    return out


def relative_jumps(buf, lens):
    """Byte offsets of the instructions whose operand is a relative target."""
    return sorted(jump_targets(buf, lens))


def growth_risk(old, new, lens):
    """None if resizing this extent cannot change what a numeric jump means.

    apply() asks only about extents with a jump written as a number; labels
    are recomputed and need no check.  Safe shapes:

    * **the same length** - nothing moves;
    * **bytes added or removed at the end** - no instruction moves;
    * **bytes added or removed at the start** - every instruction moves by the
      same amount, so every distance inside the extent is unchanged;
    * **no relative jumps in it at all** - there is nothing to get wrong.
    """
    if len(old) == len(new):
        return None
    short, long = (old, new) if len(old) < len(new) else (new, old)
    if long[:len(short)] == short or long[-len(short):] == short:
        return None
    n = len(relative_jumps(old, lens))
    if not n:
        return None
    return ('%d byte(s) changed somewhere other than the head or the tail, '
            'and this extent has %d relative jump(s) whose targets would move '
            'with it' % (abs(len(new) - len(old)), n))


def strip_padding(body, lens):
    """`body` without trailing 0xFF items.  The rebuild pads again, and two
    runs of padding would exceed the three bytes a walk accepts."""
    n = 0
    for it in reversed(items(body, lens)):
        if it != ('raw', 0xFF):
            break
        n += 1
    return body[:len(body) - n]


def apply(rom, text, relocate='auto', wipe=False, force=False,
          builder=None):
    """A ROM with the document's scripts written back.  (image, report).

    `relocate` is 'auto' (relocate only if some extent changed size),
    'always' or 'never'.  Written in place, only extents named in the
    document are touched and only at their own address, so an unedited
    document reproduces the input byte for byte.

    Relocated, the whole archive is rebuilt - every extent, edited or not,
    taken verbatim from `cutscenes.raw_scripts()` so that the 41% of it that
    lies past the first terminator comes along.  The archive carries 233 slots
    over 213 distinct addresses; slots that shared an extent get their own
    copy of it, which is what `scriptgrow0` did and played identically.

    `wipe` fills the original archive with 0xFF.  That is the control that
    makes a relocation mean something, not tidying up.
    """
    if relocate not in ('auto', 'always', 'never'):
        raise ValueError("relocate must be 'auto', 'always' or 'never'")
    lens = lengths(rom)
    check_spec(lens)
    numeric = set()
    want = load_archive(text, lens, allow_growth=relocate != 'never',
                        numeric=numeric)
    raw = cs.raw_scripts(rom)
    orig = {}
    for r in raw:
        orig.setdefault(r['addr'], r['bytes'])

    rep = {'extents': len(orig), 'named': len(want), 'changed': 0, 'grew': 0,
           'resized': 0, 'risky': [], 'relocated': False}
    for addr, body in sorted(want.items()):
        if addr not in orig:
            raise AsmError('0x%08X is not a script extent in this ROM' % addr)
        if body != orig[addr]:
            rep['changed'] += 1
        if len(body) > 0x7FFF:
            raise AsmError('0x%08X: %d bytes; the script position is a signed '
                           '16-bit number' % (addr, len(body)))
        d = len(body) - len(orig[addr])
        if d:
            rep['resized'] += 1
            rep['grew'] += d
            why = addr in numeric and growth_risk(orig[addr], body, lens)
            if why:
                rep['risky'].append((addr, why))
    if rep['risky'] and not force:
        raise AsmError(
            'refusing %d extent(s) whose size changed in a way that moves '
            'instructions relative to each other:\n  '
            % len(rep['risky'])
            + '\n  '.join('0x%08X: %s' % r for r in rep['risky'][:10])
            + '\nThey have jumps written as numbers, which would now point '
              'elsewhere.  Use @labels (dump again), append or prepend, or '
              'pass force if you have checked the jumps yourself.')

    if not rep['resized'] and relocate != 'always':
        if builder is not None:
            for addr, body in want.items():
                if body != orig[addr]:
                    builder.write(addr, body)
            return builder.result(), rep
        out = bytearray(rom)
        for addr, body in want.items():
            out[addr - B:addr - B + len(body)] = body
        return bytes(out), rep

    from build import RELOCATABLE, RomBuilder
    base, _ = RELOCATABLE['cutscenes']
    b = builder or RomBuilder(rom)
    resized = {r['group'] for r in raw
               if len(want.get(r['addr'], r['bytes'])) != len(r['bytes'])}
    groups = [[] for _ in range(max(r['group'] for r in raw))]
    for r in raw:
        body = want.get(r['addr'], r['bytes'])
        if r['group'] in resized:
            body = strip_padding(body, lens)
        groups[r['group'] - 1].append(body)
    rep['base'] = b.rebuild_two_level('cutscenes', groups, width=4)
    rep['relocated'] = True
    # the size, because nothing in a relocated archive records where it ends
    # and any reader that walks it needs to be told - see raw_scripts()
    rep['size'] = next(e[3] for e in reversed(b.log) if e[0] == 'archive')
    if wipe:
        b.write(base, b'\xFF' * (cs.ARCHIVE_END - base))
        rep['wiped'] = cs.ARCHIVE_END - base
    return b.result(), rep


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('rom')
    ap.add_argument('command', choices=('dump', 'check', 'apply'))
    ap.add_argument('-o', '--out', default='assets/scripts/cutscenes.txt')
    ap.add_argument('-i', '--input', default='assets/scripts/cutscenes.txt',
                    help='the edited document, for apply')
    ap.add_argument('--rom-out', default='build/script.gba')
    ap.add_argument('--relocate', choices=('auto', 'always', 'never'),
                    default='auto',
                    help="auto relocates only if an extent changed size")
    ap.add_argument('--wipe', action='store_true',
                    help='fill the original archive with 0xFF (a control)')
    ap.add_argument('--force', action='store_true',
                    help='accept a mid-script resize where jumps are numbers')
    a = ap.parse_args(argv)
    rom = open(a.rom, 'rb').read()
    lens = lengths(rom)
    check_spec(lens)
    if a.command == 'dump':
        os.makedirs(os.path.dirname(a.out) or '.', exist_ok=True)
        text = dump_archive(rom)
        with open(a.out, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)
        print('wrote %s (%d bytes)' % (a.out, len(text.encode('utf-8'))))
        return 0
    if a.command == 'apply':
        text = open(a.input, encoding='utf-8').read()
        built, rep = apply(rom, text, relocate=a.relocate, wipe=a.wipe,
                           force=a.force)
        os.makedirs(os.path.dirname(a.rom_out) or '.', exist_ok=True)
        with open(a.rom_out, 'wb') as f:
            f.write(built)
        diff = sum(x != y for x, y in zip(rom, built))
        print('%d of %d extent(s) in the document changed, %d changed size '
              '(%+d bytes in all)'
              % (rep['changed'], rep['named'], rep['resized'], rep['grew']))
        if rep['relocated']:
            print('archive rebuilt at 0x%08X, literal 0x081223C0 repointed%s'
                  % (rep['base'],
                     '; original wiped (%d bytes)' % rep['wiped']
                     if a.wipe else ''))
        else:
            print('written in place; nothing moved')
        print('wrote %s: %d byte(s) differ' % (a.rom_out, diff))
        return 0
    bad = 0
    seen = set()
    for s in cs.raw_scripts(rom):
        if s['addr'] in seen:
            continue
        seen.add(s['addr'])
        if loads(dumps(s['bytes'], lens), lens) != s['bytes']:
            bad += 1
            print('0x%08X: does not round trip' % s['addr'])
    print('%d extents checked, %d failed' % (len(seen), bad))
    return 1 if bad else 0


if __name__ == '__main__':
    raise SystemExit(main())
