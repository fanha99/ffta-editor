"""The maps of a workspace: the terrain of each, and new ones made by copying
a map or from a picture.  Writes the folders under maps/."""
import os
import shutil

from ffta.field import mapdata, picmap, terrain

NEW = 'new'
CELLS = ['cell %d %d' % (x, y) for y in range(16) for x in range(16)]
FLAGS = (1, 2, 4, 8)        # no standing, water, mode 4 only, out of play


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


class _Original:
    """{map: {cell: text}} of the extracted maps, read when asked."""

    def __init__(self, workspace):
        self.workspace, self.seen = workspace, {}

    def get(self, i, default=None):
        if not 1 <= i <= terrain.COUNT:
            return default
        if i not in self.seen:
            self.seen[i] = _cells(os.path.join(
                self.workspace.original, 'maps', '%03d' % i, 'terrain.tsv'))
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
    columns = CELLS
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
        s = os.stat(path)
        key = s.st_mtime_ns, s.st_size
        if path not in self.read or self.read[path][0] != key:
            self.read[path] = key, _cells(path)
        return self.read[path][1]

    def get(self, i, column):
        return self.cells(i).get(column, '')

    def grid(self, i):
        """16 rows of 16 [height, flags]."""
        cells = self.cells(i)
        return [[tuple(int(v) for v in cells['cell %d %d' % (x, y)].split('/'))
                 for x in range(16)] for y in range(16)]

    def check(self, column, text):
        try:
            h, flags = (int(v) for v in text.split('/'))
        except ValueError:
            raise ValueError('a cell is height/flags, not %r' % text)
        if not (0 <= h <= 31 and 0 <= flags <= 255):
            raise ValueError('height 0..31, flags 0..255')
        return '%d/%d' % (h, flags)

    def set(self, i, column, text):
        cells = dict(self.cells(i))
        cells[column] = text
        rows = ['\t'.join(cells['cell %d %d' % (x, y)] for x in range(16))
                for y in range(16)]
        path = os.path.join(self.folder(i), 'terrain.tsv')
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

    def remove(self, i):
        """Move the newest added map to build/removed/: ids of others stay."""
        if i != self.ids()[-1] or not self.is_new(i):
            raise ValueError('only the last added map can be removed')
        folder = self.folder(i)
        base = self.workspace.at('build/removed/' + os.path.basename(folder))
        out, n = base, 1
        while os.path.exists(out):
            n += 1
            out = '%s-%d' % (base, n)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        shutil.move(folder, out)
        self.read.clear()
        return out
