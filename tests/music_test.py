#!/usr/bin/env python3
"""MIDI into a song slot (tools/midisong.py).

    python tests/music_test.py [--boot]

The tune is made up here.  --boot plays it as the opening scene's music and
reads the game's music player from RAM: it must be at our header, running, and
inside our tracks.
"""
import struct
import sys
from concurrent.futures import ThreadPoolExecutor

import testlib as t

import audio
import midisong
import savefile
import tracks as T
import worldmap_data_boot as wm
from build import ARENA, ARENA_END, B, RomBuilder

SLOT = 24                               # the opening's music
PLAYER = 0x0200F2A0                     # MusicPlayerInfo of player 0


def varlen(n):
    out = [n & 0x7F]
    while n > 0x7F:
        n >>= 7
        out.insert(0, n & 0x7F | 0x80)
    return bytes(out)


def midi(path, tracks, division=96):
    """tracks: [[(tick, bytes of one event)]]."""
    out = b'MThd' + struct.pack('>IHHH', 6, 1, len(tracks), division)
    for events in tracks:
        body, now = b'', 0
        for tick, data in sorted(events, key=lambda e: e[0]):
            body += varlen(tick - now) + data
            now = tick
        body += b'\x00\xff\x2f\x00'
        out += b'MTrk' + struct.pack('>I', len(body)) + body
    with open(path, 'wb') as f:
        f.write(out)


def note(tick, length, key, velocity=100, ch=0):
    return [(tick, bytes([0x90 | ch, key, velocity])),
            (tick + length, bytes([0x80 | ch, key, 0]))]


def tune(path, voice):
    """Eight rising and falling notes over two long ones, at 100 bpm."""
    top = [(0, b'\xff\x51\x03' + (600000).to_bytes(3, 'big')),
           (0, bytes([0xC0, voice])), (0, bytes([0xB0, 7, 110]))]
    for i, key in enumerate((60, 63, 67, 70, 72, 70, 67, 63)):
        top += note(i * 96, 90, key)
    low = [(0, bytes([0xC1, voice])), (0, bytes([0xB1, 10, 40]))]
    low += note(0, 384, 36, ch=1) + note(384, 384, 43, ch=1)
    midi(path, [top, low])


def song_of(rom, slot):
    address = struct.unpack_from('<I', rom, audio.SONG_TABLE - B + 8 * slot)[0]
    return audio.song_header(rom, address)


def read_track(rom, start):
    """(notes as (clock, key, velocity, length), clocks in all, events)."""
    clock, notes, ties, events = 0, [], {}, list(T.events(rom, start))
    for _, name, args in events:
        if name == 'wait':
            clock += args[0]
        elif name == 'note':
            gate = args[3] if len(args) > 3 else 0
            notes.append((clock, args[1], args[2], args[0] + gate))
        elif name == 'tie':
            ties[args[0]] = clock, args[1]
        elif name == 'note_off':
            start_, velocity = ties.pop(args[0])
            notes.append((start_, args[0], velocity, clock - start_))
    return sorted(notes), clock, events


def build(rom, path, slot=SLOT, **kw):
    b = RomBuilder(rom)
    midisong.add_song(b, path, slot, **kw)
    return b.result()


def refused(rom, path, slot=SLOT, **kw):
    try:
        build(rom, path, slot, **kw)
    except ValueError:
        return True
    return False


def offline(rom, mid, voice):
    out = build(rom, mid)
    header = song_of(out, SLOT)
    old = song_of(rom, SLOT)
    t.check('the slot points at a two track song with its old voices',
            header['tracks'] == 2 and header['voicegroup'] == old['voicegroup']
            and ARENA <= header['addr'] < ARENA_END)
    t.check('nothing else below free space changed',
            all(audio.SONG_TABLE - B + 8 * SLOT <= o
                < audio.SONG_TABLE - B + 8 * SLOT + 4
                for o in t.diff_offsets(rom, out) if o < ARENA - B))
    top, total, events = read_track(out, header['track'][0])
    want = [(i * 24, k, 100, 23) for i, k in
            enumerate((60, 63, 67, 70, 72, 70, 67, 63))]
    t.check('notes, times and lengths read back', top == want and total == 192,
            '%d notes, %d clocks' % (len(top), total))
    names = [e[1] for e in events]
    t.check('tempo, voice, volume and the loop are written',
            [e[2] for e in events if e[1] == 'tempo'] == [[50]]
            and [e[2] for e in events if e[1] == 'voice'] == [[voice]]
            and names[-2:] == ['goto', 'end']
            and header['track'][0] < events[-2][2][0] < events[-2][0])
    low, total, _ = read_track(out, header['track'][1])
    t.check('a note over 96 clocks is tied', total == 192
            and low == [(0, 36, 100, 96), (96, 43, 100, 96)])
    once = build(rom, mid, loop=False)
    t.check('--once leaves out the loop', 'goto' not in [
        e[1] for e in read_track(once, song_of(once, SLOT)['track'][0])[2]])

    odd = t.work('music', 'odd.mid')
    midi(odd, [[(0, bytes([0xC0, voice]))] + note(0, 27, 60)
               + note(40, 1, 61)])
    got = read_track(build(rom, odd, loop=False),
                     song_of(build(rom, odd, loop=False), SLOT)['track'][0])[0]
    t.check('lengths between the table\'s steps are exact',
            got == [(0, 60, 100, 7), (10, 61, 100, 1)], str(got))

    bad = t.work('music', 'bad.mid')
    donor, missing = next(
        (s['index'], n) for s in audio.songs(rom) if s['header']
        for n in [len(midisong.group_of(rom, s['index'])['voices'])]
        if 0 < n < 128)
    midi(bad, [[(0, bytes([0xC0, missing]))] + note(0, 96, 60)])
    t.check('a voice the group lacks is refused',
            refused(rom, bad, voices=donor), 'song %d, voice %d'
            % (donor, missing))
    t.check('and --map moves it to one it has',
            not refused(rom, bad, voices=donor, mapping={missing: 0}))
    midi(bad, [sum((note(0, 96, 60, ch=c) for c in range(8)), [])])
    player1 = next(s['index'] for s in audio.songs(rom)
                   if s['player'] == 1 and s['header'])
    t.check('more channels than the player has is refused',
            refused(rom, bad, player1))
    midi(bad, [[(0, b'\xff\x51\x03\x07\xa1\x20')]])
    t.check('a file without notes is refused', refused(rom, bad))
    free = next(s['index'] for s in audio.songs(rom)[:50] if not s['header'])
    t.check('an unused slot needs a voice group', refused(rom, mid, free))
    t.check('and takes a new song with one',
            song_of(build(rom, mid, free, voices=SLOT), free) is not None,
            'slot %d' % free)


def peek_ram(game, name, image, sav, keys, at, address):
    """64 KiB of RAM from `address` as the game holds it at frame `at`."""
    hooked = bytearray(savefile.dumper(image))
    code = savefile.HOOK_AT - B
    for old, new in ((0x0E000000, address), (0x0E010000, address + 0x10000)):
        i = hooked.index(struct.pack('<I', old), code)
        hooked[i:i + 4] = struct.pack('<I', new)
    path = game.path(name + '.gba')
    with open(path, 'wb') as f:
        f.write(hooked)
    shot = game.frame(name, path, sav,
                      keys + [(at, wm.DUMP)], at + 400)
    return savefile.decode_frame(shot)


def boot(rom, mid):
    image = build(rom, mid)
    header = song_of(image, SLOT)
    game = wm.Game(t.RECOMP, t.work('music', 'x')[:-1])
    keys = [(1500, wm.START), (1900, wm.START), (2200, wm.A)]
    sav = b'\xff' * 0x10000

    def look(job):
        name, data, at = job
        ram = peek_ram(game, name, data, sav, keys, at, PLAYER)
        song, status = struct.unpack_from('<II', ram, 0)
        clock = struct.unpack_from('<I', ram, 0x0C)[0]
        return song, status, clock

    with ThreadPoolExecutor(3) as pool:
        early, late, stock = pool.map(look, [('early', image, 2800),
                                             ('late', image, 3200),
                                             ('stock', rom, 2800)])
    t.check('the game plays our header', early[0] == header['addr']
            and stock[0] == song_of(rom, SLOT)['addr'],
            '%08X' % early[0])
    t.check('both tracks are running and the clock moves',
            early[1] & 0xFFFF == 3 and late[1] & 0xFFFF == 3
            and late[2] > early[2] > 0, 'clock %d, %d' % (early[2], late[2]))


def main():
    rom = t.rom()
    voice = midisong.used_voices(rom, SLOT)[0][0]
    mid = t.work('music', 'tune.mid')
    tune(mid, voice)
    offline(rom, mid, voice)
    if '--boot' in sys.argv:
        boot(rom, mid)
    t.finish()


if __name__ == '__main__':
    main()
