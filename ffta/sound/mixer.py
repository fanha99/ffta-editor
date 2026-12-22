#!/usr/bin/env python3
"""Songs of the ROM turned into sound, one video frame at a time.

    python -m ffta.sound.mixer SONG out.wav [--seconds N]

`Mixer.play(song)` starts a song on its player (as the game's sound driver,
a player holds one song), `Mixer.frame()` returns the next 1/60 s as signed
16-bit mono.  It is a plain mixer for listening, not the game's: no reverb, no
LFO or pan, and the Game Boy channels are only approximated.
"""
import array
import struct
import sys
import wave

from ffta.core.rompath import take_rom
from ffta.sound import audio, tracks

RATE = 13379                # the game's mixing rate
FPS = 60
PER_FRAME = RATE // FPS
B = 0x08000000
DUTY = (1, 2, 4, 6)         # eighths of a period the square wave is high
FULL = 100                  # a player's volume as `volume` sets it


def _events(rom, start):
    """The events of a track as played: calls, repeats and the loop followed."""
    listed, after, last = {}, {}, None

    def read(at):
        previous = None
        for where, name, args in tracks.events(rom, at):
            listed[where] = name, args
            if previous is not None:
                after[previous] = where
            previous = where

    read(start)
    at, back, repeats = start, [], {}
    while at is not None:
        if at not in listed:
            read(at)
        name, args = listed[at]
        following = after.get(at)
        if name == 'end':
            return
        if name == 'goto':
            at = args[0]
        elif name == 'call':
            back.append(following)
            at = args[0]
        elif name == 'return' and back:
            at = back.pop()
        elif name == 'repeat' and repeats.get(at, 1) < args[0]:
            repeats[at] = repeats.get(at, 1) + 1
            at = args[1]
        else:
            if name not in ('return', 'repeat'):
                yield name, args
            at = following


class Note:
    """A sounding note: its wave, where it is in it, and its envelope."""

    def __init__(self, rom, voice, key, level, gate):
        self.key, self.level, self.gate = key, level, gate   # gate None: tied
        self.position, self.envelope, self.phase = 0.0, 0, 'attack'
        self.over = False
        kind = voice['type']
        self.gb = kind not in audio.PCM
        attack, decay, sustain, release = struct.pack('<I', voice['b'])
        hertz = 440 * 2 ** ((key - 69) / 12)
        self.loop = 0
        if not self.gb:
            found = audio.sample(rom, voice['a'])
            if found is None:
                self.over = True
                return
            self.data = array.array('b', rom[found['data']:
                                             found['data'] + found['length']])
            self.loop = found['loop_start'] if found['looped'] else None
            self.step = 1.0 if kind == 0x08 else \
                found['rate'] * 2 ** ((key - 60) / 12) / RATE
        elif kind in (0x01, 0x02):
            high = DUTY[voice['a'] & 3]
            self.data = [48 if i < high else -48 for i in range(8)]
            self.step = hertz * 8 / RATE
        elif kind == 0x03:
            at = voice['a'] - B
            self.data = [((b >> s & 15) - 8) * 6
                         for b in rom[at:at + 16] for s in (4, 0)]
            self.step = hertz * 16 / RATE
        else:                                   # noise
            bits, seed = [], 0x7FFF
            for _ in range(4096):
                bit = (seed ^ seed >> 1) & 1
                seed = seed >> 1 | bit << 14
                bits.append(32 if seed & 1 else -32)
            self.data = bits
            self.step = min(hertz * 8, RATE) / RATE
        self.adsr = attack, decay, sustain, release

    def tick(self):
        """One video frame of the envelope, 0..255."""
        attack, decay, sustain, release = self.adsr
        released = self.gate is not None and self.gate <= 0
        if self.gb:
            # steps of 0..15, each this many frames; taken as a rate here
            if released:
                self.envelope -= 17 // max(release, 1) if release else 255
            elif self.phase == 'attack':
                self.envelope += 17 // attack if attack else 255
                if self.envelope >= 255:
                    self.envelope, self.phase = 255, 'decay'
            else:
                self.envelope = max(sustain * 17, self.envelope
                                    - (17 // decay if decay else 255))
        elif released:
            self.envelope = self.envelope * release >> 8
        elif self.phase == 'attack':
            self.envelope += attack
            if self.envelope >= 255:
                self.envelope, self.phase = 255, 'decay'
        else:
            self.envelope = max(sustain, self.envelope * decay >> 8)
        if self.envelope <= 0 and (released or self.phase != 'attack'):
            self.over = True

    def mix(self, out, gain):
        """Add this frame's samples to `out`."""
        data, position, step = self.data, self.position, self.step
        length, loop = len(data), self.loop
        gain *= self.level * self.envelope
        for i in range(PER_FRAME):
            if position >= length:
                if loop is None:
                    self.over = True
                    break
                position = loop + (position - length) % (length - loop or 1)
            out[i] += data[int(position)] * gain
            position += step
        self.position = position


class Track:
    def __init__(self, rom, group, start):
        self.rom, self.group = rom, group
        self.events = _events(rom, start)
        self.wait, self.done = 0, False
        self.voice, self.volume, self.shift, self.tune = 0, 100, 0, 64
        self.key, self.velocity = 60, 100
        self.notes = []

    def voice_for(self, key):
        """(voice, key it is played at), following keysplits and drums."""
        if self.voice >= len(self.group):
            return None, key
        voice = self.group[self.voice]
        if voice['type'] in (audio.KEYSPLIT, audio.PERCUSSION):
            table = audio.voice_group(self.rom, voice['a'])['voices']
            split = voice['type'] == audio.KEYSPLIT
            slot = self.rom[voice['b'] - B + key] if split else key
            if slot >= len(table) or table[slot]['type'] in (audio.KEYSPLIT,
                                                             audio.PERCUSSION):
                return None, key
            voice = table[slot]
            if not split:
                key = voice['base_key']
        return voice, key

    def clock(self, song):
        """One tick of the song."""
        for note in self.notes:
            if note.gate is not None:
                note.gate -= 1
        while not self.done and not self.wait:
            name, args = next(self.events, ('end', []))
            if name == 'end':
                self.done = True
            elif name == 'wait':
                self.wait = args[0]
            elif name in ('note', 'tie'):
                rest = args[1:] if name == 'note' else args
                self.key = rest[0] if rest else self.key
                self.velocity = rest[1] if len(rest) > 1 else self.velocity
                gate = None
                if name == 'note':
                    gate = args[0] + (rest[2] if len(rest) > 2 else 0)
                voice, key = self.voice_for(self.key)
                if voice is not None:
                    note = Note(self.rom, voice,
                                key + self.shift + (self.tune - 64) / 64,
                                self.velocity / 127, gate)
                    note.name = self.key
                    self.notes.append(note)
            elif name == 'note_off':
                key = args[0] if args else self.key
                for note in self.notes:
                    if note.gate is None and note.name == key:
                        note.gate = 0
            elif not args:
                continue
            elif name == 'tempo':
                song.tempo = args[0]
            elif name == 'voice':
                self.voice = args[0]
            elif name == 'volume':
                self.volume = args[0]
            elif name == 'keyshift':
                self.shift = (args[0] + 128) % 256 - 128
            elif name == 'tune':
                self.tune = args[0]
        if self.wait:
            self.wait -= 1


class Song:
    def __init__(self, rom, header):
        group = audio.voice_group(rom, header['voicegroup'])['voices']
        self.tracks = [Track(rom, group, at) for at in header['track']]
        self.tempo, self.owed = 75, 0.0

    def frame(self, out, gain):
        """Add one video frame of the song to `out`; False once silent."""
        self.owed += self.tempo * 2 / 150       # ticks a frame
        while self.owed >= 1:
            self.owed -= 1
            for track in self.tracks:
                track.clock(self)
        alive = False
        for track in self.tracks:
            for note in track.notes:
                if not note.over:
                    note.tick()
                if not note.over:
                    note.mix(out, gain * track.volume / 127)
            track.notes = [n for n in track.notes if not n.over]
            alive = alive or bool(track.notes) or not track.done
        return alive


class Mixer:
    def __init__(self, rom):
        self.rom = rom
        self.players = {}       # player -> (song number, Song)
        self.levels = {}        # player -> [volume now, step a frame, target]

    def play(self, number):
        """Start song `number` on its player; False if the slot is empty."""
        entry = audio.SONG_TABLE - B + 8 * number
        address, player = struct.unpack_from('<IH', self.rom, entry)
        header = audio.song_header(self.rom, address)
        if header is None:
            return False
        self.players[player] = number, Song(self.rom, header)
        self.levels[player] = [FULL, 0, FULL]
        return True

    def fade(self, level, frames, mask):
        """Take the players of `mask` to `level` (of 100) in `frames`."""
        for player, state in self.levels.items():
            if mask >> player & 1:
                state[1] = (level - state[0]) / max(frames, 1)
                state[2] = level

    def stop(self):
        self.players.clear()

    def frame(self):
        out = [0.0] * PER_FRAME
        for player, (_, song) in list(self.players.items()):
            state = self.levels[player]
            if state[1]:
                state[0] += state[1]
                if (state[0] - state[2]) * state[1] >= 0:
                    state[0], state[1] = state[2], 0
            # a sample is 8 bits, an envelope 8: a full note is half of full
            if not song.frame(out, state[0] / FULL * 0.5):
                del self.players[player]
        return array.array('h', (max(-32768, min(32767, int(v)))
                                 for v in out)).tobytes()


def main(argv):
    rom_path, argv = take_rom(argv)
    seconds = 10
    if '--seconds' in argv:
        at = argv.index('--seconds')
        seconds = float(argv[at + 1])
        del argv[at:at + 2]
    if len(argv) != 2:
        print(__doc__)
        return 2
    with open(rom_path, 'rb') as f:
        mixer = Mixer(f.read())
    if not mixer.play(int(argv[0])):
        print('song %s is empty' % argv[0])
        return 1
    with wave.open(argv[1], 'wb') as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(PER_FRAME * FPS)
        for _ in range(int(seconds * FPS)):
            f.writeframes(mixer.frame())
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
