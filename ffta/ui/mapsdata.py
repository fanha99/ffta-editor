"""The maps of a workspace: the terrain of each, and new ones made by copying
a map or from a picture.  Writes the folders under maps/."""
import os
import shutil

from ffta.field import mapdata, picmap, terrain, tmx

NEW = 'new'
CELLS = ['cell %d %d' % (x, y) for y in range(16) for x in range(16)]
FLAGS = (1, 2, 4, 8)        # no standing, water, mode 4 only, out of play
SKY = 'sky'                 # the column "day night" of map.json


def new_maps(workspace):
    """Folder names of the added maps, in the order the build gives them ids."""
    root = workspace.at('maps')
    return sorted(n for n in os.listdir(root) if n.startswith(NEW)
                  and os.path.isfile(os.path.join(root, n, 'map.json')))


def folder_of(workspace, map_id):
    """The folder of map `map_id` under maps/, or None."""
    if 1 <= map_id <= terrain.COUNT:
        return workspace.at('maps/%03d' % map_id)
    added = new_maps(workspace)
    k = map_id - terrain.COUNT - 1
    return workspace.at('maps/' + added[k]) if 0 <= k < len(added) else None


def stamp(folder):
    """Changes when a file of the folder does."""
    out = []
    for name in sorted(os.listdir(folder)):
        s = os.stat(os.path.join(folder, name))
        out.append((name, s.st_mtime_ns, s.st_size))
    return tuple(out)


def _sky(workspace, folder):
    """"day night" of a map folder: its own, else its template's."""
    if not os.path.isfile(os.path.join(folder, 'map.json')):    # deleted
        folder = os.path.join(workspace.original, 'maps',
                              os.path.basename(folder))
    meta = mapdata.read_meta(folder)
    sky = meta.get('sky') or mapdata.read_meta(os.path.join(
        workspace.original, 'maps', '%03d' % meta['template']))['sky']
    return '%d %d' % tuple(sky)


class _Original:
    """{map: {column: text}} of the extracted maps, read when asked."""

    def __init__(self, workspace):
        self.workspace, self.seen = workspace, {}

    def get(self, i, default=None):
        if not 1 <= i <= terrain.COUNT:
            return default
        if i not in self.seen:
            folder = os.path.join(self.workspace.original, 'maps', '%03d' % i)
            self.seen[i] = _cells(os.path.join(folder, 'terrain.tsv'))
            self.seen[i][SKY] = _sky(self.workspace, folder)
        return self.seen[i]

    def __getitem__(self, i):
        return self.get(i, {})


def _cells(path):
    with open(path, encoding='utf-8-sig') as f:
        rows = [line.split() for line in f if line.strip()]
    if len(rows) != 16 or any(len(r) != 16 for r in rows):
        raise ValueError('%s: expected 16 rows of 16 cells' % path)
    return {'cell %d %d' % (x, y): rows[y][x]
            for y in range(16) for x in range(16)}


class Maps:
    name = 'maps'
    error = None
    columns = CELLS + [SKY]
    fields = {}

    def __init__(self, workspace):
        self.workspace = workspace
        self.original = _Original(workspace)
        self.read, self.compared = {}, {}
        self.listed = self._listing()

    # ---- which maps there are -----------------------------------------------
    def _listing(self):
        return tuple(new_maps(self.workspace))

    def ids(self):
        self.listed = self._listing()
        return list(range(1, terrain.COUNT + 1 + len(self.listed)))

    def is_new(self, i):
        return i > terrain.COUNT

    def folder(self, i):
        return folder_of(self.workspace, i)

    # ---- the terrain --------------------------------------------------------
    def cells(self, i):
        path = os.path.join(self.folder(i), 'terrain.tsv')
        if not self.is_new(i) and not os.path.isfile(path):     # deleted
            path = os.path.join(self.workspace.original, 'maps', '%03d' % i,
                                'terrain.tsv')
        s = os.stat(path)
        key = s.st_mtime_ns, s.st_size
        if path not in self.read or self.read[path][0] != key:
            self.read[path] = key, _cells(path)
        return self.read[path][1]

    def get(self, i, column):
        if column == SKY:
            return _sky(self.workspace, self.folder(i))
        return self.cells(i).get(column, '')

    def grid(self, i):
        """16 rows of 16 [height, flags]."""
        cells = self.cells(i)
        return [[tuple(int(v) for v in cells['cell %d %d' % (x, y)].split('/'))
                 for x in range(16)] for y in range(16)]

    def check(self, column, text):
        if column == SKY:
            try:
                day, night = (int(v) for v in text.split())
            except ValueError:
                raise ValueError('a sky is two numbers, not %r' % text)
            if not (0 <= day < mapdata.SKIES and 0 <= night < mapdata.SKIES):
                raise ValueError('a sky is 0..%d' % (mapdata.SKIES - 1))
            return '%d %d' % (day, night)
        try:
            h, flags = (int(v) for v in text.split('/'))
        except ValueError:
            raise ValueError('a cell is height/flags, not %r' % text)
        if not (0 <= h <= 31 and 0 <= flags <= 255):
            raise ValueError('height 0..31, flags 0..255')
        return '%d/%d' % (h, flags)

    def set_sky(self, i, text):
        folder = self.folder(i)
        meta = mapdata.read_meta(folder)
        meta['sky'] = [int(v) for v in text.split()]
        if not self.is_new(i):
            was = os.path.join(self.workspace.original, 'maps', '%03d' % i)
            rest = dict(mapdata.read_meta(was))
            rest.pop('sky', None)
            if text == self.original[i][SKY] \
                    and rest == {k: v for k, v in meta.items() if k != 'sky'}:
                # back to the game's: the very file that was extracted
                shutil.copyfile(os.path.join(was, 'map.json'),
                                os.path.join(folder, 'map.json'))
                return
        mapdata.write_meta(folder, meta)

    def set(self, i, column, text):
        if column == SKY:
            return self.set_sky(i, text)
        cells = dict(self.cells(i))
        cells[column] = text
        rows = ['\t'.join(cells['cell %d %d' % (x, y)] for x in range(16))
                for y in range(16)]
        path = os.path.join(self.folder(i), 'terrain.tsv')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', newline='\n') as f:
            f.write(''.join(r + '\n' for r in rows))
        self.read.pop(path, None)

    # ---- what was edited ----------------------------------------------------
    def changed(self, i, column):
        was = self.original.get(i)
        return bool(was) and self.get(i, column) != was.get(column)

    def modified(self, i):
        """A new map, or any file of a shipped one differs."""
        if self.is_new(i):
            return True
        folder = self.folder(i)
        now = stamp(folder)
        if i not in self.compared or self.compared[i][0] != now:
            was = os.path.join(self.workspace.original, 'maps', '%03d' % i)
            differs = False
            for name in os.listdir(was):
                path = os.path.join(folder, name)
                if not os.path.isfile(path):
                    differs = True
                    continue
                with open(path, 'rb') as a, \
                        open(os.path.join(was, name), 'rb') as b:
                    differs = differs or a.read() != b.read()
            self.compared[i] = now, differs
        return self.compared[i][1]

    @property
    def rows(self):
        return [i for i in self.ids() if self.modified(i)]

    def reload_if_changed(self):
        before, self.listed = self.listed, self._listing()
        moved = [p for p, (key, _) in self.read.items()
                 if not os.path.isfile(p)
                 or (os.stat(p).st_mtime_ns, os.stat(p).st_size) != key]
        for p in moved:
            del self.read[p]
        return bool(moved) or before != self.listed

    # ---- new maps -----------------------------------------------------------
    def _new_folder(self):
        """One that sorts after every added map, so that ids stay."""
        numbers = [int(n[len(NEW):]) for n in self._listing()
                   if n[len(NEW):].isdigit()]
        number = max(numbers, default=0) + 1
        path = self.workspace.at('maps/%s%02d' % (NEW, number))
        if number > 99 or terrain.COUNT + len(self._listing()) >= 0xFF \
                or os.path.exists(path):
            raise ValueError('no room for another map (maps/%s%02d)'
                             % (NEW, number))
        return path

    def copy(self, i):
        """A new map that starts as map `i`; returns its id."""
        source = self.folder(i)
        shutil.copytree(source, self._new_folder())
        return self.ids()[-1]

    def from_picture(self, path, area):
        """A new map whose ground is the picture at `path`, with units standing
        on the tiles x0, y0 .. x1, y1 of `area`; returns its id."""
        data = picmap.map_data(picmap.read_png(path), area)
        mapdata.write_dir(data, self._new_folder())
        return self.ids()[-1]

    def from_tiles(self, data, sheet=None):
        """A new map of `data` (ffta/field/tilesets.py), with a copy of the
        picture its tiles came from; returns its id."""
        folder = self._new_folder()
        mapdata.write_dir(data, folder)
        if sheet:
            shutil.copyfile(sheet, os.path.join(folder, tmx.SHEET))
        return self.ids()[-1]

    def remove(self, i):
        """Move the newest added map to build/removed/: ids of others stay."""
        if i != self.ids()[-1] or not self.is_new(i):
            raise ValueError('only the last added map can be removed')
        folder = self.folder(i)
        out = self._aside(os.path.basename(folder))
        shutil.move(folder, out)
        self.read.clear()
        return out

    def _aside(self, name):
        """A path under build/removed/ that nothing is at."""
        base = self.workspace.at('build/removed/' + name)
        out, n = base, 1
        while os.path.exists(out):
            n += 1
            out = '%s-%d' % (base, n)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        return out

    # ---- Tiled --------------------------------------------------------------
    def tiled_path(self, i):
        """Where map `i` is exported to."""
        return self.workspace.at('build/tiled/%s/map.tmx'
                                 % os.path.basename(self.folder(i)))

    def export_tiled(self, i):
        """(the .tmx of map `i`, where an earlier export went, or None)."""
        path = self.tiled_path(i)
        out, old = os.path.dirname(path), None
        if os.path.exists(out):         # it may hold work done in Tiled
            old = self._aside('tiled-' + os.path.basename(out))
            shutil.move(out, old)
        tmx.export(self.folder(i), out)
        return path, old

    def import_tiled(self, i, path):
        """Read a .tmx into map `i`; returns (new tiles, tiles recoloured,
        where the folder as it was is kept)."""
        folder = self.folder(i)
        kept = self._aside('before-import-' + os.path.basename(folder))
        shutil.copytree(folder, kept)
        try:
            added, recoloured = tmx.import_(path, folder)
        except Exception:
            shutil.rmtree(kept)         # nothing was written
            raise
        self.read.clear()
        return added, recoloured, kept
