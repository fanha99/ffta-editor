"""What the viewer shows: a ROM, or a workspace built to an image, and which
pictures of the image differ from its base ROM.  No Qt.  Nothing is written in
the folder or the ROM."""
import hashlib
import os
import time
from typing import NamedTuple

from ffta.core.build import ROM_SHA1
from ffta.core.rompath import default_rom
from ffta.view import kinds
from ffta.workspace import Workspace


class State(NamedTuple):
    base: object            # kinds.Reader of the base ROM
    image: object           # kinds.Reader of what is shown
    changed: set            # {(kind, key)} of the image that differ
    errors: list            # why the last build or reading was refused
    seconds: float          # to build and to compare


def signature(loaded):
    """What a loaded picture looks like: its frames' colour numbers and places
    and its palettes."""
    digest = hashlib.sha1()
    for shot in loaded.shots:
        drawn = shot.draw()
        digest.update(b'%d %d %d %d %d;' % (drawn.left, drawn.top,
                                            *drawn.numbers.shape,
                                            shot.duration))
        digest.update(drawn.numbers.tobytes())
    for palette in loaded.palettes:
        digest.update(repr(palette.colours).encode())
    return digest.digest()


def inputs(loaded):
    """What a picture is drawn from: quick to take, and the same for two
    pictures that look the same unless a dot hidden under a piece changed."""
    digest = hashlib.sha1()
    for shot in loaded.shots:
        digest.update(repr((shot.duration, shot.pieces)).encode())
        used = shot.tiles_used()
        if used:
            digest.update(shot.pixels.take(used, axis=0, mode='clip')
                          .tobytes())
    for palette in loaded.palettes:
        digest.update(repr(palette.colours).encode())
    return digest.digest()


def all_inputs(reader, only=kinds.KINDS):
    out = {}
    for name in only:
        module = kinds.kind(name)
        for key, _ in module.listed(reader):
            out[name, key] = inputs(module.load(reader, key))
    return out


def differing(base, image, was=None):
    """{(kind, key)} of the pictures of `image` that do not look as in `base`.
    `was` is all_inputs(base)."""
    was = was or all_inputs(base)
    return {(name, key) for (name, key), now in all_inputs(image).items()
            if was.get((name, key)) != now and (
                (name, key) not in was
                or signature(kinds.load(base, name, key))
                != signature(kinds.load(image, name, key)))}


def _pinned():
    """The shipped ROM, to find moved blocks by; None if it is not there."""
    try:
        with open(default_rom(), 'rb') as f:
            rom = f.read()
    except OSError:
        return None
    return rom if hashlib.sha1(rom).hexdigest() == ROM_SHA1 else None


class Source:
    """A ROM file or a workspace folder.  refresh() reads or builds it again
    and gives a State; an edit that does not build leaves the last image."""

    def __init__(self, path, rom_path=None):
        self.path = os.path.abspath(path)
        self.workspace = os.path.isdir(self.path)
        self.rom_path = rom_path
        self.state = None
        self._ref = _pinned()
        self._base = None           # (Reader, all_inputs of it or None)

    def _build(self):
        """(base ROM, image) of the workspace."""
        # nothing is written: no list of files, no older workspace converted
        ws = Workspace(self.path, self.rom_path, keep_list=False)
        return ws.rom, ws.build()[0].result()

    def _reader(self, rom):
        return kinds.Reader(rom, self._ref)

    def _base_of(self, rom):
        if self._base is None or self._base[0].rom != rom:
            self._base = self._reader(rom), None
        return self._base[0]

    def refresh(self):
        start = time.time()
        old = self.state
        try:
            if not self.workspace:
                with open(self.path, 'rb') as f:
                    rom = f.read()
                if len(rom) < 0x1000000 or rom[0xAC:0xB0] != b'AFXE':
                    raise ValueError('not a Final Fantasy Tactics Advance '
                                     '(USA) image')
                base = self._base_of(rom)
                self.state = State(base, base, set(), [], time.time() - start)
                return self.state
            base_rom, image_rom = self._build()
            base = self._base_of(base_rom)
            image, changed = base, set()
            if image_rom != base_rom:
                if self._base[1] is None:
                    self._base = base, all_inputs(base)
                image = self._reader(image_rom)
                changed = differing(base, image, self._base[1])
        except (Exception, SystemExit) as e:
            errors = str(e).splitlines() or [type(e).__name__]
            self.state = self._kept(old, errors, time.time() - start)
            return self.state
        self.state = State(base, image, changed, [], time.time() - start)
        return self.state

    def _kept(self, old, errors, seconds):
        """The state after a refusal: the last good pictures, or at first the
        base ROM's."""
        if old:
            return old._replace(errors=errors, seconds=seconds)
        if not self.workspace:
            raise ValueError('\n'.join(errors))
        base = self._base_of(Workspace(self.path, self.rom_path).rom)
        return State(base, base, set(), errors, seconds)
