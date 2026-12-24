"""The files of an export, made from the ROM only when one is asked for.

    game = Shipped(rom)
    game.read('stats/jobs.tsv')     # bytes, None when an export has no such file
    game.listdir('maps')            # names, [] when there is no such folder
    game.path('maps/005/tiles.png') # the same file on disk, for what needs a path

It is what a workspace's files are compared with and lie over (ffta/core/files.py).
The files are those export_assets writes, by the same functions, but one part at a
time: a map, a sprite set, a picture, or a step of the export.  A part stays in
memory; the one that takes half a minute is also kept in the temporary folder.
The pictures of whole maps (picture, ground and props.png) are left out: they
are only to be looked at, and nothing reads them.
"""
import contextlib
import hashlib
import io
import os
import struct
import sys
import tempfile
import threading
import zipfile

from ffta import __version__, export_assets
from ffta.core.arcfmt import OffsetArchive
from ffta.field import mapdata
from ffta.gfx import (bankimport, banks, portraits, screens_assets,
                      screens_export, sheets, sprites, spritewrite)
from ffta.gfx.screens_gba import write_indexed
from ffta.gfx.spells import assets as spells
from ffta.scene import assetdata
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
    'screens/banks/coverage.json': 'bank coverage', 'music/': 'music', 'icons/': 'item icons',
    'audio/': 'audio', 'font/': 'font', 'engine/': 'engine data',
    'engine/editor/': 'editor data', 'clan/': 'clan rules',
}
# the steps of engine/, each a part: label -> (the function, its files)
STEPS = {
    'engine opcodes': (None, ('opcodes.tsv',)),
    'engine events': (assetdata._events, ('events.tsv',)),
    'engine messages': (assetdata._messages, ('messages.tsv',)),
    'engine names': (assetdata._names, ('names.tsv', 'clan_names.tsv')),
    'engine sprites': (assetdata._sprites, ('sprites.json',)),
    'sprite colours': (assetdata._sprite_colours, ('sprite_palettes.tsv',)),
    'job colours': (assetdata._job_colours, ('job_colours.tsv',)),
    'engine portraits': (assetdata._portraits, ('portraits.json',)),
    'engine pictures': (assetdata._pictures, (
        'skies.tsv', 'paths.tsv', 'sines.tsv', 'palettes.tsv', 'tiles/')),
}
PLACES.update(('engine/' + name, label)
              for label, (_, names) in STEPS.items() for name in names)
NUMBERED = ('maps', 'sprites')      # a part for each folder NNN
PICTURES = ('screens', 'portraits', 'spells')   # a part for each picture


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


# parts that take long, kept on disk for the next process
SLOW = ('play data',)
_KEPT = 4                           # files of them, of other ROMs and versions


def _kept_path(rom, part):
    """Where a slow part of this ROM, made by this very code, is kept."""
    digest = hashlib.sha1(('%s %s ' % (__version__, part)).encode())
    digest.update(hashlib.sha1(rom).digest())
    here = os.path.dirname(os.path.abspath(__file__))
    found = [sys.executable] if getattr(sys, 'frozen', False) else [
        os.path.join(top, n) for top, _, names in os.walk(here)
        for n in names if n.endswith(('.py', '.json', '.tsv'))]
    for path in sorted(found):
        s = os.stat(path)
        digest.update(b'%s %d %d\n' % (path.encode('utf-8', 'replace'),
                                       s.st_size, s.st_mtime_ns))
    return os.path.join(tempfile.gettempdir(), 'ffta-parts',
                        digest.hexdigest() + '.zip')


def _read_kept(path):
    try:
        with zipfile.ZipFile(path) as z:
            return {name: z.read(name) for name in z.namelist()}
    except (OSError, zipfile.BadZipFile):
        return None


def _keep(path, files):
    """Best effort: a folder that cannot be written keeps none."""
    folder = os.path.dirname(path)
    temp = '%s.%d.tmp' % (path, os.getpid())
    try:
        os.makedirs(folder, exist_ok=True)
        with zipfile.ZipFile(temp, 'w', zipfile.ZIP_DEFLATED) as z:
            for name, data in files.items():
                z.writestr(name, data)
        os.replace(temp, path)
        old = sorted((os.path.join(folder, n) for n in os.listdir(folder)
                      if n.endswith('.zip')), key=os.path.getmtime)
        for path in old[:-_KEPT]:
            os.remove(path)
    except OSError:
        with contextlib.suppress(OSError):
            os.remove(temp)


_last = [None]


def of(rom):
    """The Shipped of an image: the last one again for the same image."""
    if _last[0] is None or _last[0].rom != rom:
        _last[0] = Shipped(rom)
    return _last[0]


class Shipped:
    def __init__(self, rom):
        self.rom = bytes(rom)
        self._parts = {}        # part -> {name: bytes}
        self._asked = {}        # sprite set -> whether it has pictures
        self._maps = {}         # number -> read_map()
        self._sets = self._colours = self._store = None
        self._apart = {}        # folder of PICTURES -> _places() of it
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

    def _has(self, top, number):
        """`number in _numbers(top)`, of the one."""
        if top == 'maps' or self._sets is not None:
            return number in self._numbers(top)
        if number not in self._asked:
            count = len(sprites.sprite_sets(self.rom, sprites.bases(self.rom)))
            self._asked[number] = number < count and bool(
                spritewrite.pictures(self.rom, number))
        return self._asked[number]

    def has(self, rel):
        """Whether there is a part for `rel`, which is not made."""
        return self._part(rel) is not None

    def _places(self, rel):
        """PLACES, and each picture and piece bank of a folder of PICTURES."""
        top = rel.partition('/')[0]
        if not rel:
            return PLACES
        if top not in PICTURES:
            return PLACES
        with self._lock:
            if top not in self._apart:
                try:
                    found = getattr(self, '_' + top)()
                except (ValueError, IndexError, struct.error) as e:
                    raise ValueError('cannot read %s from this ROM: %s'
                                     % (top, e)) from e
                self._apart[top] = {**PLACES, **found}
            return self._apart[top]

    def _portraits(self):
        count = OffsetArchive(self.rom, portraits.PORTRAITS).count
        return {'portraits/portrait%03d.png' % i: ('portrait', i)
                for i in range(count)}

    def _spells(self):
        return {'spells/tiles/%08X.png' % block: ('spell tiles', block)
                for block in spells.read_tiles(self.rom)}

    def _screens(self):
        self._items = {x.name: x for x in screens_export.pictures(self.rom)
                       + screens_assets.SHEETS}
        self._store = screens_export.Store(self.rom)
        # an item holds lists: a part has its name
        found = {'screens/%s.png' % name: ('screen', name)
                 for name in self._items}
        self._banks = {'screens/banks/%s/' % e['name']: e
                       for e in banks.known()}
        found.update((p, ('bank', p)) for p in self._banks)
        return found

    def _part(self, rel):
        """The part a file, or a folder within one part, is in; or None."""
        top, _, rest = rel.partition('/')
        if top in NUMBERED:
            number = rest.partition('/')[0]
            if len(number) == 3 and number.isdecimal() \
                    and self._has(top, int(number)):
                return top, int(number)
            return None
        places = self._places(rel)
        fits = [p for p in places if rel == p
                or p.endswith('/') and (rel + '/').startswith(p)]
        return places[max(fits, key=len)] if fits else None

    # ---- making a part -------------------------------------------------------
    def _write(self, part, out):
        rom = self.rom
        if part == 'audio':         # 'play data' has it too, but slowly
            playfiles.export(rom, os.path.join(out, 'audio'))
        elif part == 'bank coverage':
            bankimport.export_coverage(rom, os.path.join(out, 'screens'))
        elif part in STEPS:
            step = STEPS[part][0]
            assetdata.export(rom, out, only=(step,) if step else ())
        elif part == 'spell colours':
            spells.dump(rom, os.path.join(out, 'spells'), pictures=False)
        elif part[0] == 'spell tiles':
            spells.write_tiles(rom, os.path.join(out, 'spells'), part[1],
                               spells.read_tiles(rom)[part[1]])
        elif part[0] == 'portrait':
            write_indexed(
                os.path.join(out, 'portraits', 'portrait%03d.png' % part[1]),
                *portraits.picture(rom, part[1]), transparent=[0])
        elif part[0] == 'screen':
            item = self._items[part[1]]
            render = screens_export.render_sheet \
                if isinstance(item, screens_assets.Sheet) \
                else screens_export.render_picture
            write_indexed(os.path.join(out, 'screens', item.name + '.png'),
                          render(self._store, item),
                          screens_export.colours(rom, item.pal), [0])
        elif part[0] == 'bank':
            banks.export_bank(rom, self._store, self._banks[part[1]],
                              os.path.join(out, *part[1].split('/')))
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
            kept = part not in self._parts and part in SLOW \
                and _kept_path(self.rom, part)
            found = kept and _read_kept(kept)
            if found:
                self._parts[part] = found
            if part not in self._parts:
                with tempfile.TemporaryDirectory(prefix='ffta-part-') as temp:
                    try:
                        with contextlib.redirect_stdout(io.StringIO()):
                            self._write(part, temp)
                    except (Exception, SystemExit) as e:
                        label = part if isinstance(part, str) \
                            else ' '.join(map(str, part))
                        raise ValueError('cannot read %s from this ROM: %s' % (
                            label, str(e) or type(e).__name__)) from e
                    # a step may write files that are another part's
                    self._parts[part] = {
                        rel: data for rel, data in _taken(temp).items()
                        if self._part(rel) == part}
                if kept:
                    _keep(kept, self._parts[part])
            return self._parts[part]

    # ---- what is asked -------------------------------------------------------
    def map(self, number):
        """mapdata.read_map() of a map, not to be changed."""
        with self._lock:
            if number not in self._maps:
                self._maps[number] = mapdata.read_map(self.rom, number)
            return self._maps[number]

    def read(self, rel):
        part = self._part(rel)
        return None if part is None else self._files(part).get(rel)

    def listdir(self, rel=''):
        inside = rel + '/' if rel else ''
        if rel in NUMBERED:
            return ['%03d' % n for n in self._numbers(rel)]
        # parts further down are named without being made
        out = {p[len(inside):].split('/')[0] for p in self._places(rel)
               if p.startswith(inside) and p != inside}
        if not rel:
            return sorted(out.union(NUMBERED))
        part = self._part(rel)
        # pictures that are parts are named above, no need to draw them
        if part is not None and not (
                rel in ('portraits', 'spells/tiles')
                or rel.startswith('screens/') and isinstance(part, str)
                and not rel.startswith('screens/preview')):
            out.update(name[len(inside):].split('/')[0]
                       for name in self._files(part)
                       if name.startswith(inside))
        return sorted(out)

    def names(self, rel=''):
        """Every file under folder `rel`, or [rel] if it is a file."""
        inside = self.listdir(rel)
        if not inside:
            return [rel] if rel and self.read(rel) is not None else []
        return [name for n in inside
                for name in self.names(rel + '/' + n if rel else n)]

    def write(self, rel, out):
        """Put every file of names(rel) under the folder `out`."""
        for name in self.names(rel):
            path = os.path.join(out, *name.split('/'))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'wb') as f:
                f.write(self.read(name))

    def problems(self):
        """[(step of the export, why it cannot be read from this image)] of the
        steps every workspace needs, up to the music."""
        def maps():
            for number in self._numbers('maps'):
                self.map(number)
        pictures = {'portraits': 'portraits/', 'screens': 'screens/',
                    'spell colours': 'spells/'}
        out = []
        steps = export_assets.STEPS
        for label in steps[:steps.index('music') + 1]:
            try:
                if label == 'maps':
                    maps()
                elif label == 'unit sprites':
                    self._numbers('sprites')
                elif label in PLACES.values():
                    if label in pictures:
                        self._places(pictures[label])
                    self._files(label)
            except Exception as e:      # whatever a changed table leads to
                out.append((label, str(e) or type(e).__name__))
        return out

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
