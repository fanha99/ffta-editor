#!/usr/bin/env python3
"""MP2K audio: the song table, its voice groups, and the PCM samples.

FFTA uses Nintendo's M4A/MP2K sound driver, the one every other GBA game from
a Japanese publisher uses, so none of this format is FFTA's own. What is
FFTA's own is where the table sits, and that came from the community editor
in other/ - its VG Music Studio config names the song table for this ROM by
game code (AFXE_00: SongTableOffsets 0x14BB48, SongTableSizes 640). Verified
here against the cartridge; see docs/formats/audio.md.

Song table, at 0x0814BB48, 640 entries of 8 bytes:

    u32 header      pointer to the song header, or junk for an unused slot
    u16 player      which of the driver's players owns it
    u16 reserved

Song header:

    u8  tracks      1..16
    u8  blocks
    u8  priority
    u8  reverb
    u32 voicegroup
    u32 track[tracks]

Voice group: 12 bytes a voice, at most 128 of them. The driver indexes a
group by the program number a track asks for, so nothing in the ROM states a
group's length. The four groups the songs name sit 117, 128 and 127 voices
apart, so reading a flat 128 walks off the end of the first and third into
the next group's bytes - which is how a voice of "type 0x57" appeared here
once. Each group is cut three ways: at the next group's address, at 128, and
at the first slot whose type byte is not one this ROM uses. The third cut is
what ends the last group, at 127 voices: slot 127 would read 0x57575757, the
head of a lookup table that sits between the groups and the song table.

    u8  type        0x00/0x08 PCM, 0x01..0x04 the GB channels,
                    0x40 keysplit, 0x80 percussion
    u8  base_key
    u8  pan / sweep
    u8  (type-dependent)
    u32 a           PCM: the sample. keysplit/percussion: a sub-group.
    u32 b           PCM: ADSR, one byte each. keysplit: the key table.

A PCM sample is a header then signed 8-bit data. Samples sit one after
another, aligned to 4, so reading them right is self-checking: 283 of the
284 boundaries come out 1 to 4 bytes apart.

    u32 flags       bit30 set = looped
    u32 pitch       the sample rate times 1024
    u32 loop_start
    u32 length
    s8  data[length]

Samples are written as WAV with the sign flipped, because 8-bit WAV is
unsigned and 8-bit GBA PCM is signed. Nothing resamples: the rate in the WAV
header is the ROM's own pitch/1024, so a player reproduces the pitch the
driver would at base_key.

What this does not do: the track event streams are not decoded, so there is
no MIDI here and no way to rebuild a song. The inventory is the point - 454
of the 640 slots hold a real song, and a campaign that wants to pick music
needs the index, not the notes.
"""
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from arcfmt import BASE

SONG_TABLE = 0x0814BB48
SONG_COUNT = 640
VOICES = 128
VOICE_REC = 12
OUT = 'assets/audio'

PCM = (0x00, 0x08)
KEYSPLIT, PERCUSSION = 0x40, 0x80
GB_CHANNEL = (0x01, 0x02, 0x03, 0x04)
#: The types this ROM uses. A group ends at the first slot that is not one of
#: them: the last group's 128th slot reads 0x57575757575757575757, which is
#: the head of a lookup table, not a voice.
TYPES = PCM + GB_CHANNEL + (KEYSPLIT, PERCUSSION)


def _u32(rom, a):
    return struct.unpack_from('<I', rom, a - BASE)[0]


def _u16(rom, a):
    return struct.unpack_from('<H', rom, a - BASE)[0]


def in_rom(rom, a):
    return 0x08000000 <= a < 0x08000000 + len(rom)


def song_header(rom, addr):
    """The header at `addr`, or None if it is not one."""
    if not in_rom(rom, addr) or addr - BASE + 8 > len(rom):
        return None
    o = addr - BASE
    tracks, blocks, priority, reverb = rom[o:o + 4]
    if not 1 <= tracks <= 16:
        return None
    vg = _u32(rom, addr + 4)
    if not in_rom(rom, vg):
        return None
    trk = []
    for i in range(tracks):
        p = _u32(rom, addr + 8 + 4 * i)
        if not in_rom(rom, p):
            return None
        trk.append(p)
    return {'addr': addr, 'tracks': tracks, 'blocks': blocks,
            'priority': priority, 'reverb': reverb, 'voicegroup': vg,
            'track': trk}


def songs(rom):
    """All 640 slots; `header` is None where the slot is unused."""
    out = []
    for i in range(SONG_COUNT):
        e = SONG_TABLE + 8 * i
        out.append({'index': i, 'player': _u16(rom, e + 4),
                    'header': song_header(rom, _u32(rom, e))})
    return out


def sample(rom, addr):
    """The PCM sample at `addr`, or None if the header does not read as one."""
    if not in_rom(rom, addr) or addr - BASE + 16 > len(rom):
        return None
    flags, pitch, loop_start, length = struct.unpack_from('<4I', rom,
                                                          addr - BASE)
    rate = pitch // 1024
    # No ceiling on the rate. There was one here, 48 kHz, on the reasoning
    # that nothing plays faster - and it quietly dropped 11 samples whose
    # field reads 50 kHz to 176.4 kHz, four of which named voices point
    # straight at. The driver pitch-shifts from this value rather than
    # playing at it, so a high number is not a contradiction; 176400 is
    # 44100 x 4 exactly. A filter that encodes what seems reasonable instead
    # of what the format requires hides data and invents gaps: with this one
    # in place the sample region looked 89.5% accounted for, with four holes
    # that were not holes.
    if not (1 <= length <= 1 << 20) or rate < 1:
        return None
    if addr - BASE + 16 + length > len(rom):
        return None
    if loop_start > length:
        return None
    return {'addr': addr, 'looped': bool(flags & 0x40000000), 'rate': rate,
            'loop_start': loop_start, 'length': length,
            'data': addr - BASE + 16}


def voice_group(rom, addr, limit=VOICES):
    """Up to `limit` voices, which the caller cuts at the next group."""
    voices = []
    for i in range(min(limit, VOICES)):
        o = addr - BASE + i * VOICE_REC
        if o + VOICE_REC > len(rom):
            break
        v = rom[o:o + VOICE_REC]
        if v[0] not in TYPES:
            break
        a, b = struct.unpack_from('<2I', v, 4)
        voices.append({'slot': i, 'type': v[0], 'base_key': v[1],
                       'pan': v[2], 'byte3': v[3], 'a': a, 'b': b})
    return {'addr': addr, 'voices': voices, 'count': len(voices)}


def walk_groups(rom, roots):
    """Every voice group reachable from `roots`, sub-groups included.

    Two passes, because a group's length is only knowable once every group
    address is: the first pass collects addresses with a flat 128-voice read,
    the second re-reads each cut at its neighbour.
    """
    addrs, queue = set(), list(roots)
    while queue:
        a = queue.pop()
        if a in addrs or not in_rom(rom, a):
            continue
        addrs.add(a)
        for v in voice_group(rom, a)['voices']:
            if v['type'] in (KEYSPLIT, PERCUSSION) and in_rom(rom, v['a']):
                queue.append(v['a'])

    order = sorted(addrs)
    out = {}
    for i, a in enumerate(order):
        nxt = order[i + 1] if i + 1 < len(order) else a + VOICES * VOICE_REC
        out[a] = voice_group(rom, a, (nxt - a) // VOICE_REC)
    return out


def wav(path, rom, s):
    """8-bit mono WAV. GBA PCM is signed, WAV's 8-bit form is not."""
    raw = rom[s['data']:s['data'] + s['length']]
    pcm = bytes((b + 128) & 0xFF for b in raw)
    n = len(pcm)
    with open(path, 'wb') as f:
        f.write(b'RIFF' + struct.pack('<I', 36 + n) + b'WAVE')
        f.write(b'fmt ' + struct.pack('<IHHIIHH', 16, 1, 1, s['rate'],
                                      s['rate'], 1, 8))
        f.write(b'data' + struct.pack('<I', n) + pcm)


def main():
    rom = open(sys.argv[1], 'rb').read()
    out_dir = sys.argv[2] if len(sys.argv) > 2 else OUT
    os.makedirs(out_dir, exist_ok=True)

    sl = songs(rom)
    real = [s for s in sl if s['header']]
    print('song table @ 0x%08X: %d slots, %d hold a song'
          % (SONG_TABLE, SONG_COUNT, len(real)))
    roots = sorted({s['header']['voicegroup'] for s in real})
    print('  voice groups named by a song: %d  %s'
          % (len(roots), ' '.join('0x%08X' % a for a in roots)))

    groups = walk_groups(rom, roots)
    print('  voice groups reachable in all, sub-groups included: %d' % len(groups))
    for a in sorted(groups):
        print('     0x%08X  %3d voices' % (a, groups[a]['count']))

    kinds = {}
    sample_addrs = {}
    for a, g in groups.items():
        for v in g['voices']:
            kinds[v['type']] = kinds.get(v['type'], 0) + 1
            if v['type'] in PCM:
                s = sample(rom, v['a'])
                if s:
                    sample_addrs.setdefault(v['a'], s)
    print('  voice types: %s' % ', '.join(
        '0x%02X x%d' % (k, n) for k, n in sorted(kinds.items())))
    print('  distinct PCM samples: %d' % len(sample_addrs))

    written = 0
    total = 0
    for a, s in sorted(sample_addrs.items()):
        wav(os.path.join(out_dir, 'sample_%08X.wav' % a), rom, s)
        written += 1
        total += s['length']
    print('  written: %d WAV, %s of PCM' % (written, '%.2f MiB' % (total / 2 ** 20)))

    index = {
        'song_table': '0x%08X' % SONG_TABLE,
        'slots': SONG_COUNT,
        'songs': [{'index': s['index'], 'player': s['player'],
                   'header': '0x%08X' % s['header']['addr'],
                   'tracks': s['header']['tracks'],
                   'priority': s['header']['priority'],
                   'reverb': s['header']['reverb'],
                   'voicegroup': '0x%08X' % s['header']['voicegroup']}
                  for s in real],
        'voice_groups': {'0x%08X' % a: [  # noqa: E501
            {'slot': v['slot'], 'type': v['type'], 'base_key': v['base_key'],
             'a': '0x%08X' % v['a'], 'b': '0x%08X' % v['b']}
            for v in g['voices'] if v['type']]
            for a, g in sorted(groups.items())},
        'samples': [{'addr': '0x%08X' % a, 'file': 'sample_%08X.wav' % a,
                     'rate': s['rate'], 'length': s['length'],
                     'looped': s['looped'], 'loop_start': s['loop_start']}
                    for a, s in sorted(sample_addrs.items())],
    }
    json.dump(index, open(os.path.join(out_dir, 'index.json'), 'w'), indent=1)
    return 0


if __name__ == '__main__':
    sys.exit(main())
