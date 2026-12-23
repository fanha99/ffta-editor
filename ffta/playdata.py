"""What plays spells, scene effects and sound, as files a person can edit, and
the image the players and the writers read, made of them: the folders spells/
and scene/ (ffta.gfx.spells.playfiles) and audio/ (ffta.sound.playfiles) of an
export, put into an image of the ROM's size, 0xFF everywhere else.

    export(rom, folder)     folder is the exported engine/
    image(folder)           bytes
"""
import hashlib
import os
import zlib
import struct
import sys
from contextlib import contextmanager

from ffta.core import files
from ffta.gfx.spells import (PLAYABLE, assets, before, casting, effect,
                             playfiles as spellfiles, scene)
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
from ffta.sound import playfiles

SIZE = 0x1000000
# a file every export with the players' data has
INDEX = 'spells/%s/%s' % (spellfiles.DATA, spellfiles.LAYOUT)


class _Recorder(bytes):
    """A ROM that marks what is read of it."""

    def __init__(self, rom):
        super().__init__()
        self.used = bytearray(len(rom))
        self.plain = bytes(rom)         # for what only looks for records
        self.log = []                   # (offset, format, function) read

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
            caller = sys._getframe(1)
            while caller.f_code.co_name in ('_at', '<genexpr>', '<listcomp>',
                                            '<dictcomp>', '<lambda>'):
                caller = caller.f_back
            buffer.log.append((offset, fmt, '%s.%s' % (
                caller.f_globals['__name__'].rsplit('.', 1)[-1],
                caller.f_code.co_name)))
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


def _root(folder):
    """The export a folder is engine/ of; a folder of another name holds the
    others itself."""
    folder = os.path.abspath(folder)
    if os.path.basename(folder) == 'engine':
        folder = os.path.dirname(folder)
    return folder


def export(rom, folder):
    """Returns the number of records."""
    recorder = _Recorder(rom)
    with _recording():
        _spells(recorder)
        spell_bytes = bytes(recorder.used)
        _scenes(recorder)
    root = _root(folder)
    os.makedirs(folder, exist_ok=True)
    playfiles.export(rom, os.path.join(root, 'audio'))
    return spellfiles.export(rom, root, recorder, spell_bytes)


def _stamp(folders):
    """What names the files an image is made of: their paths, sizes and times,
    and those of the code that makes it."""
    digest = hashlib.sha1()
    for path in (__file__, spellfiles.__file__, playfiles.__file__):
        if os.path.exists(path):        # not so in the built .exe
            made = os.stat(path)
            digest.update(b'%d %d\n' % (made.st_size, made.st_mtime_ns))
    todo = list(folders)
    while todo:
        folder = todo.pop()
        try:
            with os.scandir(folder) as entries:
                entries = sorted(entries, key=lambda e: e.name)
        except OSError:
            continue
        for entry in entries:
            if entry.is_dir():
                todo.append(entry.path)
            else:
                made = entry.stat()
                digest.update(('%s %d %d\n' % (entry.path, made.st_size,
                                               made.st_mtime_ns)).encode())
    return digest.digest()


_images = {}                        # export folder: (stamp, image)


def image(folder):
    """The spells and scene effects as extracted (their edits are written on
    top, by the writers a build uses), the sound with the folder's edits.

    Making it from the files takes seconds, so it is kept, here and in
    .ffta/cache/, until one of them changes."""
    root = _root(folder)
    was = os.path.join(root, *files.ORIGINAL)
    effects = was if os.path.isdir(was) else root
    audio = os.path.join(root, 'audio')
    stamp = _stamp([os.path.join(effects, 'spells'),
                    os.path.join(effects, 'scene'), audio,
                    os.path.join(effects, 'audio')])
    kept = _images.get(root)
    if kept and kept[0] == stamp:
        return kept[1]
    cache = os.path.join(root, '.ffta', 'cache', 'play.img')
    try:
        with open(cache, 'rb') as f:
            if f.read(len(stamp)) == stamp:
                made = zlib.decompress(f.read())
                _images[root] = stamp, made
                return made
    except (OSError, zlib.error):
        pass
    out = bytearray(b'\xff') * SIZE
    spellfiles.overlay(out, effects)
    playfiles.overlay(out, audio)
    made = bytes(out)
    _images[root] = stamp, made
    try:                            # a folder that cannot be written is fine
        os.makedirs(os.path.dirname(cache), exist_ok=True)
        with open(cache + '.tmp', 'wb') as f:
            f.write(stamp + zlib.compress(made, 1))
        os.replace(cache + '.tmp', cache)
    except OSError:
        pass
    return made
