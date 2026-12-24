"""The files of an export, made from the ROM only when one is asked for.

    game = Shipped(rom)
    game.read('stats/jobs.tsv')     # bytes, None when an export has no such file
    game.listdir('maps')            # names, [] when there is no such folder
    game.path('maps/005/tiles.png') # the same file on disk, for what needs a path

It stands where a workspace's .ffta/original does (ffta/core/files.py).  The
files are those export_assets writes, by the same functions, but one part at a
time: a map, a sprite set, or a step of the export.  A part stays in memory.
The pictures of whole maps (picture, ground and props.png) are left out: they
are only to be looked at, and nothing reads them.
"""
import contextlib
import io
import os
import tempfile
import threading

from ffta import export_assets
from ffta.field import mapdata
from ffta.gfx import sheets, sprites, spritewrite
from ffta.sound import playfiles

# where the files of a step of export_assets are: a folder ('/' at its end) or
# one file.  The longest that fits a name has it.
PLACES = {
    'stats/': 'data tables', 'names/': 'names', 'learn.tsv': 'learn lists',
    'laws/': 'laws', 'world/': 'world map', 'battles/': 'battle tables',
    'units/': 'units', 'ai/': 'AI rules', 'spells/': 'spell colours',
    'spells/data/': 'play data', 'scene/numbers.tsv': 'scene numbers',
    'scene/effects/': 'scene effects', 'scene/data/': 'play data',
    'dialogue.txt': 'dialogue', 'scripts.txt': 'scripts',
    'portraits/': 'portraits', 'screens/': 'screens',
    'screens/banks/': 'piece banks', 'music/': 'music', 'icons/': 'item icons',
    'audio/': 'audio', 'font/': 'font', 'engine/': 'engine data',
    'engine/editor/': 'editor data', 'clan/': 'clan rules',
}
NUMBERED = ('maps', 'sprites')      # a part for each folder NNN


def _taken(folder):
    """{'/'-separated name: bytes} of the files under `folder`."""
    out = {}
    for top, _, names in os.walk(folder):
        for name in names:
            path = os.path.join(top, name)
            with open(path, 'rb') as f:
                out[os.path.relpath(path, folder).replace(os.sep, '/')] = \
                    f.read()
    return out


class Shipped:
    def __init__(self, rom):
        self.rom = bytes(rom)
        self._parts = {}        # part -> {name: bytes}
        self._sets = self._colours = None
        self._folder = None     # of path(), made when first needed
        self._lock = threading.RLock()      # the editor builds in a thread

    # ---- which part has a file -----------------------------------------------
    def _numbers(self, top):
        """The numbers of the folders of maps/ or sprites/."""
        if top == 'maps':
            return range(1, mapdata.COUNT + 1)
        with self._lock:
            if self._sets is None:
                count = len(sprites.sprite_sets(self.rom,
                                                sprites.bases(self.rom)))
                self._sets = [n for n in range(count)
                              if spritewrite.pictures(self.rom, n)]
            return self._sets

    def _part(self, rel):
        """The part a file, or a folder within one part, is in; or None."""
        top, _, rest = rel.partition('/')
        if top in NUMBERED:
            number = rest.partition('/')[0]
            if len(number) == 3 and number.isdecimal() \
                    and int(number) in self._numbers(top):
                return top, int(number)
            return None
        fits = [p for p in PLACES if rel == p
                or p.endswith('/') and (rel + '/').startswith(p)]
        return PLACES[max(fits, key=len)] if fits else None

    # ---- making a part -------------------------------------------------------
    def _write(self, part, out):
        rom = self.rom
        if part == 'audio':         # 'play data' has it too, but slowly
            playfiles.export(rom, os.path.join(out, 'audio'))
        elif isinstance(part, str):
            export_assets.export(rom, out, only=part)
        else:
            top, number = part
            folder = os.path.join(out, top, '%03d' % number)
            if top == 'maps':
                mapdata.write_dir(mapdata.read_map(rom, number), folder)
                return
            bases = sprites.bases(rom)
            if self._colours is None:
                self._colours = sheets.palettes(rom, bases)
            spritewrite.export_frames(rom, number, folder)
            sheets.export_set(rom, number, folder, bases, self._colours)

    def _files(self, part):
        """{name: bytes} of a part; ValueError if the image has it not in the
        form the tools read (a modded one)."""
        with self._lock:
            if part not in self._parts:
                with tempfile.TemporaryDirectory(prefix='ffta-part-') as temp:
                    try:
                        with contextlib.redirect_stdout(io.StringIO()):
                            self._write(part, temp)
                    except (Exception, SystemExit) as e:
                        label = part if isinstance(part, str) \
                            else '%s/%03d' % part
                        raise ValueError('cannot read %s from this ROM: %s' % (
                            label, str(e) or type(e).__name__)) from e
                    # a step may write files that are another part's
                    self._parts[part] = {
                        rel: data for rel, data in _taken(temp).items()
                        if self._part(rel) == part}
            return self._parts[part]

    # ---- what is asked -------------------------------------------------------
    def read(self, rel):
        part = self._part(rel)
        return None if part is None else self._files(part).get(rel)

    def listdir(self, rel=''):
        inside = rel + '/' if rel else ''
        if rel in NUMBERED:
            return ['%03d' % n for n in self._numbers(rel)]
        # parts further down are named without being made
        out = {p[len(inside):].split('/')[0] for p in PLACES
               if p.startswith(inside) and p != inside}
        if not rel:
            return sorted(out.union(NUMBERED))
        part = self._part(rel)
        if part is not None:
            out.update(name[len(inside):].split('/')[0]
                       for name in self._files(part)
                       if name.startswith(inside))
        return sorted(out)

    def path(self, rel):
        """Where `rel` is on disk, in a folder that goes with this object.  The
        files of its folder are put there with it.  For a file an export does
        not have, a path at which there is nothing."""
        with self._lock:
            if self._folder is None:
                self._folder = tempfile.TemporaryDirectory(
                    prefix='ffta-shipped-', ignore_cleanup_errors=True)
            path = os.path.join(self._folder.name, *rel.split('/'))
            if self.read(rel) is not None and not os.path.exists(path):
                beside = rel.rpartition('/')[0]
                for name, data in self._files(self._part(rel)).items():
                    if name.rpartition('/')[0] == beside:
                        there = os.path.join(self._folder.name,
                                             *name.split('/'))
                        os.makedirs(os.path.dirname(there), exist_ok=True)
                        with open(there, 'wb') as f:
                            f.write(data)
            return path
