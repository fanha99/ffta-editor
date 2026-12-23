"""What plays spells and sound, taken out of the ROM into engine/play.bin and
engine/play.tsv: the bytes those readers use, each block at its address.
`image` puts them back into an image of the ROM's size, 0xFF everywhere else,
so the players and the spell and music writers work on it as on a ROM.

    export(rom, folder)     folder is the exported engine/
    image(folder)           bytes
"""
import os
import re
import struct
from contextlib import contextmanager

from ffta.core.build import B
from ffta.gfx.spells import PLAYABLE, assets, before, casting, effect, scene
from ffta.scene import castfx
from ffta.scene import changefx
from ffta.scene import clipfx
from ffta.scene import flyfx
from ffta.scene import gleamfx
from ffta.scene import beamfx
from ffta.scene import greyfx
from ffta.scene import portalfx
from ffta.scene import swipefx
from ffta.scene import unitfx
from ffta.sound import audio, mixer, playfiles, tracks

SIZE = 0x1000000


class _Recorder(bytes):
    """A ROM that marks what is read of it."""

    def __init__(self, rom):
        super().__init__()
        self.used = bytearray(len(rom))

    def __getitem__(self, key):
        if isinstance(key, slice):
            start, stop, _ = key.indices(len(self))
            if stop > start:
                self.used[start:stop] = b'\1' * (stop - start)
        else:
            self.used[key] = 1
        return super().__getitem__(key)


@contextmanager
def _recording():
    """struct.unpack_from reads past __getitem__: mark those too."""
    real = struct.unpack_from

    def unpack_from(fmt, buffer, offset=0):
        if isinstance(buffer, _Recorder):
            buffer[offset:offset + struct.calcsize(fmt)]
        return real(fmt, buffer, offset)

    struct.unpack_from = unpack_from
    try:
        yield
    finally:
        struct.unpack_from = real


def _spells(rom):
    """Every playable animation, and what the colour and tile writer reads."""
    for animation in PLAYABLE:
        played = effect(rom, animation)
        played.frames()
        played.parts()
        played.sounds()
        cast = before(rom, animation)
        if cast:
            cast.frames()
            cast.sounds()
    for kind in casting.KINDS:
        played = casting.Casting(rom, kind)
        played.frames()
        played.parts()
        played.sounds()
    for clip in scene.CLIPS:
        played = scene.effect(rom, clip)
        played.frames()
        played.parts()
        played.sounds()
    assets.read_animations(rom)
    for block in {p for found in assets.read_sequences(rom).values()
                  for p in found}:
        assets.read_block(rom, block)
    for block, tile in assets.read_tiles(rom).items():
        assets._stored(rom, block, tile)


def _voice(rom, voice, key):
    """Read what a note of `voice` needs; a slot nothing names may be junk."""
    try:
        mixer.Note(rom, voice, key, 1, None)
    except (IndexError, ValueError, KeyError, ZeroDivisionError, struct.error,
            OverflowError):
        pass


def _group(rom, address, done):
    if address in done or not audio.in_rom(rom, address):
        return
    done.add(address)
    # whole, as a copy of a group with new instruments reads it
    rom[address - B:address - B + audio.VOICES * audio.VOICE_REC]
    for voice in audio.voice_group(rom, address)['voices']:
        if voice['type'] in (audio.KEYSPLIT, audio.PERCUSSION):
            if voice['type'] == audio.KEYSPLIT and audio.in_rom(rom,
                                                                voice['b']):
                rom[voice['b'] - B:voice['b'] - B + 128]
            _group(rom, voice['a'], done)
        else:
            _voice(rom, voice, 60)


def _track(rom, start, done):
    todo = [start]
    while todo:
        at = todo.pop()
        if at in done or not audio.in_rom(rom, at):
            continue
        done.add(at)
        try:
            for where, name, args in tracks.events(rom, at):
                done.add(where)
                if name in ('goto', 'call'):
                    todo.append(args[0])
                elif name == 'repeat':
                    todo.append(args[1])
        except (IndexError, ValueError, struct.error):
            pass


def _sound(rom):
    groups, seen = set(), set()
    for song in audio.songs(rom):
        header = song['header']
        if header:
            _group(rom, header['voicegroup'], groups)
            for at in header['track']:
                _track(rom, at, seen)


def _scenes(rom):
    """The battle effects a scene plays (ffta.scene.clipfx)."""
    clipfx.record(rom)
    portalfx.record(rom)
    flyfx.record(rom)
    swipefx.record(rom)
    changefx.record(rom)
    gleamfx.record(rom)
    castfx.record(rom)
    beamfx.record(rom)
    greyfx.record(rom)
    unitfx.record(rom)


def _sound_folder(folder):
    """audio/ beside engine/; inside a folder of another name."""
    folder = os.path.abspath(folder)
    if os.path.basename(folder) == 'engine':
        folder = os.path.dirname(folder)
    return os.path.join(folder, 'audio')


def export(rom, folder):
    """Returns the number of blocks."""
    recorder = _Recorder(rom)
    with _recording():
        _spells(recorder)
        _scenes(recorder)
        _sound(recorder)
    sound = _sound_folder(folder)
    playfiles.export(rom, sound)
    for address, data in playfiles.blocks(sound):   # one source per byte
        recorder.used[address - B:address - B + len(data)] = bytes(len(data))
    blocks = [m.span() for m in re.finditer(rb'\x01+', bytes(recorder.used))]
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, 'play.bin'), 'wb') as f:
        for start, end in blocks:
            f.write(rom[start:end])
    with open(os.path.join(folder, 'play.tsv'), 'w', encoding='utf-8',
              newline='\n') as f:
        f.write('address\tlength\n')
        for start, end in blocks:
            f.write('0x%08X\t%d\n' % (B + start, end - start))
    return len(blocks)


def image(folder):
    out = bytearray(b'\xff') * SIZE
    with open(os.path.join(folder, 'play.bin'), 'rb') as f:
        data = f.read()
    at = 0
    with open(os.path.join(folder, 'play.tsv'), encoding='utf-8') as f:
        next(f)
        for line in f:
            address, length = line.split('\t')
            o, n = int(address, 16) - B, int(length)
            out[o:o + n] = data[at:at + n]
            at += n
    playfiles.overlay(out, _sound_folder(folder))
    return bytes(out)
