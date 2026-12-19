#!/usr/bin/env python3
"""FFTA-MOD - one-shot extraction pipeline.

Runs every stage in order against a Final Fantasy Tactics Advance (USA) ROM and
writes everything under assets/.  Each stage prints what it produced and, where
we have a known-good figure, checks against it, so a fresh run on another
machine either reproduces our numbers or says plainly where it diverged.

    python -m ffta.extract_all "path/to/Final Fantasy Tactics Advance (USA).gba"

Nothing here needs the fftadecomp checkout: the formats are implemented in this
repo (see docs/formats.md for where each one came from and how it was proved).
"""
import collections
import hashlib
import json
import os
import re
import struct
import subprocess
import sys


from ffta.core.ffta_lzss import decompress
from ffta.core.lz77 import lz77
from ffta.core.png import write_png
from ffta.field.terrain import grid_of
from ffta.field.bglayer import layer_buffer
from ffta.strings.text import decode as decode_text, pointer_table
from ffta.strings.messages import read_bank, read_archive
from ffta.battle.encounters import read_encounters, check_layout
from ffta.scene.script_vm import opcode_table, SMALL, ENGINE
from ffta.scene.cutscenes import raw_scripts, read_archive as read_cutscenes

B = 0x08000000
TABLE, REC, COUNT = 0x08569104, 0x58, 162
TOFF = TABLE - B

EXPECTED_SHA1 = '4ac05441f4de70a4ec3dd932116346c61b8783d9'

TEXT_TABLES = [
    ('ui', 0x085567F0), ('units', 0x08526680), ('names', 0x085680DC),
    ('missions', 0x0855A64C), ('clans', 0x08565F14),
    ('internal_ids', 0x085516D0), ('misc_092', 0x08557E98),
    ('symbols', 0x085668B0), ('misc_052', 0x08569034),
]
ARCHIVES = [('config', 0x084E8FD4, False), ('story', 0x089C1484, True)]

CLEAN = re.compile(r'^[A-Za-z0-9 \'\-,.!?&/:()"\n@;]*$')

results = {}
failures = []


def check(label, got, want):
    ok = got == want
    mark = 'ok ' if ok else 'XX '
    print(f"    {mark}{label}: {got}" + ('' if ok else f"   (expected {want})"))
    if not ok:
        failures.append(f"{label}: got {got}, expected {want}")
    return ok


def stage(n, title):
    print(f"\n[{n}] {title}")


def main(rom_path):
    rom = open(rom_path, 'rb').read()

    stage(1, "ROM identity")
    sha1 = hashlib.sha1(rom).hexdigest()
    print(f"    size {len(rom):,}  sha1 {sha1}")
    if sha1 != EXPECTED_SHA1:
        print("    XX this is not the ROM every offset in this repo was derived")
        print(f"       against ({EXPECTED_SHA1}). Stopping: the addresses would")
        print("       point at the wrong bytes and the output would be garbage.")
        return 1
    print("    ok matches the pinned baseline")

    for d in ('terrain', 'tiles', 'palettes', 'blobs', 'maps', 'text'):
        os.makedirs(f'assets/{d}', exist_ok=True)

    stage(2, "terrain grids  (terrain_offset -> LZ77 -> scatter -> 16x16 cells)")
    flags_seen = set()
    n = 0
    for i in range(COUNT):
        g = grid_of(rom, i)
        cells = [{'x': k % 16, 'y': k // 16, 'height': g[k*2], 'flags': g[k*2+1]}
                 for k in range(256) if g[k*2]]
        flags_seen.update(c['flags'] for c in cells)
        json.dump({'map': i, 'width': 16, 'height': 16, 'cells': cells},
                  open(f'assets/terrain/map{i:03d}.json', 'w'), indent=1)
        n += 1
    check("grids decoded", n, 162)
    check("distinct cell flag values", len(flags_seen), 7)

    stage(3, "tilesets and palettes")
    manifest = []
    for i in range(COUNT):
        o = TOFF + i * REC
        trel, prel = struct.unpack_from('<I', rom, o)[0], struct.unpack_from('<I', rom, o + 0x0C)[0]
        raw = struct.unpack_from('<I', rom, TOFF + trel)[0]
        typ, outer = raw & 0xFF, raw >> 8
        tile_base = (outer & 0xFFFF) // 32 if typ == 0x22 else 0
        tiles, _ = decompress(rom, TOFF + trel + (8 if typ == 0x22 else 4))
        if rom[TOFF + prel] == 0x10:
            pal = lz77(rom, TOFF + prel)[0]
        else:
            size = struct.unpack_from('<I', rom, TOFF + prel)[0] >> 8
            pal = rom[TOFF + prel + 4: TOFF + prel + 4 + size]
        colors = [(((v) & 31) << 3, ((v >> 5) & 31) << 3, ((v >> 10) & 31) << 3)
                  for v, in struct.iter_unpack('<H', pal)]
        json.dump({'map': i, 'palettes': len(colors) // 16,
                   'colors': [list(c) for c in colors]},
                  open(f'assets/palettes/map{i:03d}.json', 'w'))
        # the tileset as a picture: 32 tiles across, in the first 16 colours
        nt, cols = len(tiles) // 32, 32
        W, H = cols * 8, ((nt + cols - 1) // cols) * 8
        canvas = [[0] * (W * 3) for _ in range(H)]
        for t in range(nt):
            tx, ty = (t % cols) * 8, (t // cols) * 8
            for py in range(8):
                for px in range(0, 8, 2):
                    b = tiles[t*32 + py*4 + px//2]
                    for k, idx in enumerate((b & 0xF, b >> 4)):
                        c = colors[idx] if idx < len(colors) else (255, 0, 255)
                        canvas[ty+py][(tx+px+k)*3:(tx+px+k)*3+3] = c
        write_png(f'assets/tiles/map{i:03d}_tiles.png', W, H, canvas)
        manifest.append({'map': i, 'tiles': len(tiles) // 32,
                         'tile_type': f'0x{typ:02X}', 'tile_base': tile_base,
                         'palettes': len(colors) // 16,
                         'tiles_addr': f'0x{TABLE+trel:08X}',
                         'palette_addr': f'0x{TABLE+prel:08X}'})
    json.dump(manifest, open('assets/manifest.json', 'w'), indent=1)
    check("tilesets", len(manifest), 162)
    check("maps with a non-zero tile base", sum(1 for m in manifest if m['tile_base']), 80)

    stage(4, "BIOS LZ77 blob inventory")
    blobs = []
    for off in range(0, len(rom) - 8, 4):
        if rom[off] != 0x10:
            continue
        size = rom[off+1] | rom[off+2] << 8 | rom[off+3] << 16
        if not (64 <= size <= 0x20000):
            continue
        try:
            data, consumed = lz77(rom, off)
        except Exception:
            continue
        if consumed > 16 and len(data) == size:
            blobs.append({'addr': f'0x{off+B:08X}', 'packed': consumed, 'size': size})
            open(f'assets/blobs/{off+B:08X}.bin', 'wb').write(data)
    json.dump(blobs, open('assets/blobs/index.json', 'w'), indent=1)
    check("LZ77 blobs", len(blobs), 783)

    stage(5, "BG tilemaps -> PNG")
    from ffta.field import render_maps  # noqa: F401  (imported for its side effect of rendering)
    resolved = total = 0
    for i in range(COUNT):
        m = manifest[i]
        nt, base = m['tiles'], m['tile_base']
        a_off = struct.unpack_from('<I', rom, TOFF + i * REC + 0x14)[0]
        na = struct.unpack_from('<H', rom, TOFF + a_off)[0] // 32 if a_off else 0
        for e in struct.unpack_from('<8192H', layer_buffer(rom, i), 0):
            if not e:
                continue
            total += 1
            rt = e & 0x3FF
            t = rt - base
            if (1 <= rt <= na and t < 0) or (0 <= t < nt):
                resolved += 1
    pct = 100 * resolved / total
    print(f"    BG entries resolved: {resolved:,}/{total:,} ({pct:.3f}%)")
    check("resolve rate above 99.7%", pct > 99.7, True)

    stage(6, "string tables")
    grand = 0
    index = []
    for name, addr in TEXT_TABLES:
        ptrs = pointer_table(rom, addr, 0x08500000, 0x08600000)
        strs = [decode_text(rom, p) for p in ptrs]
        grand += len(strs)
        json.dump({'table': f'0x{addr:08X}', 'count': len(strs), 'strings': strs},
                  open(f'assets/text/{name}.json', 'w'), indent=1)
        index.append({'name': name, 'table': f'0x{addr:08X}', 'count': len(strs)})
    json.dump(index, open('assets/text/index.json', 'w'), indent=1)
    check("strings in the 9 tables", grand, 3220)

    stage(7, "dialogue archives")
    banks_story = []
    for name, base, two_level in ARCHIVES:
        if two_level:
            nbanks, banks = read_archive(rom, base)
            banks_story = banks
            msgs = [m for b in banks if 'messages' in b for m in b['messages']]
            payload = {'archive': f'0x{base:08X}', 'banks': nbanks, 'data': banks}
        else:
            cnt, msgs = read_bank(rom, base)
            payload = {'archive': f'0x{base:08X}', 'count': cnt, 'messages': msgs}
        real = [m for m in msgs if 'duplicate_of' not in m]
        good = sum(1 for m in real
                   if isinstance(m.get('text'), str) and CLEAN.match(m['text']))
        json.dump(payload, open(f'assets/text/dialogue_{name}.json', 'w'), indent=1)
        print(f"    {name:8s} {len(real):5,} distinct messages "
              f"({len(msgs) - len(real):,} unused slots), {good:,} fully clean"
              f"  -> assets/text/dialogue_{name}.json")
        results[f'dialogue_{name}'] = (len(real), good)

    # A glyph index is 15 bits wide, so reading only 0x80 as a glyph lead
    # byte dropped every kana and kanji. These two counts are what that cost
    # and what fixing it bought; bank 61 is the known-bad one, and all eight
    # messages that still carry a stray byte are in it.
    import re as _re
    esc = _re.compile(r'\{[0-9A-F]{2}\}')
    stray = _re.compile(r'<[0-9A-F]{2}>')
    nesc = nstray = nb61 = 0
    for b in banks_story:
        for m in b.get('messages', []):
            t = m.get('text')
            if not isinstance(t, str):
                continue
            if esc.search(t):
                nesc += 1
            if stray.search(t):
                nstray += 1
                nb61 += b['bank'] == 61
    check("story messages showing an unknown glyph", nesc, 0)
    check("story messages showing a stray byte", nstray, 8)
    check("of those, the ones in the known-bad bank 61", nb61, 8)

    stage(8, "encounters and unit placement")
    os.makedirs('assets/encounters', exist_ok=True)
    unit_names = json.load(open('assets/text/units.json'))['strings']
    encs = read_encounters(rom, unit_names)
    json.dump(encs, open('assets/encounters/encounters.json', 'w'), indent=1)
    withu = [e for e in encs if 'units' in e]
    units = sum(len(e['units']) for e in withu)
    check("encounter records", len(encs), 442)
    check("records carrying a unit list", len(withu), 442)
    check("unit placements", units, 2850)
    bad = sum(1 for e in withu for u in e['units'] if u['job_id'] >= 116)
    check("unit jobs outside the job table", bad, 0)
    # +0x01 was once read as a string id, which also lands in range for every
    # unit. Known facts are what tell the two apart.
    check("name of job 2", next(u['job'] for e in withu for u in e['units']
                                if u['job_id'] == 2), 'Soldier')
    # The record boundary is pinned by this and nothing else: an earlier
    # framing of the table was 0x38 off and passed every weaker check.
    check("unit-pointer gaps != count*0x30", len(check_layout(rom)), 0)
    # The map link, validated against terrain rather than assumed.
    on = tot = 0
    for e in withu:
        g = grid_of(rom, e['map'] - 1)
        h = {(x, y) for y in range(16) for x in range(16) if g[(y * 16 + x) * 2]}
        for u in e['units']:
            tot += 1
            on += (u['x'], u['y']) in h
    check("spawns off the terrain of map field +0x02", tot - on, 1)
    print(f"    encounter -> map via +0x02: {on:,}/{tot:,} spawns on real"
          f" terrain ({100.0 * on / tot:.2f}%, chance baseline 89.67%)")

    stage(9, "script engines")
    for base in (SMALL, ENGINE):
        table = opcode_table(rom, base)
        print(f"    opcode table 0x{base:08X}: {len(table)} opcodes")
        results[f'opcodes_{base:08X}'] = len(table)
    check("opcodes in the small VM table 0x0836D5A4", len(opcode_table(rom, SMALL)), 17)
    check("opcodes in the cutscene engine table 0x083A7EE4",
          len(opcode_table(rom, ENGINE)), 114)
    # Opcode 0x0C is the map selector; its handler holds the only two writes
    # to state slot 7 in the ROM.  ffta/core/find_callers.py reproduces that.
    check("length of map-select opcode 0x0C", opcode_table(rom, ENGINE)[0x0C][0], 2)
    check("handler of map-select opcode 0x0C",
          '0x%08X' % opcode_table(rom, ENGINE)[0x0C][1], '0x08122D20')

    stage(10, "cutscene script archive")
    os.makedirs('assets/scripts', exist_ok=True)
    arc = read_cutscenes(rom)
    json.dump(arc, open('assets/scripts/cutscenes.json', 'w'), indent=1)
    good = [s for s in arc['scripts'] if s['ok']]
    check("script groups", arc['groups'], 62)
    check("archive slots", len(arc['scripts']), 233)
    # NOT checked: "199 of 233 slots terminate on opcode 0x02". Walking a
    # script is unbounded, so a walk that overran its own script continued
    # into the next one and found a 0x02 there; the number described where
    # 0x02 bytes sit in the file, not where scripts end. Rebuilding from the
    # walked instructions dropped 41% of the archive and froze the game.
    # The extents below are the real structural check.
    raw = raw_scripts(rom)
    check("slot extents recovered", len(raw), 233)
    check("bytes the slot extents account for",
          sum(len(b) for b in {r['addr']: r['bytes'] for r in raw}.values()),
          111328)
    check("slots sharing an address with another slot",
          len(raw) - len({r['addr'] for r in raw}), 20)
    # The event directory must reproduce the two-level walk pair for pair.
    pairs = [(s['group'], s['script']) for s in arc['scripts']]
    check("event-directory entries disagreeing with the archive walk",
          sum(1 for e, p in zip(arc['events'], pairs)
              if (e['group'], e['script']) != p)
          + abs(len(arc['events']) - len(pairs)), 0)
    sel = [int(i['operands'][:2], 16) for s in good
           for i in s['instructions'] if i['op'] == 0x0C]
    check("map-select operands outside 0..162", sum(1 for v in sel if v > 162), 0)
    print(f"    opcode 0x0C used {len(sel)} times, all operands in"
          f" 0..162, {sel.count(0)} of them 0 (use the encounter's own map)")
    # Dialogue: every message id must exist in the bank the code picks for it.
    # The 0xF0 rule matters - without it this check fails on 24.6% of ids.
    dlg = [i['message'] for s in good
           for i in s['instructions'] if i['op'] == 0x0F]
    bad = sum(1 for m in dlg
              if m['index'] >= (banks_story[m['bank']].get('count', 0)
                                if m['bank'] < len(banks_story) else 0))
    check("dialogue ids outside their resolved bank", bad, 0)
    print(f"    opcode 0x0F used {len(dlg)} times,"
          f" {sum(1 for m in dlg if m['bank'] == arc['shared_bank'])} in the"
          f" shared bank {arc['shared_bank']}; {bad} id out of range"
          f" (permuted baseline 11.4%)")
    results['cutscenes'] = (arc['groups'], len(good))

    # ---- 11. text codec -------------------------------------------------
    # Reading the dialogue was never the hard part; writing it back is.  This
    # stage checks the codec is an exact inverse on the real archive, because
    # an encoder that is close enough corrupts a message the first time it is
    # used and nothing notices until the game is on screen.
    stage(11, "text codec: dialogue out and back again")
    from ffta.strings.dialogue import editable, encode
    from ffta.strings import textcodec as tc
    # the figures below are for the two archives; dump() adds the battle
    # lines and the other banks (textbanks.py)
    recs = [e for e in editable(rom) if e['archive'] in ('config', 'story')]
    check("messages the codec will rewrite", len(recs), 2874)
    check("messages that do not re-encode to their own bytes",
          sum(1 for e in recs
              if encode(e['text'], 0) != e['payload'][:e['used']]), 0)
    check("messages using a glyph bank above 0",
          sum(1 for e in recs
              if any(t[0] == 'glyph' and t[1] >= 0x100 for t in e['tokens'])),
          873)
    named = sum(1 for e in recs
                if any(t[0] == 'glyph' for t in e['tokens'])
                and all(t[1] in tc.CHARS
                        for t in e['tokens'] if t[0] == 'glyph'))
    check("messages whose every glyph has a name", named, 2296)
    os.makedirs("assets/text", exist_ok=True)
    from ffta.strings.dialogue import dump as dump_dialogue
    dump_dialogue(rom, "assets/text/dialogue.txt")
    print(f"    {len(recs)} messages -> assets/text/dialogue.txt"
          f" ({named} fully named, the rest carry {{bank:code}} escapes)")
    results['text'] = (len(recs), named)

    # ---- 12. script assembler ------------------------------------------
    # The same argument as stage 11, for cutscene code instead of prose: an
    # assembler that is only nearly exact corrupts a script the first time it
    # is rebuilt.  Extents come from the pointers, so this also re-proves that
    # nothing is lost past a script's first 0x02.
    stage(12, "script assembler: cutscene bytes out and back again")
    from ffta.scene import scriptasm as sa
    lens = sa.lengths(rom)
    check("opcodes in the ROM dispatch table", len(lens), 114)
    check("named operand layouts disagreeing with the ROM width",
          0 if sa.check_spec(lens) else 1, 0)
    uniq = {}
    for sc in raw_scripts(rom):
        uniq.setdefault(sc['addr'], sc['bytes'])
    check("distinct script extents", len(uniq), 213)
    check("extents where loads(dumps(x)) != x",
          sum(1 for b in uniq.values()
              if sa.loads(sa.dumps(b, lens), lens) != b), 0)
    kinds = collections.Counter()
    for b in uniq.values():
        for it in sa.items(b, lens):
            kinds['raw' if it[0] == 'raw'
                  else ('named' if it[1] in sa.OPERANDS else 'other')] += 1
    tot = sum(kinds.values())
    check("instructions decoded from the archive", tot, 34505)
    check("instructions written under a name", kinds['named'], 34415)
    os.makedirs('assets/scripts', exist_ok=True)
    with open('assets/scripts/cutscenes.txt', 'w', encoding='utf-8',
              newline='\n') as f:
        f.write(sa.dump_archive(rom))
    print(f"    {len(uniq)} extents, {tot} instructions"
          f" ({100 * kinds['named'] / tot:.1f}% named,"
          f" {kinds['raw']} loose bytes) -> assets/scripts/cutscenes.txt")
    results['scriptasm'] = (len(uniq), kinds['named'])

    stage(13, "dialogue archive: take it apart and pack it back")
    from ffta.strings import dlgarc
    dbase = dlgarc.archive_base(rom)
    check("the literal 0x08009A88 still points at the archive",
          '0x%08X' % dbase, '0x%08X' % dlgarc.BASE)
    top = dlgarc.bank_offsets(rom, dbase)
    bl = dlgarc.banks(rom, dbase)
    check("bank slots", len(top), 63)
    check("distinct banks behind them", len(bl), 54)
    check("bank offsets that are even but not 4-aligned",
          sum(1 for o in top if o % 4), 9)
    eslots = edup = esent = 0
    for _, blob in bl:
        sl, _ = dlgarc.entries(blob)
        eslots += len(sl)
        edup += len(sl) - len(set(sl))
        esent += sum(1 for s in sl if s == dlgarc.SENTINEL)
    check("entry slots", eslots, 4028)
    check("entry slots repeating an offset", edup, 1471)
    check("unused slots marked 0xFFFF", esent, 56)
    block, rep = dlgarc.rebuild(rom, dbase)
    check("an unedited rebuild differs from the original by",
          sum(1 for a, c in zip(block, dlgarc.verbatim(rom, dbase)) if a != c), 0)
    check("bytes an unedited rebuild produces", len(block), 361708)
    # a longer entry must move every later offset and nothing earlier
    sl, ent = dlgarc.entries(dict(bl)[top[1]])
    grown, _ = dlgarc.rebuild(rom, dbase,
                              edits={(1, 5): ent[sl[5]] + b'\x80\xb0' * 8})
    check("16 bytes added grow the archive by", len(grown) - len(block), 16)
    newtop = [struct.unpack_from('<I', grown, i * 4)[0] for i in range(len(top))]
    check("banks that shifted by anything other than 0 or 16",
          sum(1 for n, o in zip(newtop, top) if n - o not in (0, 16)), 0)
    print(f"    {len(top)} bank slots over {len(bl)} banks, {eslots} entry"
          f" slots; rebuild is byte-exact and grows only where asked")
    results['dlgarc'] = (len(top), len(bl), eslots)

    stage(14, "character portraits")
    from ffta.core import arcfmt
    from ffta.gfx import portraits as pt
    arc = arcfmt.OffsetArchive(rom, pt.PORTRAITS)
    check("the portrait archive still passes its own check",
          arc.check() or "ok", "ok")
    check("portrait entries", arc.count, 103)
    sizes, lo, hi = [], 255, 0
    for i in range(arc.count):
        tiles, ntiles, _ = pt.portrait_tiles(rom, arc, i)
        sizes.append(len(tiles))
        nz = [b for b in tiles if b]
        if nz:
            lo, hi = min(lo, min(nz)), max(hi, max(nz))
    check("entries whose size is a whole number of 8bpp tiles",
          sum(1 for z in sizes if z % 64 == 0), 103)
    check("decompressed bytes", sum(sizes), 353536)
    frames = arcfmt.OffsetArchive(rom, pt.FRAMES)
    check("the frame archive at 0x08417F88 passes its own check",
          frames.check() or "ok", "ok")
    check("frame entries, one per portrait", frames.count, 103)
    spr = []
    dims = {}
    for i in range(frames.count):
        f = pt.frame(rom, frames.entry_offset(i))
        spr.append(len(f))
        x0 = min(s['x'] for s in f); y0 = min(s['y'] for s in f)
        w = max(s['x'] + s['w'] for s in f) - x0
        h = max(s['y'] + s['h'] for s in f) - y0
        dims[i] = (w, h)
    check("sprites over all 103 frames", sum(spr), 576)
    check("frames of one sprite only", sum(1 for n in spr if n == 1), 4)
    check("sprites that are 8bpp out of palette bank 0",
          sum(1 for i in range(frames.count)
              for s in pt.frame(rom, frames.entry_offset(i))
              if s['bpp8'] and not s['palbank']), 576)
    # Portrait 58 is the control: it shipped as 32 px wide with blank bands
    # through the face, and the frame says what it really is.
    check("portrait 58 is", '%dx%d' % dims[58], '64x64')
    # And 97 is the one no measured width ever resolved.
    check("portrait 97 is", '%dx%d' % dims[97], '64x88')
    check("distinct portrait sizes", len(set(dims.values())), 19)
    short = 0
    for i in range(frames.count):
        tiles, _, _ = pt.portrait_tiles(rom, arc, i)
        f = pt.frame(rom, frames.entry_offset(i))
        need = max(s['tile'] * 32 + (s['w'] // 8) * (s['h'] // 8) * 64
                   for s in f)
        short += need > len(tiles)
    check("frames asking for tiles their entry does not hold", short, 0)
    check("lowest palette index used", '0x%02X' % lo, '0x61')
    check("highest palette index used", '0x%02X' % hi, '0x90')
    chars = pt.character_records(rom)
    check("character records naming a portrait", len(chars), 93)
    check("distinct portraits they name", len(set(c['portrait'] for c in chars)), 48)
    jobs = pt.job_records(rom)
    check("job records", len(jobs), 116)
    jp = set(j['portrait'] for j in jobs)
    cp = set(c['portrait'] for c in chars)
    check("distinct portraits the jobs name", len(jp), 56)
    check("portraits only the jobs name", len(jp - cp), 55)
    check("portraits the two tables name between them", len(jp | cp), 103)
    a7 = arcfmt.find_a7(rom)
    check("'A7' archives that pass their own check", len(a7), 37)
    # The palette codec copies from a static dictionary, so a bare read of an
    # entry looks almost right on the all-literal ones. Count them, because a
    # regression here would show up as colour that is wrong only in places.
    dec = naive = 0
    for a in a7:
        _, _, plen, _ = a.codebook()
        for i in range(a.count):
            body = a.decode(i)
            dec += len(body) == plen
            naive += a.entry(i)[1:1 + plen] == body
    # Every entry has to stop exactly on the length its codebook declares.
    # 1,859 independent streams doing that is the evidence the codec is right.
    check("'A7' entries that decode to their codebook's length", dec, 1859)
    check("of those, the ones a bare read would also get right", naive, 96)
    pdec = pnaive = 0
    for addr in pt.PAL_ARCHIVES.values():
        a = arcfmt.A7Archive(rom, addr)
        _, _, plen, _ = a.codebook()
        for i in range(a.count):
            body = a.decode(i)
            pdec += len(body) == plen
            pnaive += a.entry(i)[1:1 + plen] == body
    check("palette entries, all 96 bytes = 48 colours", pdec, 495)
    check("palettes a bare read would get right", pnaive, 52)
    print(f"    103 portraits, 48x56 to 64x104, 8bpp -> assets/portraits/"
          f" (run ffta/gfx/portraits.py for the PNGs)")
    results['portraits'] = (arc.count, len(chars))

    # ---- 15. the pointers that pin the two fixed-stride tables -----------
    # The archives hang off one literal each, which is why relocating them is
    # a one-word patch.  These two do not, and the count is the whole reason
    # they were the last thing left: every pointer has to move together.
    stage(15, "pointers into the encounter table and the map archive")
    from ffta.core import literals
    from ffta.core.build import TABLES as _T
    for name, want_base, want_in in (('encounters', 27, 4), ('maps', 29, 0)):
        sp = _T[name]
        at_base, inside, rejected = literals.table_pointers(
            rom, sp['base'], sp['stride'], sp['records'])
        check(f"{name}: literals holding the base", len(at_base), want_base)
        check(f"{name}: literals pointing inside it", len(inside), want_in)
        # A word that merely holds the value is not a pointer.  Reporting the
        # rejects keeps the word scan and the load scan from drifting apart
        # silently; today they agree exactly.
        check(f"{name}: words in range no PC-relative load reaches",
              len(rejected), 0)
    sp = _T['encounters']
    enc_in = sorted({(v - sp['base']) // sp['stride']
                     for _, v, _ in literals.table_pointers(
                         rom, sp['base'], sp['stride'], sp['records'])[1]})
    check("the interior encounter pointers name records", enc_in, [1, 29])
    # Slot 0 of the encounter table is not a dummy record: it is coordinate
    # data that the last three encounters point into.
    from ffta.battle import encounters as _en
    slot0 = sum(1 for i in range(1, 443)
                for f in (0x04, 0x10, 0x1C)
                if sp['base'] <= _en._ptr(rom, sp['base'] + i * sp['stride'] + f)
                < sp['base'] + sp['stride'])
    check("pointers landing in the 0x28 bytes before record 1", slot0, 5)
    check("pointers landing inside records 1..442",
          sum(1 for i in range(1, 443)
              for f in (0x04, 0x10, 0x1C)
              if sp['base'] + sp['stride']
              <= _en._ptr(rom, sp['base'] + i * sp['stride'] + f)
              < sp['base'] + 443 * sp['stride']), 0)
    # 442 and 162 as bound checks: there are none.  This is what says a
    # longer table is possible at all.
    code = rom[:0x08200000 - 0x08000000]
    check("the constant 442 anywhere in the code region as a word",
          sum(1 for o in range(0, len(code) - 3, 4)
              if struct.unpack_from('<I', code, o)[0] == 442), 0)
    # 442 cannot be an 8-bit Thumb immediate, so a bound check would have to
    # build it. 442 = 0xDD << 1, so `movs rN,#0xDD; lsls rN,rN,#1` is the one
    # cheap way; count those pairs anywhere in the code.
    built = 0
    for o in range(0, len(code) - 3, 2):
        h0, h1 = struct.unpack_from('<HH', code, o)
        if (h0 & 0xF8FF) == 0x20DD and (h1 & 0xF83F) == 0x0040 \
                and ((h1 >> 6) & 0x1F) == 1 and (h0 >> 8 & 7) == (h1 & 7):
            built += 1
    check("`movs rN,#0xDD; lsls rN,rN,#1` (the cheap way to make 442)",
          built, 0)
    print("    31 pointers pin the encounter table, 29 the map archive;"
          " neither index is bounds-checked")
    results['tables'] = (31, 29)

    stage(16, "unit battle sprites")
    from ffta.gfx import sprites as sp
    b = sp.bases(rom)
    check("the sprite index pointer at 0x0802102C", '0x%08X' % b['index'], '0x08390E44')
    check("the tile base at 0x08021048", '0x%08X' % b['tiles'], '0x0869B89C')
    check("the OAM base at 0x08021050", '0x%08X' % b['oam'], '0x08852E7C')
    check("the unit palette table at 0x080CBA80", '0x%08X' % b['palettes'], '0x08419D60')
    sets = sp.sprite_sets(rom, b)
    check("sprite sets", len(sets), 248)
    nact = nframe = bad = 0
    aligned = 0
    for st in sets:
        for anim in st['actions']:
            if anim is None:
                continue
            nact += 1
            for tiles, oam in sp.frames_of(rom, b, anim):
                nframe += 1
                aligned += (tiles - b['tiles']) % 32 == 0
                try:
                    sp.frame_sprites(rom, oam)
                except (ValueError, IndexError):
                    bad += 1

    check("actions that have an animation", nact, 5917)
    check("frames in total", nframe, 34714)
    # Every frame that shows a picture has a tile offset that is a whole number
    # of 4bpp tiles. The 401 that break it are exactly the 401 with no readable
    # OAM list: frame command 6 (blank) and 8 (event), not junk.
    check("frames whose tile offset is a whole 4bpp tile", aligned, 34313)
    check("frames whose OAM list the hardware would refuse", bad, 401)
    check("and those two are the same frames", aligned + bad, 34714)
    who = sp.users(rom)
    check("sprite sets named by jobs, units, items and the frog status",
          len(who), 243)
    check("of those, ids that are a real sprite set",
          sum(1 for k in who if k < len(sets)), 243)
    print("    248 sprite sets, %d frames -> assets/sprites/"
          " (run ffta/gfx/sprites.py for the PNGs)" % nframe)
    results['sprites'] = (len(sets), nframe)

    stage(17, "MP2K audio: songs, voice groups and samples")
    from ffta.sound import audio as AU
    os.makedirs('assets/audio', exist_ok=True)
    songs = AU.songs(rom)
    real = [s for s in songs if s['header']]
    check("the song table at 0x0814BB48 holds 640 slots", len(songs), 640)
    check("slots that hold a real song header", len(real), 454)
    roots = sorted({s['header']['voicegroup'] for s in real})
    check("voice groups the songs name", len(roots), 4)
    vgroups = AU.walk_groups(rom, roots)
    check("voice groups in all, sub-groups included", len(vgroups), 5)
    check("voices, over every group",
          sum(g['count'] for g in vgroups.values()), 499)
    bad = sum(1 for g in vgroups.values() for v in g['voices']
              if v['type'] not in AU.TYPES)
    check("voices of a type this ROM does not use", bad, 0)
    samples = {}
    for g in vgroups.values():
        for v in g['voices']:
            if v['type'] in AU.PCM:
                sm = AU.sample(rom, v['a'])
                if sm:
                    samples.setdefault(v['a'], sm)
    check("distinct PCM samples", len(samples), 285)
    # Samples are laid end to end, aligned to 4. That makes the reading
    # self-checking: every boundary must land within the padding.
    addrs = sorted(samples)
    gaps = [b - (a + 16 + samples[a]['length'])
            for a, b in zip(addrs, addrs[1:])]
    check("sample boundaries 1 to 4 bytes apart",
          sum(1 for g in gaps if 1 <= g <= 4), len(gaps))
    check("boundaries that are not", sum(1 for g in gaps if not 1 <= g <= 4), 0)
    pcm = sum(s['length'] for s in samples.values())
    span = addrs[-1] + 16 + samples[addrs[-1]]['length'] - addrs[0]
    check("PCM bytes", pcm, 1987587)
    check("percent of the sample region accounted for",
          round(100 * (pcm + 16 * len(addrs)) / span, 2), 99.96)
    check("samples that loop", sum(1 for s in samples.values() if s['looped']),
          133)
    print(f"    {len(real)} songs, {len(vgroups)} voice groups, "
          f"{len(samples)} samples -> assets/audio/")
    results['audio'] = (len(real), len(samples))

    stage(18, "script audio ids -> song slots (opcodes 0x4B and 0x4C)")
    from ffta.sound import songmap as SM
    # The proof is two words of the ROM. Both sound-driver entry points load
    # the song table address from their own literal pool and shift the id left
    # by 3 - one 8-byte slot - so the id IS the slot index. If either literal
    # ever reads something else the whole mapping below is void, which is why
    # these are checked first and by value.
    lit = SM.table_literals(rom)
    check("func_08141570's literal pool holds the song table",
          '0x%08X' % lit['sound'], '0x0814BB48')
    check("m4aSongNumStart's (func_081451C0) literal holds the same",
          '0x%08X' % lit['bgm'], '0x0814BB48')
    check("and gMPlayTable sits 0x24 below it",
          '0x%08X' % lit['mplay'], '0x0814BB24')
    mp = SM.mplay_table(rom)
    check("MusicPlayerInfo records between gMPlayTable and the song table",
          len(mp), 3)
    check("their max-track counts", [m['max_tracks'] for m in mp], [16, 6, 3])
    d = SM.summarise(rom)
    live, bgm, sound = d['live'], d['bgm'], d['sound']
    # The song table's `player` field cuts the 454 live slots into three clean
    # bands, and that is what makes the operand test below have any power.
    check("live slots on player 0 (music)", d['players'][0], 45)
    check("live slots on player 1 (sound A)", d['players'][1], 327)
    check("live slots on player 2 (sound B)", d['players'][2], 82)
    nb = sum(len(v) for v in bgm.values())
    ndef = sum(1 for u in d['uses'] if u['clean'] and u['op'] == SM.BGM_OP
               and u['id'] == SM.BGM_DEFAULT)
    check("opcode 0x4B uses with an explicit id", nb, 166)
    check("opcode 0x4B uses of 0xFF (take the encounter's default)", ndef, 16)
    check("distinct BGM ids", len(bgm), 29)
    check("lowest and highest BGM id", [min(bgm), max(bgm)], [11, 48])
    # Taking id as the slot index, every BGM id must land on a live slot that
    # the music player owns. Only 45 of 640 slots are that, so 29 for 29 is
    # 0.0703**29 by chance - about 4e-34.
    check("BGM ids that land on a live slot",
          sum(1 for i in bgm if i in live), 29)
    check("BGM ids that land on a player-0 slot",
          sum(1 for i in bgm if i in live and live[i]['player'] == 0), 29)
    ns = sum(len(v) for v in sound.values())
    check("opcode 0x4C uses", ns, 258)
    check("distinct sound ids", len(sound), 44)
    check("lowest and highest sound id", [min(sound), max(sound)], [122, 639])
    check("sound ids that land on a live slot",
          sum(1 for i in sound if i in live), 44)
    check("sound ids that land on a slot the music player does not own",
          sum(1 for i in sound if i in live and live[i]['player'] != 0), 44)
    # id 600 sits on the bottom edge of the 600..639 sound band and slot 599 is
    # dead, so a -1 bias is excluded by the data as well as by the code.
    check("slot 599, one below the lowest sound id, is dead", 599 in live, False)
    # A third, independent source of ids into the same table: the encounter
    # record's default-BGM field, which 0x4B reads when its operand is 0xFF.
    enc = SM.encounter_bgm(rom)
    check("distinct encounter default-BGM values", len(enc), 10)
    check("of those, values on a live player-0 slot",
          sum(1 for v in enc if v in live and live[v]['player'] == 0), 10)
    # And a fourth: ids compiled straight into calls to the BGM entry point.
    cb = SM.code_bgm(rom)
    check("distinct ids compiled into calls to func_081416DC", len(cb), 7)
    check("call sites those account for", sum(len(v) for v in cb.values()), 21)
    check("of those ids, ones on a live player-0 slot",
          sum(1 for i in cb if i in live and live[i]['player'] == 0), 7)
    path = SM.write(rom, 'assets/audio', d=d, lit=lit, enc=enc, cb=cb)
    print(f"    slot = id, no offset and no indirection table -> {path}")
    results['songmap'] = (len(bgm), len(sound))

    stage(19, "map record fields: offset, address, scalar or zero")
    from ffta.field import mapfields as MF
    mf_counts, mf_verdicts, mf_tally = MF.summary(rom)
    # Every word of the 0x58-byte record put in exactly one class. The classes
    # are what build.relocate_table('maps') needs: a base-relative word has to
    # be adjusted when the table moves, an absolute one must not be touched.
    check("words of the record classified", sum(mf_tally.values()), MF.WORDS)
    check("base-relative words", mf_tally['base-relative'], 13)
    check("absolute-address words", mf_tally['absolute'], 4)
    check("small-scalar words", mf_tally['scalar'], 1)
    check("always-zero words", mf_tally['zero'], 4)
    check("still-ambiguous words", mf_tally['ambiguous'], 0)
    # The evidence behind those verdicts, counted per record: how many of the
    # 162 records decode through this repo's own readers at base+word.
    base_ev = sum(mf_counts[f][MF.BASE] for f, _, _ in MF.FIELDS)
    vram_ev = sum(mf_counts[f]['absolute:VRAM'] for f, _, _ in MF.FIELDS)
    check("record-fields that decode as their resource at base+offset", base_ev, 1004)
    check("record-fields holding an object-VRAM address", vram_ev, 97)
    check("maps with animation 0 set", mf_counts[0x14][MF.BASE], 83)
    check("maps with any of the four extra animation slots set",
          mf_counts[0x20][MF.BASE], 6)
    check("animation slot 3 used by any map",
          mf_counts[0x2C][MF.BASE] + mf_counts[0x3C][MF.BASE]
          + mf_counts[0x4C]['absolute:VRAM'], 0)
    check("records whose layer_data_offset (0x50) is non-zero",
          COUNT - mf_counts[0x50][MF.ZERO], 0)
    # The control. One shifted pointer at a time is not enough - a tile
    # resource shifted by 4 still decodes 80 times - so the whole table is slid
    # half a record out of phase, which makes every word read a real offset of
    # the wrong kind. If these readers were only recognising "a plausible
    # number", this count would not move.
    mf_decoy = MF.classify(MF.decoy(rom))
    decoy_ev = sum(mf_decoy[f][MF.BASE] for f, _, k in MF.FIELDS
                   if k in MF.DECODERS)
    check("the same decode on a table slid 0x2C out of phase", decoy_ev, 0)
    # Bytes 0x54..0x57: four u8 fields, no address among them.
    ib = MF.index_bytes(rom)
    check("maps where alternate (0x55) == normal (0x54) + 16",
          sum(1 for b in ib if b[1] == b[0] + 16), 157)
    check("maps whose palette_index (0x56) is 0xFF",
          sum(1 for b in ib if b[2] == 0xFF), 5)
    check("distinct palette_index values, 0xFF included",
          len(set(b[2] for b in ib)), 158)
    check("entries in the two tables palette_index indexes",
          sorted(MF.alt_palette_tables(rom).values()), [158, 158])
    check("maps whose byte 0x57 is non-zero", sum(1 for b in ib if b[3]), 0)
    rewrite = MF.rewrite_set(mf_verdicts)
    check("words a relocation must rewrite", len(rewrite), 16)
    print("    relative=" + repr(tuple('0x%02X' % f for f in rewrite)))
    results['mapfields'] = (mf_tally['base-relative'], mf_tally['ambiguous'])

    # Both tools carry their own checks and shifted controls, and write their
    # dumps under assets/; only the verdict is repeated here.
    for n, tool, what in ((20, 'ffta.gamedata.jobs', 'job table'),
                          (21, 'ffta.gamedata.abilities', 'abilities, effects, learn lists'),
                          (22, 'ffta.gamedata.items', 'items and weapons'),
                          (23, 'ffta.gamedata.missions', 'missions'),
                          (24, 'ffta.gamedata.specials', 'special units and recruit pools'),
                          (25, 'ffta.gamedata.worldmap', 'world map'),
                          (26, 'ffta.battle.laws', 'laws and law cards')):
        stage(n, what)
        run = subprocess.run(
            [sys.executable, '-m', tool, rom_path],
            capture_output=True, text=True)
        check("%s exit code" % tool, run.returncode, 0)

    print("\n" + "=" * 62)
    if failures:
        print(f"FINISHED WITH {len(failures)} DIVERGENCE(S) from the known-good run:")
        for f in failures:
            print(f"  - {f}")
        print("\nSee docs/formats.md; a divergence usually means a different ROM")
        print("revision or an edited assets/ directory, not a bug in these scripts.")
        return 1
    print("All stages reproduced the known-good figures.")
    print("Output is in assets/ - see docs/formats.md for what each file is.")
    return 0


if __name__ == '__main__':
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
