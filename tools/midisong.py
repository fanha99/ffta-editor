#!/usr/bin/env python3
"""Put a MIDI file into a song slot, played by the game's own instruments.

    python tools/midisong.py <rom> voices SONG
    python tools/midisong.py <rom> import SONG.mid SLOT OUT.gba
                             [--voices SONG] [--map PROG=VOICE]... [--once]

A MIDI program is a voice number in a voice group of the game.  The group is
the one SLOT already uses, or that of --voices SONG; `voices` lists what a
song plays.  Channel 10 goes to the group's percussion voice, key for key.
--map changes a program number on the way in.  The song loops unless --once.

Kept: notes, velocity, program, volume, pan, pitch bend, tempo.  Slots 0..49
are music (script `bgm` takes the slot); an unused one there needs --voices.
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import audio
import tracks as T
from build import B, RomBuilder

MAX_TRACKS = {0: 16, 1: 6, 2: 3}
TICKS = 24                              # MP2K clocks in a quarter note
DRUMS = 9
KINDS = {0x00: 'sample', 0x08: 'sample', 1: 'square 1', 2: 'square 2',
         3: 'wave', 4: 'noise', audio.KEYSPLIT: 'keysplit',
         audio.PERCUSSION: 'percussion'}


def _varlen(data, at):
    value = 0
    while True:
        byte = data[at]
        at += 1
        value = value << 7 | byte & 0x7F
        if byte < 0x80:
            return value, at


def read_midi(path):
    """(ticks per quarter, [(tick, order, status, data bytes)]) merged."""
    with open(path, 'rb') as f:
        raw = f.read()
    if raw[:4] != b'MThd':
        raise ValueError('%s is not a MIDI file' % path)
    size, _, count, division = struct.unpack_from('>IHHH', raw, 4)
    if division & 0x8000:
        raise ValueError('SMPTE timed MIDI is not handled')
    at, events = 8 + size, []
    for track in range(count):
        kind, size = struct.unpack_from('>4sI', raw, at)
        at, end = at + 8, at + 8 + size
        tick, running = 0, None
        while kind == b'MTrk' and at < end:
            delta, at = _varlen(raw, at)
            tick += delta
            status = raw[at]
            if status >= 0x80:
                at += 1
            else:
                status = running
            if status == 0xFF:
                meta = raw[at]
                n, at = _varlen(raw, at + 1)
                events.append((tick, len(events), 0xFF00 | meta,
                               raw[at:at + n]))
                at += n
            elif status in (0xF0, 0xF7):
                n, at = _varlen(raw, at)
                at += n
            else:
                running = status
                n = 1 if status & 0xF0 in (0xC0, 0xD0) else 2
                events.append((tick, len(events), status, raw[at:at + n]))
                at += n
        at = end
    events.sort(key=lambda e: (e[0], e[1]))
    return division, events


def parts(path):
    """(channels, tempos, length) with times in MP2K clocks.

    channels: {number: [(clock, order, name, value...)]}, only those with notes.
    """
    division, events = read_midi(path)
    channels, tempos, held, order = {}, {}, {}, 0
    end = 0

    def add(ch, clock, rank, *what):
        channels.setdefault(ch, []).append((clock, rank) + what)

    def close(ch, key, clock):
        start, velocity = held.pop((ch, key))
        add(ch, start, 2, 'note', key, velocity, max(1, clock - start))

    for tick, _, status, data in events:
        clock = (tick * TICKS + division // 2) // division
        end = max(end, clock)
        if status == 0xFF51:
            usec = int.from_bytes(data, 'big')
            tempos[clock] = min(255, max(1, round(30000000 / usec)))
            continue
        if status >= 0xFF00:
            continue
        kind, ch = status & 0xF0, status & 0x0F
        if kind == 0x90 and data[1]:
            if (ch, data[0]) in held:
                close(ch, data[0], clock)
            held[ch, data[0]] = clock, data[1]
        elif kind in (0x80, 0x90):
            if (ch, data[0]) in held:
                close(ch, data[0], clock)
        elif kind == 0xC0:
            add(ch, clock, 0, 'voice', data[0])
        elif kind == 0xB0 and data[0] in (7, 10):
            add(ch, clock, 1, 'volume' if data[0] == 7 else 'pan', data[1])
        elif kind == 0xE0:
            add(ch, clock, 1, 'bend', data[1])
    for ch, key in list(held):
        close(ch, key, end)
    channels = {ch: sorted(e) for ch, e in sorted(channels.items())
                if any(x[2] == 'note' for x in e)}
    if not channels:
        raise ValueError('no notes in %s' % path)
    return channels, tempos, end


def _wait(out, clocks):
    while clocks:
        step = max(c for c in T.CLOCKS if c <= clocks)
        out.append(0x80 + T.CLOCKS.index(step))
        clocks -= step


def encode(events, length, voice, tempos, loop_from):
    """The bytes of one track, and where in them a loop jumps back to.

    `events` as parts() gives them; `voice(program)` is the number to write.
    """
    timeline = []
    for clock, tempo in tempos.items():
        timeline.append((clock, -1, bytes([0xBB, tempo])))
    for e in events:
        clock, rank, name = e[0], e[1], e[2]
        if name == 'note':
            key, velocity, gate = e[3:]
            step = max(c for c in T.CLOCKS if c <= min(gate, 96))
            if gate <= 96:
                body = [0xCF + T.CLOCKS.index(step), key, velocity]
                if gate > step:
                    body.append(gate - step)
                timeline.append((clock, rank, bytes(body)))
            else:                       # tie ... end of tie
                timeline.append((clock, rank, bytes([T.TIE, key, velocity])))
                timeline.append((clock + gate, -2, bytes([T.EOT, key])))
        else:
            code = {'voice': 0xBD, 'volume': 0xBE, 'pan': 0xBF,
                    'bend': 0xC0}[name]
            value = voice(e[3]) if name == 'voice' else e[3]
            timeline.append((clock, rank, bytes([code, value])))
    out, now, mark = bytearray([0xBC, 0]), 0, None
    if not any(e[2] == 'voice' for e in events):
        out += bytes([0xBD, voice(0)])
    if not any(e[2] == 'volume' for e in events):
        out += bytes([0xBE, 100])
    for clock, _, body in sorted(timeline, key=lambda x: (x[0], x[1])):
        if mark is None and loop_from is not None and clock > loop_from:
            _wait(out, loop_from - now)
            now, mark = loop_from, len(out)
        _wait(out, clock - now)
        now = clock
        out += body
    if mark is None and loop_from is not None:
        _wait(out, loop_from - now)
        now, mark = loop_from, len(out)
    _wait(out, length - now)
    return out, mark


def group_of(rom, song):
    """The voice group of a song, as the driver sees it: a voice number
    indexes on from the group's address, whatever group starts next."""
    header = audio.songs(rom)[song]['header']
    if not header:
        raise ValueError('song %d is an unused slot' % song)
    return audio.voice_group(rom, header['voicegroup'])


def add_song(builder, path, slot, voices=None, mapping=None, loop=True):
    """Write `path` into `slot`.  Returns the number of tracks."""
    rom = builder.src
    if not 0 <= slot < audio.SONG_COUNT:
        raise ValueError('slots run 0..%d' % (audio.SONG_COUNT - 1))
    entry = audio.songs(rom)[slot]
    if entry['player'] not in MAX_TRACKS:
        raise ValueError('slot %d has no player' % slot)
    old = entry['header']
    if not old and voices is None:
        raise ValueError('slot %d is unused: name a voice group with --voices'
                         % slot)
    group = group_of(rom, slot if voices is None else voices)
    usable = {v['slot']: v['type'] for v in group['voices']}
    channels, tempos, length = parts(path)
    limit = MAX_TRACKS[entry['player']]
    if len(channels) > limit:
        raise ValueError('%d channels; this slot plays %d'
                         % (len(channels), limit))
    drums = next((n for n, k in sorted(usable.items())
                  if k == audio.PERCUSSION), None)
    encoded = []
    for index, (ch, events) in enumerate(channels.items()):
        if ch == DRUMS:
            if drums is None:
                raise ValueError('that voice group has no percussion voice')
            events = [e for e in events if e[2] != 'voice']

            def voice(_, drums=drums):
                return drums
        else:
            def voice(program):
                n = (mapping or {}).get(program, program)
                if n not in usable:
                    raise ValueError('program %d: the voice group has voices '
                                     '0..%d' % (n, max(usable)))
                return n
        encoded.append(encode(events, length, voice,
                              tempos if index == 0 else {},
                              0 if loop else None))
    pointers = []
    for body, mark in encoded:
        # the jump back needs the track's own address
        tail = 5 if mark is not None else 0
        address = builder.alloc(bytes(len(body) + tail + 1))
        data = bytes(body)
        if mark is not None:
            data += bytes([T.GOTO]) + struct.pack('<I', address + mark)
        builder.write(address, data + bytes([T.FINE]))
        pointers.append(address)
    header = builder.alloc(struct.pack(
        '<4BI%dI' % len(pointers), len(pointers), 0,
        old['priority'] if old else 0, old['reverb'] if old else 0,
        group['addr'], *pointers))
    builder.set_u32(audio.SONG_TABLE + 8 * slot, header)
    builder.log.append(('song', slot, header, len(pointers)))
    return len(pointers)


def used_voices(rom, song):
    """[(voice, kind)] a song selects."""
    header = audio.songs(rom)[song]['header']
    kinds = {v['slot']: KINDS.get(v['type'], '?')
             for v in group_of(rom, song)['voices']}
    seen = {args[0] for start in header['track']
            for _, name, args in T.events(rom, start) if name == 'voice'}
    return [(n, kinds.get(n, '?')) for n in sorted(seen)]


def main(argv):
    options = {'--voices': None, '--map': {}, '--once': False}
    words = []
    args = iter(argv)
    for a in args:
        if a == '--once':
            options[a] = True
        elif a == '--voices':
            options[a] = int(next(args))
        elif a == '--map':
            old, new = next(args).split('=')
            options[a][int(old)] = int(new)
        else:
            words.append(a)
    ok = (len(words) == 3 and words[1] == 'voices') or \
        (len(words) == 5 and words[1] == 'import')
    if not ok:
        print(__doc__)
        return 2
    with open(words[0], 'rb') as f:
        rom = f.read()
    try:
        if words[1] == 'voices':
            for n, kind in used_voices(rom, int(words[2])):
                print('%3d  %s' % (n, kind))
            return 0
        mid, slot, out = words[2], int(words[3]), words[4]
        if os.path.exists(out) and os.path.samefile(out, words[0]):
            raise SystemExit('refusing to write over the source ROM')
        builder = RomBuilder(rom)
        n = add_song(builder, mid, slot, options['--voices'], options['--map'],
                     not options['--once'])
    except ValueError as e:
        raise SystemExit(str(e))
    with open(out, 'wb') as f:
        f.write(builder.result())
    print('%d track(s) in slot %d -> %s' % (n, slot, out))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
