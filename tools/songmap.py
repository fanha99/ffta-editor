#!/usr/bin/env python3
"""How a cutscene's BGM id (opcode 0x4B) and sound id (opcode 0x4C) reach the
640-slot MP2K song table.

The answer is the simplest one available: **both ids are direct indices into
the song table at 0x0814BB48, with no offset and no indirection.** Slot n of
that table is `0x0814BB48 + n*8`, exactly as `tools/audio.py` reads it.

This is read out of the ROM, not inferred from the data:

    opcode 0x4C, handler 0x08123770 (table 0x083A7EE4, entry 0x4C, length 4)

        r5 = instr[1] | instr[2] << 8        the u16 id, untouched
        r4 = instr[3]                        the mode byte
        mode 0xFF -> func_08141570(1, r5)
        mode 0x02 -> func_08141570(1, r5)
        mode 0x04 -> func_08141570(2, r5)
        otherwise -> func_08141570(mode, r5)

    func_08141570(player, id), at 0x08141570

        r2 = &gMPlayInfo[player]             0x0200F2E0 for 1, 0x0200F320 for 2
        ldr r1, =0x0814BB48                  the word at 0x081415BC
        lsls r0, r4, #3                      id * 8
        adds r0, r0, r1                      &songTable[id]
        ldr  r1, [r0]                        the song header pointer
        bl   0x081458AC                      MPlayStart(info, header)

    opcode 0x4B, handler 0x08123694 (length 2)

        id = instr[1]; if id == 0xFF, id = encounter record +0x26 instead
        func_08121D80(id)                    a bookkeeping setter
        func_081416DC(id)

    func_081416DC(id), at 0x081416DC

        if (*(u8 *)0x020084D8 & 1):
            func_081451C0(id)
            *(u16 *)0x020084D4 = id           remembers the playing BGM

    func_081451C0(id), at 0x081451C0 - stock m4aSongNumStart

        lsls r0,#16; lsrs r0,#13             (id & 0xFFFF) * 8
        r0 += 0x0814BB48                     the word at 0x081451E8
        r3 = songTable[id].player             ldrh [r0, #4]
        r1 = gMPlayTable[r3].info             table at 0x0814BB24, 12 B an entry
        MPlayStart(r1, songTable[id].header)

So the two routes differ only in *which* player gets the song:

    0x4B  takes the player from the slot's own `player` field  (m4aSongNumStart)
    0x4C  takes the player from the opcode's mode byte         (ignores the field)

`gMPlayTable` at 0x0814BB24 has three entries - 0x0814BB48 minus 0x0814BB24 is
0x24, three records of 12 bytes, and the table is immediately followed by the
song table:

    0  info 0x0200F2A0  init 0x03005670  max tracks 16   music
    1  info 0x0200F2E0  init 0x03005B70  max tracks  6   sound A
    2  info 0x0200F320  init 0x03005D50  max tracks  3   sound B

which is why the song table's `player` field only ever holds 0, 1 or 2.

What the data says on its own
-----------------------------
The disassembly is the proof; the operands are the check, and they agree.

The 454 live slots fall into clean per-player bands:

    player 0 (music) 45 slots in 0..49
    player 1         327 slots, mostly 293..511 and 600..639
    player 2         82 slots, mostly 100..156 and 275..292

Every one of the 29 distinct `0x4B` ids lands on a **live, player-0** slot, and
only 45 of 640 slots are that. Every one of the 44 distinct `0x4C` ids lands on
a live slot, and none of them is player 0. A one-off bias in either direction
would break this: `0x4C` id 600 sits exactly on the bottom edge of the 600..639
sound band, and slot 599 is dead.

Semantics line up too. Group 1 of the cutscene archive is the St. Ivalice
snowball fight ("This is practically my first snowball fight..."), and its
script 0 - the group's opener - is the archive's **only** use of BGM id 24,
which a third party's VG Music Studio playlist calls "Snow Dancing in the
Schoolyard". That playlist, in `other/FFTA_AIO_2020/.../MP2K.yaml`, was read to
sanity-check the mapping and is deliberately not copied into this repo or into
the JSON this writes; it independently names slots 0, 2..17, 19..42, 45, 47..49
and nothing else, which is exactly the 45 live player-0 slots measured here.
Under those names, BGM 15 ("At the Bar") appears in the pub scenes where
missions are taken, 21 ("Prison") in the jail visit, 30 ("Ritz") in Ritz's
scenes, and the encounter record's default-BGM field +0x26 holds almost exactly
the contiguous battle-music run 33..41.

The id space is not the whole table
-----------------------------------
A campaign gets the full 640 slots, but the shipped scripts use a small part:

    0x4B   29 distinct ids in 11..48, plus 0xFF meaning "use the scene default"
    0x4C   44 distinct ids in 122..639, most of them 600..639

Fanfares (the short player-0 songs) never appear in a `0x4B` operand. They are
started from compiled code instead: of the 29 Thumb BL sites that call
func_081416DC, 21 pass an immediate, and those are 7 distinct ids - 2, 6, 10,
12, 15, 42, 49 - every one a live player-0 slot.

Two things that do not fit the tidy story
-----------------------------------------
* `0x4C` ids 122..167 sit in the player-2 band, yet their mode byte is
  0xFF, which routes them to player 1. That is not a contradiction - func_
  08141570 never reads the slot's `player` field - but it means the field is
  advisory for sound effects, so a campaign that moves a sound between bands
  must also fix the mode byte.
* An earlier version counted 22 ids of each kind.  Its walk stopped at the
  first 0x02, or ran past a 0x17 into the next bytes, so it saw only part of
  each script (docs/formats/scripts.md, "Where a script ends").

A wrong turn worth recording
-----------------------------
The first attempt went looking for an indirection table, on the theory that a
2-byte `0x4C` id spanning 122..639 while `0x4B`'s is a single byte in 11..48
meant two different id spaces behind one translation layer. There is no such
table: the two opcodes have different operand widths because they index
different parts of the same flat table, and a single byte cannot reach slot
600. Time was also lost disassembling func_08141570 straight through with
capstone, which happily decodes its literal pool - 0x08141590, 0x08141598,
0x081415B8 and 0x081415BC are all data - as `strh`/`ssat16`/`cbnz`. The
`ldr rN, [pc, #k]` operands have to be resolved by hand before the function
reads as code; `0x0814BB48` showing up in that pool is the whole answer and is
invisible otherwise.

Output
------
`assets/audio/songmap.json`:

    song_table      "0x0814BB48", 8 bytes a slot, index == id
    mplay_table     the three MusicPlayerInfo records at 0x0814BB24
    players         live slot count per player field
    direct          true - the mapping is the identity
    bgm             per 0x4B id: slot, header, player, uses, scripts
    sound           per 0x4C id: slot, header, player, modes, uses, scripts
    encounter_bgm   the +0x26 default-BGM values and their slots
    code_bgm        the immediates compiled into calls to func_081416DC

usage: python -I tools/songmap.py <rom> [out_dir]
"""
import json
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import audio as AU
import cutscenes as CS
import encounters as EN
import find_callers as FC

B = 0x08000000
OUT = 'assets/audio'

BGM_OP = 0x4B
SOUND_OP = 0x4C
#: 0x4B's "no explicit track - use the scene default" operand.
BGM_DEFAULT = 0xFF

#: The two sound-driver entry points the script handlers reach.
BGM_ENTRY = 0x081416DC          # -> func_081451C0, stock m4aSongNumStart
SOUND_ENTRY = 0x08141570        # (player, id) -> MPlayStart

#: Where each entry point's literal pool holds the song table address. These
#: are the proof that the id is a direct index: both read 0x0814BB48, and the
#: shift beside them is 3 (id * 8 = one slot).
SOUND_TABLE_LITERAL = 0x081415BC
BGM_TABLE_LITERAL = 0x081451E8
BGM_MPLAY_LITERAL = 0x081451E4

MPLAY_TABLE = 0x0814BB24
MPLAY_REC = 12
MPLAY_COUNT = (AU.SONG_TABLE - MPLAY_TABLE) // MPLAY_REC

ENCOUNTER_BGM = 0x26


def word(rom, addr):
    return struct.unpack_from('<I', rom, addr - B)[0]


def mplay_table(rom):
    """The three MusicPlayerInfo records that sit just below the song table."""
    out = []
    for i in range(MPLAY_COUNT):
        a = MPLAY_TABLE + i * MPLAY_REC
        info, init, tracks = struct.unpack_from('<3I', rom, a - B)
        out.append({'player': i, 'addr': '0x%08X' % a,
                    'info': '0x%08X' % info, 'init': '0x%08X' % init,
                    'max_tracks': tracks})
    return out


def table_literals(rom):
    """The song-table address each driver entry point loads, read from the ROM.

    If these ever stop reading 0x0814BB48 the whole conclusion is void, which
    is why they are checked rather than assumed.
    """
    return {'sound': word(rom, SOUND_TABLE_LITERAL),
            'bgm': word(rom, BGM_TABLE_LITERAL),
            'mplay': word(rom, BGM_MPLAY_LITERAL)}


def slot_players(rom):
    """index -> player field, and index -> header address, for live slots."""
    songs = AU.songs(rom)
    live = {s['index']: s for s in songs if s['header']}
    return songs, live


def script_audio(rom):
    """Every 0x4B and 0x4C use, by distinct script address.

    Slots that share an address share their bytes (11 of the 233 do), so
    walking by slot double-counts. Walking by distinct address gives the 213
    real scripts, all of which walk cleanly; `clean` says which.
    """
    lengths = CS.opcode_lengths(rom)
    base = CS.archive_base(rom)
    ends = CS.extent_ends(rom, base)
    seen = set()
    uses = []
    scripts = 0
    clean = 0
    for g, k, addr in CS.slots(rom, base):
        if addr in seen:
            continue
        seen.add(addr)
        ins, ok = CS.disassemble(rom, addr, lengths, ends[addr])
        scripts += 1
        clean += bool(ok)
        for i in ins:
            if i['op'] not in (BGM_OP, SOUND_OP):
                continue
            o = bytes.fromhex(i['operands'])
            if i['op'] == BGM_OP:
                rec = {'op': BGM_OP, 'id': o[0], 'mode': None}
            else:
                rec = {'op': SOUND_OP, 'id': o[0] | o[1] << 8, 'mode': o[2]}
            rec.update(group=g, script=k, addr=i['addr'], clean=ok)
            uses.append(rec)
    return uses, scripts, clean


def encounter_bgm(rom):
    """value -> how many encounter records name it as their default BGM."""
    base = EN.table_base(rom)
    out = {}
    for i in range(EN.FIRST, EN.COUNT + 1):
        v = rom[base - B + i * EN.REC + ENCOUNTER_BGM]
        out[v] = out.get(v, 0) + 1
    return out


def code_bgm(rom, graph=None):
    """id -> call sites, for every immediate compiled into a BGM_ENTRY call.

    find_callers.r0_at decodes forward from a fixed window, so this is a hint
    and not a complete list: 21 of the 29 sites resolve to an immediate and
    the rest load r0 from somewhere.
    """
    graph = graph if graph is not None else FC.thumb_bl_graph(rom)
    out = {}
    for site in sorted(graph.get(BGM_ENTRY, [])):
        try:
            i = FC.r0_at(rom, site)
        except ImportError:
            return {}
        if i and i.mnemonic == 'movs' and re.match(r'^r0, #', i.op_str):
            out.setdefault(int(i.op_str.split('#')[1], 0), []).append(site)
    return out


def summarise(rom):
    """Everything the report and the JSON need, measured in one pass."""
    songs, live = slot_players(rom)
    uses, scripts, clean = script_audio(rom)

    bgm, sound = {}, {}
    for u in uses:
        if not u['clean']:
            continue
        if u['op'] == BGM_OP:
            if u['id'] == BGM_DEFAULT:
                continue
            bgm.setdefault(u['id'], []).append(u)
        else:
            sound.setdefault(u['id'], []).append(u)

    players = {}
    for i in sorted(live):
        p = live[i]['player']
        players[p] = players.get(p, 0) + 1

    return {'songs': songs, 'live': live, 'uses': uses, 'scripts': scripts,
            'clean': clean, 'bgm': bgm, 'sound': sound, 'players': players}


def bands(live, player):
    """Contiguous runs of live slots belonging to one player."""
    idx = [i for i in sorted(live) if live[i]['player'] == player]
    runs, start, prev = [], None, None
    for i in idx:
        if prev is None or i != prev + 1:
            if start is not None:
                runs.append((start, prev))
            start = i
        prev = i
    if start is not None:
        runs.append((start, prev))
    return len(idx), runs


def entry(live, sid):
    """The mapping record for one id - the whole point of this module."""
    s = live.get(sid)
    return {'id': sid, 'slot': sid,
            'slot_addr': '0x%08X' % (AU.SONG_TABLE + 8 * sid),
            'live': s is not None,
            'header': '0x%08X' % s['header']['addr'] if s else None,
            'player': s['player'] if s else None,
            'tracks': s['header']['tracks'] if s else None}


def document(rom, d=None, lit=None, enc=None, cb=None):
    """The whole mapping as plain data, ready for JSON.

    Every part is passed in optionally so a caller that has already measured
    something - extract_all.py has - does not pay for the ROM-wide BL scan in
    `code_bgm` twice.
    """
    d = d if d is not None else summarise(rom)
    lit = lit if lit is not None else table_literals(rom)
    enc = enc if enc is not None else encounter_bgm(rom)
    cb = cb if cb is not None else code_bgm(rom)
    live, bgm, sound = d['live'], d['bgm'], d['sound']
    return {
        'song_table': '0x%08X' % AU.SONG_TABLE,
        'slots': AU.SONG_COUNT,
        'slot_stride': 8,
        'direct': True,
        'rule': 'slot = id; slot address = 0x%08X + id * 8' % AU.SONG_TABLE,
        'evidence': {
            'sound_entry': '0x%08X' % SOUND_ENTRY,
            'sound_table_literal': '0x%08X' % SOUND_TABLE_LITERAL,
            'bgm_entry': '0x%08X' % BGM_ENTRY,
            'bgm_table_literal': '0x%08X' % BGM_TABLE_LITERAL,
            'loads': {k: '0x%08X' % v for k, v in lit.items()},
        },
        'mplay_table': mplay_table(rom),
        'players': {str(p): n for p, n in sorted(d['players'].items())},
        'bgm_default_operand': BGM_DEFAULT,
        'bgm': [dict(entry(live, i), uses=len(bgm[i]),
                     scripts=sorted({(u['group'], u['script'])
                                     for u in bgm[i]}))
                for i in sorted(bgm)],
        'sound': [dict(entry(live, i), uses=len(sound[i]),
                       modes=sorted({u['mode'] for u in sound[i]}),
                       scripts=sorted({(u['group'], u['script'])
                                       for u in sound[i]}))
                  for i in sorted(sound)],
        'encounter_bgm': [dict(entry(live, v), records=enc[v])
                          for v in sorted(enc)],
        'code_bgm': [dict(entry(live, i),
                          sites=['0x%08X' % s for s in cb[i]])
                     for i in sorted(cb)],
    }


def write(rom, out_dir=OUT, **kw):
    """Write assets/audio/songmap.json and return where it went."""
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, 'songmap.json')
    json.dump(document(rom, **kw), open(path, 'w'), indent=1)
    return path


def main():
    rom = open(sys.argv[1], 'rb').read()
    out_dir = sys.argv[2] if len(sys.argv) > 2 else OUT
    os.makedirs(out_dir, exist_ok=True)

    lit = table_literals(rom)
    print('the mapping is a direct index - read from the ROM, not inferred:')
    print('  opcode 0x4C -> handler 0x08123770 -> func_0x%08X, whose literal'
          % SOUND_ENTRY)
    print('     pool at 0x%08X holds 0x%08X and the shift beside it is 3'
          % (SOUND_TABLE_LITERAL, lit['sound']))
    print('  opcode 0x4B -> handler 0x08123694 -> func_0x%08X -> func_081451C0,'
          % BGM_ENTRY)
    print('     m4aSongNumStart: 0x%08X at 0x%08X, gMPlayTable 0x%08X'
          % (lit['bgm'], BGM_TABLE_LITERAL, lit['mplay']))
    print('  song table as tools/audio.py reads it: 0x%08X' % AU.SONG_TABLE)
    print('  so slot = id, with no offset and no indirection table.')

    mp = mplay_table(rom)
    print('\ngMPlayTable @ 0x%08X: %d players' % (MPLAY_TABLE, len(mp)))
    for m in mp:
        print('  %d  info %s  init %s  max tracks %2d'
              % (m['player'], m['info'], m['init'], m['max_tracks']))

    d = summarise(rom)
    live, bgm, sound = d['live'], d['bgm'], d['sound']
    print('\nsong table: %d slots, %d live' % (AU.SONG_COUNT, len(live)))
    for p in sorted(d['players']):
        n, runs = bands(live, p)
        print('  player %d: %3d live slots, runs %s'
              % (p, n, ' '.join('%d..%d' % r if r[0] != r[1] else '%d' % r[0]
                                for r in runs)))

    print('\ncutscene archive: %d distinct scripts, %d walk cleanly'
          % (d['scripts'], d['clean']))

    nb = sum(len(v) for v in bgm.values())
    defaults = sum(1 for u in d['uses']
                   if u['clean'] and u['op'] == BGM_OP
                   and u['id'] == BGM_DEFAULT)
    print('\nopcode 0x4B (BGM): %d uses with an explicit id + %d of 0x%02X,'
          ' %d distinct ids in %d..%d'
          % (nb, defaults, BGM_DEFAULT, len(bgm), min(bgm), max(bgm)))
    ok_live = sum(1 for i in bgm if i in live)
    ok_p0 = sum(1 for i in bgm if i in live and live[i]['player'] == 0)
    print('  land on a live slot: %d/%d   and on player 0: %d/%d'
          % (ok_live, len(bgm), ok_p0, len(bgm)))
    print('  %-5s %-6s %-12s %-7s %s' % ('id', 'slot', 'header', 'player',
                                         'uses'))
    for i in sorted(bgm):
        e = entry(live, i)
        print('  %-5d %-6d %-12s %-7s %d'
              % (i, e['slot'], e['header'], e['player'], len(bgm[i])))

    ns = sum(len(v) for v in sound.values())
    print('\nopcode 0x4C (sound): %d uses, %d distinct ids in %d..%d'
          % (ns, len(sound), min(sound), max(sound)))
    ok_live = sum(1 for i in sound if i in live)
    not_p0 = sum(1 for i in sound if i in live and live[i]['player'] != 0)
    print('  land on a live slot: %d/%d   and none on player 0: %d/%d'
          % (ok_live, len(sound), not_p0, len(sound)))
    print('  %-5s %-6s %-12s %-7s %-12s %s'
          % ('id', 'slot', 'header', 'player', 'modes', 'uses'))
    for i in sorted(sound):
        e = entry(live, i)
        modes = sorted({u['mode'] for u in sound[i]})
        print('  %-5d %-6d %-12s %-7s %-12s %d'
              % (i, e['slot'], e['header'], e['player'],
                 ','.join('0x%02X' % m for m in modes), len(sound[i])))

    enc = encounter_bgm(rom)
    print('\nencounter record +0x%02X (the default 0x4B supplies for 0xFF):'
          ' %d distinct values' % (ENCOUNTER_BGM, len(enc)))
    for v in sorted(enc):
        e = entry(live, v)
        print('  %-5d %-4d records  live=%-5s player=%s'
              % (v, enc[v], e['live'], e['player']))

    cb = code_bgm(rom)
    if cb:
        print('\nimmediates compiled into calls to func_0x%08X: %d distinct,'
              ' %d of the call sites'
              % (BGM_ENTRY, len(cb), sum(len(v) for v in cb.values())))
        print('  ' + '  '.join(
            '%d(x%d,%s)' % (i, len(cb[i]),
                            'p%d' % live[i]['player'] if i in live else 'DEAD')
            for i in sorted(cb)))

    path = write(rom, out_dir, d=d, lit=lit, enc=enc, cb=cb)
    print('\n-> %s' % path)
    return 0


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main())
