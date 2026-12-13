#!/usr/bin/env python3
"""Build modded .gba images, one per write-side mechanism, for a boot test.

selftest.py proves the edits are internally consistent.  It cannot prove the
game accepts them.  To find that out something has to run the ROM, and when it
fails the useful question is *which* mechanism broke it.  So this emits a
ladder of images, each adding exactly one more risky thing on top of the last:

  null   no edits at all.  Must come out byte-identical to the source.
         If this one misbehaves, the harness is wrong, not the write side.
  map    one byte: encounter 20's map id.  In place, nothing moves.
  units  the above, plus every unit list rewritten into the arena and all
         442 record pointers repointed.  First use of free space.
  full   the above, plus the whole cutscene archive rebuilt at a new address
         with its single pointer literal patched.  First relocation.

Run them in that order and the first one that misbehaves names the cause.

Controls, because "it booted" is not evidence on its own
--------------------------------------------------------
`full` booting exactly like the original is only good news if the game
actually *read* the relocated archive.  A build whose repointing was wrong
would boot identically too, as long as nothing touched the archive in the
frames observed - and on the first run that is exactly what happened.  Four
more images measure what the ladder cannot:

  wreck     the cutscene archive overwritten with 0xFF where it sits, and
            nothing relocated or repointed.  If this still boots normally,
            the archive is not read in those frames and `full` proved
            nothing - the test has no power and has to run longer or from
            a save.  If it breaks, the archive is live, and `full` surviving
            means the new base is genuinely being followed.
  full0     relocation and repointing only - original left intact, no edits.
            Isolates the relocation from the wipe.
  moved     `full`, and then the *original* archive wiped to 0xFF as well, so
            the only path to a working script is the repointed literal.
  moved0    the same relocation and the same wipe, scripts copied faithfully
            with no edit at all.  This is the decisive one: if it tracks the
            original frame for frame while `wreck` dies, the relocation is
            exact and the repointed literal is genuinely being followed.

Two more for the text codec, where the logic of the test inverts
----------------------------------------------------------------
Everywhere above, matching the original's frame hash is the pass.  For text
that is the failure: if the dialogue really changed, the screen must change.

  textnull  every uncompressed format-0 message decoded to text and encoded
            straight back, written over itself.  The codec claims to be an
            exact inverse, so this must come out byte-identical to the
            source - the same bar `null` has to clear.
  text      the same messages with every lowercase letter uppercased at the
            glyph level, so the byte count cannot change and nothing has to
            move.  A frame hash equal to the original's here means the edit
            never reached the screen, and proves nothing.

Run:  python tools/make_mod.py "path/to/rom.gba" OUTDIR [variant ...]

Writes OUTDIR/<variant>.gba and, for each one that differs, OUTDIR/<variant>.bps
- built, applied back and compared before it is written.  Your source ROM is
never written to.
"""
import hashlib
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from build import RomBuilder
from patch import apply_bps, make_bps
from cutscenes import ARCHIVE_END, opcode_lengths, raw_scripts
from dialogue import entries as message_entries
import textcodec as tc

ENC = 20
ENC_NEW_MAP = 51        # encounter 20 ships as map 7; 51 is a real change
GROUP, SCRIPT = 4, 0
SCRIPT_NEW_MAP = 7      # that script's opcode 0x0C ships as 0 ("no map")
NEW_MESSAGE = 5         # its first opcode 0x0F ships as message 0

ORDER = ['null', 'map', 'units', 'full', 'wreck', 'moved', 'moved0', 'full0',
         'textnull', 'text', 'scriptnull', 'script']

# The opening snowball fight: group 1 script 0, and what the 3,600-frame
# checkpoint is looking at.  Editing anything else would be invisible there.
OPENING = 0x089A5E6C

# the archive runs from its base to the start of the dialogue archive
ARCHIVE = 0x089A5D54          # ARCHIVE_END comes from cutscenes.py


def _script_bytes(entry):
    out = bytearray()
    for i in entry['instructions']:
        out.append(i['op'])
        out += bytes.fromhex(i['operands'])
    return bytes(out)


def _squad(b):
    tmpl = b.get_units(ENC)
    return [RomBuilder.unit(job=0x2A, level=30, x=3 + k, y=4, facing=2,
                            template=tmpl[0])
            for k in range(len(tmpl) + 2)]


def _rebuild_archive(b, rom, edit=True):
    """Rebuild the cutscene archive from verbatim script bytes, relocated.

    The bytes come from cutscenes.raw_scripts(), which takes each script's
    extent from the pointers.  Re-serialising disassembled instructions
    instead drops everything past the first 0x02 - 41% of this archive - and
    the game stalls on the opening cutscene.  That is not a theory: `moved0`
    built that way froze on the first scene, and this is what fixed it.
    """
    lengths = opcode_lengths(rom)
    raw = raw_scripts(rom)
    groups = [[] for _ in range(max(r['group'] for r in raw))]
    for r in raw:
        groups[r['group'] - 1].append(bytearray(r['bytes']))
    if edit:
        body = groups[GROUP - 1][SCRIPT]
        p = 0
        done_map = done_msg = False
        while p < len(body) and not (done_map and done_msg):
            op = body[p]
            if op >= len(lengths) or lengths[op] == 0:
                break
            if op == 0x0C and not done_map:
                if body[p + 1] == SCRIPT_NEW_MAP:
                    raise SystemExit('script already selects map %d - the edit '
                                     'would prove nothing' % SCRIPT_NEW_MAP)
                body[p + 1] = SCRIPT_NEW_MAP
                done_map = True
            if op == 0x0F and not done_msg:
                if body[p + 1] == NEW_MESSAGE:
                    raise SystemExit('script already shows message %d - the '
                                     'edit would prove nothing' % NEW_MESSAGE)
                body[p + 1] = NEW_MESSAGE
                done_msg = True
            p += lengths[op]
        if not (done_map and done_msg):
            raise SystemExit('could not place the script edit')
    return b.rebuild_two_level('cutscenes', [[bytes(x) for x in g]
                                             for g in groups], width=4)


def _upper(t):
    """Uppercase one glyph token, leaving controls and unnamed glyphs alone."""
    if t[0] == 'glyph' and t[1] < 0x100:
        ch = tc.CHARS.get(t[1])
        if ch and ch.islower():
            return ('glyph', tc.CODES[ch.upper()])
    return t


def _retext(b, rom, change):
    """Rewrite every uncompressed format-0 message in place.

    In place is the point: a glyph is two bytes whatever it says, so a
    one-for-one substitution cannot change a single length and nothing has to
    be relocated or repointed.  Any length change here is a bug, so it raises
    rather than quietly padding.
    """
    done = touched = 0
    for e in message_entries(rom):
        if e['fmt'] or e['compressed']:
            continue
        try:
            toks, used = tc.scan(e['payload'])
        except tc.TextError:
            continue
        if used != len(e['payload']):
            raise SystemExit('uncompressed message %s %d:%d has %d padding '
                             'byte(s)' % (e['archive'], e['bank'], e['index'],
                                          len(e['payload']) - used))
        new = [change(t) for t in toks]
        raw = tc.untokens(new)
        if len(raw) != used:
            raise SystemExit('re-encoding %s %d:%d changed its length, %d -> %d'
                             % (e['archive'], e['bank'], e['index'], used,
                                len(raw)))
        b.write(e['addr'] + 2, raw)
        done += 1
        if raw != e['payload']:
            touched += 1
    return done, touched


WAIT = re.compile(r'^(\s*[0-9A-F]{4}: wait )(\d+)$', re.M)


def _slow_scene(text):
    """Double every wait in one script, capped at 255.

    An earlier version of this edit rotated the cast's facings instead.  That
    changed 9 bytes, booted cleanly, and produced a frame hash identical to
    the original at both checkpoints - because the same script sets facings
    again later with 0x25, so the initial placement value never survives to
    be drawn.  A wait cannot be overridden that way: every instruction after
    it happens at a different time, so the scene must be somewhere else when
    the checkpoint samples it.  The operand is a u8 and the cap keeps it one.
    """
    return WAIT.sub(
        lambda m: '%s%d' % (m.group(1), min(255, int(m.group(2)) * 2)), text)


def _rescript(b, rom, edit):
    """Re-assemble every script extent through scriptasm, in place.

    Extents are sliced by pointer, so a length change is a hard error rather
    than something to relocate - see cutscenes.raw_scripts().
    """
    import scriptasm as sa
    lens = sa.lengths(rom)
    sa.check_spec(lens)
    seen, total, changed = set(), 0, 0
    for s in raw_scripts(rom):
        a = s['addr']
        if a in seen:
            continue
        seen.add(a)
        total += 1
        text = sa.dumps(s['bytes'], lens)
        if edit and a == OPENING:
            text = _slow_scene(text)
        out = sa.loads(text, lens)
        if len(out) != len(s['bytes']):
            raise SystemExit('0x%08X: reassembled %d bytes for a %d-byte '
                             'extent' % (a, len(out), len(s['bytes'])))
        if out != s['bytes']:
            changed += 1
            b.write(a, out)
    return total, changed


def build(rom, variant):
    """Return (image_bytes, notes) for one rung of the ladder."""
    b = RomBuilder(rom)
    notes = []
    if variant in ('scriptnull', 'script'):
        n, c = _rescript(b, rom, variant == 'script')
        notes.append('%d script extent(s) re-assembled, %d changed' % (n, c))
        if variant == 'scriptnull' and c:
            raise SystemExit('scriptnull changed %d extent(s); the assembler '
                             'is not an inverse' % c)
        if variant == 'script' and not c:
            raise SystemExit('script changed nothing - the edit would prove '
                             'nothing')
        return b.result(), notes
    if variant in ('textnull', 'text'):
        n, t = _retext(b, rom, _upper if variant == 'text' else lambda x: x)
        notes.append('%d message(s) re-encoded in place, %d changed'
                     % (n, t))
        if variant == 'textnull' and t:
            raise SystemExit('textnull changed %d message(s); the codec is '
                             'not an inverse' % t)
        if variant == 'text' and not t:
            raise SystemExit('text changed nothing - the edit would prove '
                             'nothing')
        return b.result(), notes
    if variant in ('null', 'moved0', 'full0'):
        pass        # moved0 is a pure relocation control: no data edits at all
    else:
        was = b.get_map(ENC)
        if was == ENC_NEW_MAP:
            raise SystemExit('encounter %d is already map %d - the edit would '
                             'prove nothing' % (ENC, ENC_NEW_MAP))
        b.set_map(ENC, ENC_NEW_MAP)
        notes.append('encounter %d: map %d -> %d' % (ENC, was, ENC_NEW_MAP))
    if variant in ('units', 'full'):
        squad = _squad(b)
        b.set_units(ENC, squad)
        at = b.commit_units()
        notes.append('all 442 unit lists repacked at 0x%08X (%d units in #%d)'
                     % (at, len(squad), ENC))
    if variant in ('full', 'moved', 'moved0', 'full0'):
        at = _rebuild_archive(b, rom, edit=(variant not in ('moved0', 'full0')))
        notes.append('cutscene archive rebuilt at 0x%08X, literal repointed%s'
                     % (at, '' if variant not in ('moved0', 'full0')
                        else ' (scripts unedited)'))
    if variant in ('wreck', 'moved', 'moved0'):
        b.write(ARCHIVE, b'\xFF' * (ARCHIVE_END - ARCHIVE))
        notes.append('CONTROL: original archive at 0x%08X wiped (%d bytes)'
                     % (ARCHIVE, ARCHIVE_END - ARCHIVE))
    return b.result(), notes


def main(argv):
    rom_path, outdir = argv[1], argv[2]
    want = argv[3:] or ORDER
    rom = open(rom_path, 'rb').read()
    os.makedirs(outdir, exist_ok=True)
    print('source %s' % os.path.basename(rom_path))
    print('       sha1 %s  %d bytes\n' % (hashlib.sha1(rom).hexdigest(), len(rom)))
    for variant in want:
        if variant not in ORDER:
            raise SystemExit('unknown variant %r; pick from %s' % (variant, ORDER))
        img, notes = build(rom, variant)
        if variant in ('null', 'textnull') and img != rom:
            raise SystemExit('%s build differs from the source - stop here'
                             % variant)
        path = os.path.join(outdir, variant + '.gba')
        with open(path, 'wb') as fh:
            fh.write(img)
        diff = sum(1 for a, c in zip(rom, img) if a != c)
        print('%-6s %s' % (variant, path))
        print('       sha1 %s  %d byte(s) differ' % (hashlib.sha1(img).hexdigest(), diff))
        if diff:
            # make_bps builds the patch, applies it back and compares, so a
            # patch that reaches disk has already reproduced this image.
            bps = make_bps(rom, img)
            if apply_bps(rom, bps) != img:
                raise SystemExit('the patch for %r does not reproduce it' % variant)
            with open(os.path.join(outdir, variant + '.bps'), 'wb') as fh:
                fh.write(bps)
            print('       %s.bps  %d bytes  (verified: applying it to the '
                  'source reproduces this image)' % (variant, len(bps)))
        for n in notes:
            print('       - %s' % n)
    return 0


if __name__ == '__main__':
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv))
