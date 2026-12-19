#!/usr/bin/env python3
"""MIDI into a song slot (ffta/sound/midisong.py).

    python tests/music_test.py [--boot]

The tune is made up here.  --boot plays it as the opening scene's music and
reads the game's music player from RAM: it must be at our header, running, and
inside our tracks.
"""
import struct
import sys
import wave
from concurrent.futures import ThreadPoolExecutor

import testlib as t

from ffta.sound import audio
from ffta.sound import midisong
from ffta import savefile
from ffta.sound import tracks as T
import worldmap_data_boot as wm
from ffta.core.build import ARENA, ARENA_END, B, RomBuilder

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


def square(path, frames=2000, rate=8192, width=2):
    with wave.open(path, 'wb') as w:
        w.setparams((1, width, rate, 0, 'NONE', ''))
        high, low = (b'\x00\x60', b'\x00\xa0') if width == 2 \
            else (b'\xe0', b'\x20')
        w.writeframes(b''.join(high if i // 16 % 2 else low
                               for i in range(frames)))


def exports(rom):
    music = [s for s in audio.songs(rom)[:50] if s['header']]
    bad = []
    for s in music:
        slot = s['index']
        mid = t.work('music', 'export.mid')
        midisong.export_song(rom, slot, mid)
        channels = midisong.parts(mid)[0]
        heard = sorted((e[0], e[3]) for ch in channels.values()
                       for e in ch if e[2] == 'note')
        want = []
        for start in s['header']['track']:
            clock, key, shift = 0, 60, 0
            for name, args in midisong._play(rom, start):
                if name == 'wait':
                    clock += args[0]
                elif name == 'keyshift':
                    shift = args[0] - 256 if args[0] > 127 else args[0]
                elif name in ('note', 'tie'):
                    rest = args[1:] if name == 'note' else args
                    key = rest[0] if rest else key
                    want.append((clock, key + shift & 0x7F))
                elif name == 'note_off' and args:
                    key = args[0]       # it sets the running key too
        # two equal notes started together are one in MIDI
        if sorted(set(heard)) != sorted(set(want)):
            bad.append(slot)
    t.check('every music song exports with its notes', not bad,
            '%d songs, wrong: %s' % (len(music), bad))
    midisong.export_song(rom, SLOT, mid)
    again = build(rom, mid)
    old, new = song_of(rom, SLOT), song_of(again, SLOT)
    t.check('and an exported song imports back',
            new['tracks'] == old['tracks'])


def instruments(rom, mid, voice):
    wav = t.work('music', 'square.wav')
    square(wav)
    out = build(rom, mid, samples={voice: (wav, 72, 500)})
    header, old = song_of(out, SLOT), song_of(rom, SLOT)
    group, was = header['voicegroup'], old['voicegroup']
    at = group - B + 12 * voice
    pointer = struct.unpack_from('<I', out, at + 4)[0]
    s = audio.sample(out, pointer)
    t.check('the song gets its own voice group with one voice replaced',
            group != was and ARENA <= group < ARENA_END
            and out[group - B:at] == rom[was - B:was - B + 12 * voice]
            and out[at + 12:group - B + 1536]
            == rom[was - B + 12 * voice + 12:was - B + 1536])
    t.check('the sample reads back: an octave up halves the rate',
            s and s['looped'] and s['loop_start'] == 500
            and s['length'] == 2000 and s['rate'] == 4096
            and out[s['data']:s['data'] + 32] == b'\xa0' * 16 + b'\x60' * 16)
    eight = t.work('music', 'eight.wav')
    square(eight, width=1)
    t.check('an 8 bit WAV gives the same frames',
            midisong.read_wav(eight)[1] == midisong.read_wav(wav)[1])
    t.check('a loop past the end is refused',
            refused(rom, mid, samples={voice: (wav, 60, 2000)}))
    t.check('a voice over 127 is refused',
            refused(rom, mid, samples={128: (wav, 60, None)}))
    return out, pointer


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


def boot(rom, mid, sampled):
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
    heard, pointer = sampled
    # the mixer's state: its address is the word at 0x03007FF0
    iwram = peek_ram(game, 'iwram', heard, sav, keys, 2800, 0x03000000)
    info = struct.unpack_from('<I', iwram, 0x7FF0)[0]
    ram = iwram if info >> 24 == 3 else peek_ram(
        game, 'ewram', heard, sav, keys, 2800, info & ~0xFFFF)
    state = ram[info & 0xFFFF:][:0x50 + 12 * 0x40]
    t.check('a sound channel is playing the new sample',
            struct.pack('<I', pointer) in state, 'mixer at %08X' % info)
    t.check('both tracks are running and the clock moves',
            early[1] & 0xFFFF == 3 and late[1] & 0xFFFF == 3
            and late[2] > early[2] > 0, 'clock %d, %d' % (early[2], late[2]))


def main():
    rom = t.rom()
    voice = midisong.used_voices(rom, SLOT)[0][0]
    mid = t.work('music', 'tune.mid')
    tune(mid, voice)
    offline(rom, mid, voice)
    exports(rom)
    sampled = instruments(rom, mid, voice)
    if '--boot' in sys.argv:
        boot(rom, mid, sampled)
    t.finish()


if __name__ == '__main__':
    main()
