#!/usr/bin/env python3
"""MP2K track events: decode any song. Read only.

    python tools/tracks.py <rom>            # decode all songs, check the layout
    python tools/tracks.py <rom> SONG       # list the events of one song

Format: docs/formats/audio.md ("Track events").
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audio
from arcfmt import BASE

CLOCKS = tuple(range(25)) + (28, 30, 32, 36, 40, 42, 44, 48, 52, 54, 56, 60,
                             64, 66, 68, 72, 76, 78, 80, 84, 88, 90, 92, 96)
FINE, GOTO, PATT, PEND, REPT, MEMACC = 0xB1, 0xB2, 0xB3, 0xB4, 0xB5, 0xB9
XCMD, EOT, TIE = 0xCD, 0xCE, 0xCF
ONE_BYTE = {0xBA: 'priority', 0xBB: 'tempo', 0xBC: 'keyshift', 0xBD: 'voice',
            0xBE: 'volume', 0xBF: 'pan', 0xC0: 'bend', 0xC1: 'bend_range',
            0xC2: 'lfo_speed', 0xC3: 'lfo_delay', 0xC4: 'mod',
            0xC5: 'mod_type', 0xC8: 'tune'}


def events(rom, addr):
    """Yield (address, name, args) in storage order, up to and including FINE.

    Jumps and pattern calls are listed, not followed: patterns sit inline, so
    the storage order covers every byte of the track once.
    """
    p = addr - BASE
    running = None

    def data(limit):
        nonlocal p
        out = []
        while len(out) < limit and rom[p] < 0x80:
            out.append(rom[p])
            p += 1
        return out

    def take(n):
        nonlocal p
        out = rom[p:p + n]
        p += n
        return out

    while True:
        at = BASE + p
        cmd = rom[p]
        if cmd >= 0x80:
            p += 1
            if cmd >= 0xBD:
                running = cmd
        else:
            cmd = running
            if cmd is None:
                raise ValueError('no running status at %08X' % at)
        if cmd <= 0xB0:
            yield at, 'wait', [CLOCKS[cmd - 0x80]]
        elif cmd == FINE:
            yield at, 'end', []
            return
        elif cmd in (GOTO, PATT):
            yield (at, 'goto' if cmd == GOTO else 'call',
                   [struct.unpack('<I', take(4))[0]])
        elif cmd == PEND:
            yield at, 'return', []
        elif cmd == REPT:
            count = take(1)[0]
            yield at, 'repeat', [count, struct.unpack('<I', take(4))[0]]
        elif cmd == MEMACC:
            yield at, 'memacc', list(take(3))
        elif cmd == XCMD:
            yield at, 'xcmd', list(take(2))
        elif cmd in ONE_BYTE:
            yield at, ONE_BYTE[cmd], list(take(1))
        elif cmd == EOT:
            yield at, 'note_off', data(1)
        elif cmd == TIE:
            yield at, 'tie', data(2)
        elif cmd > TIE:
            # key, velocity, extra gate time; omitted ones repeat the last
            yield at, 'note', [CLOCKS[cmd - TIE]] + data(3)
        else:
            raise ValueError('unknown command %02X at %08X' % (cmd, at))


def track_end(rom, addr):
    """Address just past the FINE byte."""
    for at, name, _ in events(rom, addr):
        pass
    return at + 1 if rom[at - BASE] == FINE else at


def layout(rom):
    """How each song's tracks sit against each other and its header.

    A converter writes the tracks back to back and the header after them on a
    4-byte boundary, so an exact fit is evidence for the command widths.
    """
    out = []
    for song in audio.songs(rom):
        h = song['header']
        if not h:
            continue
        starts = h['track']
        ends = [track_end(rom, t) for t in starts]
        limits = starts[1:] + [h['addr']]
        gaps = []
        for i, (end, limit) in enumerate(zip(ends, limits)):
            exact = (end + 3) & ~3 == limit if i == len(starts) - 1 else end == limit
            if not exact:
                gaps.append(bytes(rom[end - BASE:limit - BASE]))
        out.append({'index': song['index'], 'tracks': len(starts),
                    'gaps': gaps})
    return out


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    with open(argv[1], 'rb') as f:
        rom = f.read()
    if len(argv) > 2:
        h = audio.songs(rom)[int(argv[2])]['header']
        if not h:
            print('unused slot')
            return 1
        for i, start in enumerate(h['track']):
            print('track %d  %08X' % (i, start))
            for at, name, args in events(rom, start):
                if name in ('goto', 'call'):
                    args = ['%08X' % args[0]]
                elif name == 'repeat':
                    args = [args[0], '%08X' % args[1]]
                print('  %08X  %-10s %s'
                      % (at, name, ' '.join(str(a) for a in args)))
        return 0
    rows = layout(rom)
    print('%d songs, %d tracks, all decoded; %d songs with bytes between tracks'
          % (len(rows), sum(r['tracks'] for r in rows),
             sum(1 for r in rows if r['gaps'])))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
