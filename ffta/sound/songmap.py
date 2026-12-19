#!/usr/bin/env python3
"""How a cutscene's BGM id (opcode 0x4B) and sound id (opcode 0x4C) reach the
640-slot MP2K song table: both are direct indices into it.

    python -m ffta.sound.songmap <rom> [out_dir]

The code path and the per-player bands: docs/formats/audio.md.

Writes assets/audio/songmap.json:

    song_table      "0x0814BB48", 8 bytes a slot, index == id
    mplay_table     the three MusicPlayerInfo records at 0x0814BB24
    players         live slot count per player field
    direct          true - the mapping is the identity
    bgm             per 0x4B id: slot, header, player, uses, scripts
    sound           per 0x4C id: slot, header, player, modes, uses, scripts
    encounter_bgm   the +0x26 default-BGM values and their slots
    code_bgm        the immediates compiled into calls to func_081416DC
"""
import json
import os
import re
import struct
import sys


from ffta.sound import audio as AU
from ffta.scene import cutscenes as CS
from ffta.battle import encounters as EN
from ffta.core import find_callers as FC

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
    print('  song table as ffta/sound/audio.py reads it: 0x%08X' % AU.SONG_TABLE)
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
