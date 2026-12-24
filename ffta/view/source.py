"""What the viewer shows: a ROM, or a workspace built to an image, and which
pictures of the image differ from its base ROM.  No Qt.  Nothing is written in
the folder or the ROM."""
import filecmp
import hashlib
import os
import shutil
import tempfile
import time
from typing import NamedTuple

from ffta.core.build import ROM_SHA1
from ffta.core.rompath import default_rom
from ffta.view import kinds
from ffta.workspace import EXPORT, Workspace, _files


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


def _current(path):
    """Whether the workspace's comparison copy is of this export, so that
    reading the workspace writes nothing."""
    try:
        with open(os.path.join(path, '.ffta', 'original.done')) as f:
            return f.read().strip() == EXPORT
    except OSError:
        return False


class _Mirror:
    """A workspace of another export, copied aside and brought up to date by
    the workspace's own code.  Later builds copy only what changed since: a
    file not edited becomes the new export's, as Workspace._upgrade has it."""

    def __init__(self, path, rom_path):
        self.path, self.rom_path = path, rom_path
        self.temp = tempfile.TemporaryDirectory(prefix='ffta-view-')
        self.copy = os.path.join(self.temp.name, 'ws')
        self.seen = None            # {name: stamp} as last copied

    def build(self):
        now = _files(self.path)
        if self.seen is None:
            def skip(folder, names):
                if folder == self.path:
                    return [n for n in names if n in ('build', '.git')]
                return ['cache'] if os.path.basename(folder) == '.ffta' else []

            shutil.copytree(self.path, self.copy, ignore=skip,
                            dirs_exist_ok=True)
        else:
            for rel in sorted(now.keys() | self.seen.keys()):
                if now.get(rel) != self.seen.get(rel):
                    self._take(rel)
            shutil.copyfile(os.path.join(self.path, 'mod.json'),
                            os.path.join(self.copy, 'mod.json'))
        try:
            image = Workspace(self.copy, self.rom_path).build()[0].result()
        except SystemExit as e:
            raise SystemExit(str(e).replace(self.copy + os.sep, ''))
        self.seen = now
        return image

    def _take(self, rel):
        """Put the workspace's file `rel` into the copy."""
        mine = os.path.join(self.path, rel)
        target = os.path.join(self.copy, rel)
        old = os.path.join(self.path, '.ffta', 'original', rel)
        new = os.path.join(self.copy, '.ffta', 'original', rel)
        if os.path.exists(mine):
            if os.path.exists(old) and os.path.exists(new) \
                    and filecmp.cmp(mine, old, shallow=False):
                mine = new
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copyfile(mine, target)
        elif os.path.exists(target):
            os.remove(target)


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
        self._mirror = None

    def _build(self):
        """(base ROM, image) of the workspace."""
        # reads mod.json only; the folder's list of files is not written
        ws = Workspace(self.path, self.rom_path, keep_list=False)
        base = ws.rom                                   # refuses another ROM
        if _current(ws.path):
            return base, ws.build()[0].result()
        if self._mirror is None:
            self._mirror = _Mirror(ws.path, self.rom_path)
        return base, self._mirror.build()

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
