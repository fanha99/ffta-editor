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

Growth: the images that lift the fixed-length ceiling
-----------------------------------------------------
Everything above edits in place or relocates the same bytes.  Neither writes
anything *longer* than the original, which is the one thing a new campaign
needs.  These four do, and each one is paired with a control:

  scriptgrow0  every script extent 16 bytes longer, the archive relocated and
               the original wiped.  The added bytes are inert, so the game
               must play exactly as it shipped - a matching frame hash here
               means 233 scripts grew, every offset at both levels was
               recomputed, and the result is byte-exact behaviour.
  scriptgrow   the opening script with eight `wait 255` instructions
               prepended, same relocation and wipe.  Prepending is the safe
               place to insert: jump operands are relative to their own
               instruction, so shifting a whole script body keeps every
               internal jump correct.  The opening must now visibly lag,
               which is what proves the *grown* copy is the one running.
  dlgnull      the dialogue archive relocated and repointed, nothing else.
  dlgwreck     CONTROL: the dialogue archive wiped where it sits, nothing
               relocated.  If this still draws the opening dialogue, the
               archive is not read in the frames observed and none of the
               three below proves anything.
  dlgmoved     relocated *and* the original wiped, messages unchanged.  The
               decisive control: the only path to a line of text is the
               repointed literal, so matching the original frame for frame
               means the relocation is exact.
  dlggrow      the same, plus the opening line rewritten **longer than its
               slot** - 63 bytes of payload to 117.  This is the deliverable:
               new dialogue of a length the original archive could not hold.
  dlgpack      the same line, the same length, but stored **compressed** -
               flags bit 1 set and the payload run through the FFTA LZSS
               encoder, in a slot that shipped uncompressed.  1,087 of the
               2,881 editable messages are compressed, so the authoring path
               has to write that form too, and our compressor had only ever
               been checked against our own decompressor.  The pass is a frame
               that matches `dlggrow`: same text on screen, reached through a
               stream the game has to inflate.

Lifting the slot ceiling: the fixed-stride tables
-------------------------------------------------
Everything above moves a *self-relative archive*, each of which hangs off one
pointer literal.  The encounter table does not: it is reached from **31**
places, 27 holding the base and 4 holding the address of a record inside it.
Moving it is the first step towards a table that can gain a slot, because
`base + index * 0x28` needs the records contiguous.

  enctabwreck  CONTROL: records 1..442 overwritten with 0xFF where they sit,
               nothing relocated.  If this still plays normally the table is
               not read in the frames observed and the three below prove
               nothing.
  enctab       the table copied to free space, all 31 pointers repointed, the
               original wiped.  Nothing else changed, so it must play exactly
               as it shipped.
  enctabgrow   the same, plus 8 appended records.  Nothing references them, so
               this must *also* play identically - what it shows is that a
               longer table is harmless, which is the thing a new campaign
               needs before it can use one.
  enctabmap    the same relocation, and then encounter 1's map changed in the
               **relocated copy only**.  The original is wiped, so if the map
               the opening battle loads changes, the repointed table is the
               one being read.

The map archive is the same ladder, and it had to wait for its record fields
to be classified: 16 of the 22 words in a record are offsets from the table
base, so moving the table means rewriting them, and rewriting a word whose
meaning is unknown is a guess.  ffta/field/mapfields.py settled all 22, and the
tuple handed to relocate_table is computed from that classifier rather than
written out here, so the two cannot drift apart.

  maptabwreck  CONTROL: map records 0..161 overwritten with 0xFF where they
               sit, nothing relocated.  The archive is read at boot, so this
               must break; if it plays normally the two below prove nothing.
  maptab       the archive copied to free space, all 29 pointers repointed,
               the 16 base-relative words of every record adjusted by the
               move, the original wiped.  Must play exactly as it shipped.
  maptabgrow   the same, plus 4 appended records.  Nothing references them,
               so this must also play identically - which is what row 13b
               needs before a campaign can add a map.

Run:  python -m research.make_mod "path/to/rom.gba" OUTDIR [variant ...]

Writes OUTDIR/<variant>.gba and, for each one that differs, OUTDIR/<variant>.bps
- built, applied back and compared before it is written.  Your source ROM is
never written to.
"""
import hashlib
import os
import re
import struct
import sys


from ffta.core.build import RomBuilder
from ffta.core.patch import apply_bps, make_bps
from ffta.scene.cutscenes import ARCHIVE_END, opcode_lengths, raw_scripts
from ffta.strings.dialogue import entries as message_entries
from ffta.strings import textcodec as tc

B = 0x08000000
ENC = 20
ENC_NEW_MAP = 51        # encounter 20 ships as map 7; 51 is a real change
GROUP, SCRIPT = 4, 0
SCRIPT_NEW_MAP = 7      # that script's opcode 0x0C ships as 0 ("no map")
NEW_MESSAGE = 5         # its first opcode 0x0F ships as message 0

ORDER = ['null', 'map', 'units', 'full', 'wreck', 'moved', 'moved0', 'full0',
         'textnull', 'text', 'scriptnull', 'script',
         'scriptgrow0', 'scriptgrow',
         'dlgnull', 'dlgwreck', 'dlgmoved', 'dlggrow', 'dlgpack',
         'enctabwreck', 'enctab', 'enctabgrow', 'enctabmap',
         'maptabwreck', 'maptab', 'maptabgrow', 'maptabnowipe',
         'slotref', 'slotnew', 'slotnoenc', 'slotnomap']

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
        if e['fmt'] or e['compressed'] or e['archive'] in ('table', 'fixed'):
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
    from ffta.scene import scriptasm as sa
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


# --------------------------------------------------------------- growth

GROW_PAD = 16               # inert bytes appended to every script extent
GROW_WAITS = 8              # `wait 255` instructions prepended to the opening
WAIT_OP, END_OP = 0x15, 0x02

DLG_BANK, DLG_SLOT = 1, 5
DLG_OLD = "What's your problem,@nnew kid?@a@c@0"
DLG_NEW = ("What's your problem,@nnew kid? Lost in@nthe snow, are you?"
           "@a@c@0")


def _grow_archive(b, rom, prepend_waits):
    """Rebuild the cutscene archive with every script longer than it was.

    Two ways to make a script longer, and only one of them is safe without a
    relocation pass over its operands:

    *Appending* cannot disturb anything - no instruction moves, so no jump
    operand changes meaning.  The bytes are `0x02`, the opcode whose handler
    ends a script, rather than `0xFF` filler: 31 of 213 scripts walk off their
    own end under our reading, and where that happens it used to land in the
    next script's bytes.  Landing on an end is the benign version of that.

    *Prepending* is safe too, and for a reason worth stating: opcode 0x00's
    target is `length + i16(operand)` measured from the instruction itself, so
    moving an entire script body leaves every distance inside it unchanged.
    Inserting in the *middle* is what would need operand fix-ups, and this
    does not do that.
    """
    raw = raw_scripts(rom)
    groups = [[] for _ in range(max(r['group'] for r in raw))]
    added = 0
    for r in raw:
        body = bytearray(r['bytes'])
        if prepend_waits and r['addr'] == OPENING:
            body[0:0] = bytes([WAIT_OP, 0xFF]) * GROW_WAITS
            added += 2 * GROW_WAITS
        body += bytes([END_OP]) * GROW_PAD
        added += GROW_PAD
        groups[r['group'] - 1].append(bytes(body))
    at = b.rebuild_two_level('cutscenes', groups, width=4)
    return at, added


def _longer_line(rom, pack=False):
    """The opening line re-encoded longer than the slot it shipped in.

    With `pack`, also *compressed* - flags bit 1 set in a slot that shipped
    without it.  Our compressor had only ever been checked against our own
    decompressor, which proves the pair agree and nothing about whether the
    game's decoder agrees with either.
    """
    e = next((x for x in message_entries(rom)
              if x['archive'] == 'story' and x['bank'] == DLG_BANK
              and x['index'] == DLG_SLOT), None)
    if e is None:
        raise SystemExit('story %d:%d not found' % (DLG_BANK, DLG_SLOT))
    if e['fmt'] or e['compressed']:
        raise SystemExit('story %d:%d is format %d comp %d; this edit needs an'
                         ' uncompressed format-0 entry'
                         % (DLG_BANK, DLG_SLOT, e['fmt'], e['compressed']))
    was = tc.render_tokens(tc.scan(e['payload'])[0])
    if was != DLG_OLD:
        raise SystemExit('story %d:%d reads %r, not the line this edit was '
                         'written against' % (DLG_BANK, DLG_SLOT, was))
    raw = tc.loads(DLG_NEW)
    if len(raw) <= len(e['payload']):
        raise SystemExit('the replacement is %d bytes and the original %d - '
                         'it has to be longer or it proves nothing'
                         % (len(raw), len(e['payload'])))
    if not pack:
        return (struct.pack('<H', e['flags']) + raw, len(e['payload']),
                len(raw))
    from ffta.core.ffta_lzss import compress, decompress
    body = compress(raw)
    back, used = decompress(body, 0)
    if used != len(body) or bytes(back)[:len(raw)] != raw:
        raise SystemExit('our own compressor and decompressor disagree')
    return (struct.pack('<H', e['flags'] | 2) + body, len(e['payload']),
            len(body))


MAPTAB_EXTRA = 4            # records appended by maptabgrow
ENCTAB_EXTRA = 8            # records appended by enctabgrow
ENCTAB_ENC = 1              # the encounter enctabmap retargets
ENCTAB_MAP = 51


def _enctab(b, rom, variant):
    """The encounter table moved, grown, or wiped where it sits."""
    from ffta.core.build import ENC_REC, TABLES
    spec = TABLES['encounters']
    base, stride = spec['base'], spec['stride']
    notes = []
    if variant == 'enctabwreck':
        lo = base + stride * spec['wipe_from']
        size = stride * (spec['records'] - spec['wipe_from'])
        b.write(lo, b'\xFF' * size)
        notes.append('CONTROL: encounter records 1..%d wiped at 0x%08X (%d '
                     'bytes), nothing relocated'
                     % (spec['records'] - 1, lo, size))
        notes.append('the 0x28 bytes at 0x%08X are left alone: they are not a '
                     'dummy record but coordinate data five pointers reach'
                     % base)
        return notes
    extra = []
    if variant == 'enctabgrow':
        tmpl = rom[base - B + ENC_REC:base - B + 2 * ENC_REC]
        extra = [tmpl] * ENCTAB_EXTRA
    at, rep = b.relocate_table('encounters', extra=extra, wipe=True)
    notes.append('encounter table rebuilt at 0x%08X: %d records, %d bytes, '
                 '%d pointer(s) repointed (%d to the base, %d into it)'
                 % (at, rep['records'], rep['bytes'], rep['pointers'],
                    rep['at_base'], rep['inside']))
    notes.append('CONTROL: records 1..%d wiped at the old address, so the '
                 'repointed pointers are the only path to one'
                 % (spec['records'] - 1))
    if extra:
        notes.append('%d record(s) appended, cloned from encounter 1; nothing '
                     'references them, so the game must not notice'
                     % len(extra))
    if variant == 'enctabmap':
        was = b.get_map(ENCTAB_ENC)
        if was == ENCTAB_MAP:
            raise SystemExit('encounter %d is already map %d'
                             % (ENCTAB_ENC, ENCTAB_MAP))
        b.set_map(ENCTAB_ENC, ENCTAB_MAP)
        notes.append('encounter %d: map %d -> %d, written in the RELOCATED '
                     'copy only' % (ENCTAB_ENC, was, ENCTAB_MAP))
    return notes


def _maptab(b, rom, variant):
    """The map archive moved, grown, or wiped where it sits.

    The `relative` tuple is derived from ffta/field/mapfields.py, not spelled out
    again: build.py refuses a maps relocation without one, and the only
    defensible source for it is the classifier that measured it.
    """
    from ffta.field import mapfields
    from ffta.core.build import MAP_REC, TABLES
    spec = TABLES['maps']
    base, stride = spec['base'], spec['stride']
    notes = []
    if variant == 'maptabwreck':
        lo = base + stride * spec['wipe_from']
        size = stride * (spec['records'] - spec['wipe_from'])
        b.write(lo, b'\xFF' * size)
        notes.append('CONTROL: map records %d..%d wiped at 0x%08X (%d bytes), '
                     'nothing relocated'
                     % (spec['wipe_from'], spec['records'] - 1, lo, size))
        return notes
    _, verdicts, _ = mapfields.summary(rom)
    rel = mapfields.rewrite_set(verdicts)
    extra = []
    if variant == 'maptabgrow':
        tmpl = rom[base - B + MAP_REC:base - B + 2 * MAP_REC]
        extra = [tmpl] * MAPTAB_EXTRA
    at, rep = b.relocate_table('maps', extra=extra, relative=rel,
                               wipe=variant != 'maptabnowipe')
    notes.append('map archive rebuilt at 0x%08X: %d records, %d bytes, %d '
                 'pointer(s) repointed (%d to the base, %d into it)'
                 % (at, rep['records'], rep['bytes'], rep['pointers'],
                    rep['at_base'], rep['inside']))
    notes.append('%d of the 22 words in each record adjusted by the move: %s'
                 % (len(rel), ' '.join('0x%02X' % f for f in rel)))
    if variant == 'maptabnowipe':
        notes.append('DIAGNOSTIC: the original is left intact, so this tells '
                     'a relocation that is wrong apart from the wipe from a '
                     'relocation the game simply ignores')
    else:
        notes.append('CONTROL: records %d..%d wiped at the old address, so the '
                     'repointed pointers are the only path to a map record'
                     % (spec['wipe_from'], spec['records'] - 1))
    if extra:
        notes.append('%d record(s) appended, cloned from record 1; nothing '
                     'references them, so the game must not notice'
                     % len(extra))
    return notes


# The opening, followed from its script: `op_53 01` -> definition record 1 ->
# encounter 30 -> map id 1.  SLOT_DONOR is a shipped map that looks nothing
# like the snowfield, so that drawing it instead is visible.
SLOT_IDENT, SLOT_ENC, SLOT_DONOR = 1, 30, 6


def _slots(b, rom, variant):
    """The opening sent to a new encounter slot and a new map slot.

    slotref is the same content without any new slot - encounter 30 edited
    where it sits.  slotnew must match it frame for frame, and both must
    differ from the original.  The other two wipe one of the appended records,
    which shows that each new slot is really what is being read.
    """
    from ffta.field import mapfields
    from ffta.core.build import ENCOUNTERS, ENC_REC, MAPS, MAP_REC
    if variant == 'slotref':
        b.set_map(SLOT_ENC, SLOT_DONOR)
        return ['REFERENCE: encounter %d loads map id %d, no table moved'
                % (SLOT_ENC, SLOT_DONOR)]
    _, verdicts, _ = mapfields.summary(rom)
    o = MAPS - B + (SLOT_DONOR - 1) * MAP_REC
    map_at, _ = b.relocate_table('maps', extra=[rom[o:o + MAP_REC]],
                                 relative=mapfields.rewrite_set(verdicts),
                                 wipe=True)
    new_map = b.map_count
    o = ENCOUNTERS - B + SLOT_ENC * ENC_REC
    rec = bytearray(rom[o:o + ENC_REC])
    rec[2] = new_map
    enc_at, _ = b.relocate_table('encounters', extra=[bytes(rec)], wipe=True)
    new_enc = b.enc_count
    index = b.select_encounter(SLOT_IDENT, new_enc)
    notes = ['map id %d is new, cloned from id %d' % (new_map, SLOT_DONOR),
             'encounter %d is new: encounter %d on map id %d'
             % (new_enc, SLOT_ENC, new_map),
             'definition record %d (identifier %d) now names encounter %d'
             % (index, SLOT_IDENT, new_enc)]
    if variant == 'slotnoenc':
        b.write(enc_at + new_enc * ENC_REC, b'\xFF' * ENC_REC)
        notes.append('CONTROL: the new encounter record wiped')
    elif variant == 'slotnomap':
        b.write(map_at + (new_map - 1) * MAP_REC, b'\xFF' * MAP_REC)
        notes.append('CONTROL: the new map record wiped')
    return notes


def build(rom, variant):
    """Return (image_bytes, notes) for one rung of the ladder."""
    b = RomBuilder(rom)
    notes = []
    if variant.startswith('slot'):
        notes = _slots(b, rom, variant)
        return b.result(), notes
    if variant.startswith('maptab'):
        notes = _maptab(b, rom, variant)
        return b.result(), notes
    if variant.startswith('enctab'):
        # notes first: the edits happen inside _enctab, and a tuple evaluates
        # left to right, so `return b.result(), _enctab(...)` snapshots the
        # ROM before anything is written to it
        notes = _enctab(b, rom, variant)
        return b.result(), notes
    if variant.startswith('dlg'):
        edits = None
        if variant in ('dlggrow', 'dlgpack'):
            entry, was, now = _longer_line(rom, pack=variant == 'dlgpack')
            edits = {(DLG_BANK, DLG_SLOT): entry}
            notes.append('story %d:%d payload %d -> %d %s bytes: %r'
                         % (DLG_BANK, DLG_SLOT, was, now,
                            'compressed' if variant == 'dlgpack'
                            else 'uncompressed', DLG_NEW))
            if variant == 'dlgpack':
                notes.append('flags bit 1 set in a slot that shipped '
                             'uncompressed; the game has to inflate it')
        if variant == 'dlgwreck':
            from ffta.strings import dlgarc
            base = dlgarc.BASE
            b.buf[base - B:dlgarc.END - B] = b'\xFF' * (dlgarc.END - base)
            notes.append('CONTROL: dialogue archive at 0x%08X wiped (%d '
                         'bytes), nothing relocated'
                         % (base, dlgarc.END - base))
            return b.result(), notes
        at, rep = b.rebuild_dialogue(
            edits, wipe=variant in ('dlgmoved', 'dlggrow', 'dlgpack'))
        notes.append('dialogue archive rebuilt at 0x%08X (%d bytes, %+d), '
                     'literal 0x08009A88 repointed'
                     % (at, rep['size'], rep['grew']))
        notes.append('%d bank slot(s) over %d distinct bank(s); %d rebuilt, '
                     'the rest copied verbatim'
                     % (rep['bank_slots'], rep['banks'], len(rep['rebuilt'])))
        if variant in ('dlgmoved', 'dlggrow', 'dlgpack'):
            notes.append('CONTROL: the original archive is wiped, so the '
                         'repointed literal is the only path to any text')
        return b.result(), notes
    if variant in ('scriptgrow', 'scriptgrow0'):
        at, added = _grow_archive(b, rom, prepend_waits=variant == 'scriptgrow')
        b.write(ARCHIVE, b'\xFF' * (ARCHIVE_END - ARCHIVE))
        notes.append('cutscene archive rebuilt at 0x%08X, %d byte(s) of new '
                     'script space, literal repointed' % (at, added))
        notes.append('CONTROL: the original archive at 0x%08X is wiped'
                     % ARCHIVE)
        if variant == 'scriptgrow':
            notes.append('the opening script carries %d extra `wait 255`, so '
                         'the scene must lag' % GROW_WAITS)
        return b.result(), notes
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
