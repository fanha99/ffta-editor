"""A data file as the workspace has it: every feature reads through this.

    found = files.of(folder)        # a workspace, or an assets folder
    found.find('stats/jobs.tsv')    # the root's file, else the game's
    found.listdir('screens/banks/worldmap')     # names in either
    found.rows('stats/jobs.tsv', keys=('id',))  # edited rows over the original
    found.was('dialogue.txt')       # as extracted: what an edit is told from
    found.data('dialogue.txt')      # the bytes at find(), None without a file
    found.was_data('dialogue.txt')  # the bytes at was()

A workspace holds what is edited; the rest is the ROM's own
(`Files(folder, shipped=game)`, ffta/shipped.py): data(), was_data() and rows()
write nothing on disk, find() and was() put the game's file in a temporary
folder.  An assets folder reads itself.  A folder with an .ffta/original has
the game's files there.
"""
import contextlib
import csv
import io
import os
import shutil
import tempfile

ORIGINAL = ('.ffta', 'original')
# cells that are text of their own form, so not read as numbers
TEXT = ('abilities',)


def read(path):
    """[{column: text}] of a spreadsheet, [] when there is none."""
    if not os.path.isfile(path):
        return []
    with open(path, 'rb') as f:
        return parse(f.read())


def parse(data):
    """read() of the bytes of a spreadsheet; None is one that is not there."""
    lines = io.StringIO((data or b'').decode('utf-8-sig'), newline='')
    return list(csv.DictReader((x for x in lines if not x.startswith('#')),
                               delimiter='\t', quoting=csv.QUOTE_NONE))


def _bytes(path):
    if not os.path.isfile(path):
        return None
    with open(path, 'rb') as f:
        return f.read()


class Files:
    def __init__(self, folder, original=None, shipped=None):
        """`original` is found in a workspace when not given; with `shipped`
        (a shipped.Shipped) there is none."""
        self.folder, self.shipped = folder, shipped
        if shipped is not None:
            original = None
        elif original is None:
            found = os.path.join(folder, *ORIGINAL)
            original = found if os.path.isdir(found) else None
        self.original = original

    def find(self, rel):
        """The path to read for `rel`, '/' between its parts."""
        path = os.path.join(self.folder, *rel.split('/'))
        if (self.shipped or self.original) and not os.path.exists(path):
            return self.was(rel)
        return path

    def was(self, rel):
        """The path of `rel` as extracted."""
        if self.shipped:
            return self.shipped.path(rel)
        return os.path.join(self.original or self.folder, *rel.split('/'))

    def data(self, rel):
        path = os.path.join(self.folder, *rel.split('/'))
        return _bytes(path) if os.path.exists(path) else self.was_data(rel)

    def was_data(self, rel):
        return self.shipped.read(rel) if self.shipped \
            else _bytes(self.was(rel))

    def listdir(self, rel):
        out = set(self.shipped.listdir(rel)) if self.shipped else set()
        for root in (self.folder, self.original):
            path = root and os.path.join(root, *rel.split('/'))
            if path and os.path.isdir(path):
                out.update(os.listdir(path))
        return sorted(out)

    @contextlib.contextmanager
    def whole(self, rel):
        """A folder with every file of folder `rel`: the root's own, or a
        temporary copy completed with the original's when it lacks some."""
        own = os.path.join(self.folder, *rel.split('/'))
        lacks = [n for n in self.shipped.listdir(rel)
                 if not os.path.exists(os.path.join(own, n))]
        if not lacks:
            yield own
            return
        with tempfile.TemporaryDirectory(prefix='ffta-whole-') as temp:
            out = os.path.join(temp, os.path.basename(own))
            if os.path.isdir(own):
                shutil.copytree(own, out)
            self.complete(rel, out)
            yield out

    def complete(self, rel, out=None):
        """Write the files folder `rel` lacks, as the ROM has them."""
        out = out or os.path.join(self.folder, *rel.split('/'))
        os.makedirs(out, exist_ok=True)
        for name in self.shipped.listdir(rel):
            path = os.path.join(out, name)
            if not os.path.exists(path):
                with open(path, 'wb') as f:
                    f.write(self.was_data(rel + '/' + name))

    def rows(self, rel, keys=('id',)):
        """The rows of a spreadsheet: the root's over the original's, told
        apart by the columns `keys`.  The root's may be only some rows, their
        cells empty, their numbers in hexadecimal; a row with a `copy` column
        starts as that one, a new last row of a pair of keys as the one before
        it."""
        mine = os.path.join(self.folder, *rel.split('/'))
        if not (self.shipped or self.original):
            return read(mine)
        out = {tuple(r.get(k) for k in keys): r
               for r in parse(self.was_data(rel))}
        for row in read(mine):
            key = tuple(row.get(k) for k in keys)
            base = out.get(key)
            if base is None:
                if row.get('copy'):
                    base = out.get((row['copy'],), {})
                elif len(keys) == 2 and str(row[keys[1]]).isdigit():
                    base = out.get((key[0], str(int(key[1]) - 1)), {})
                else:
                    base = {}
            cells = {k: v for k, v in row.items() if v not in (None, '')}
            for k, v in cells.items():
                if k not in TEXT and isinstance(v, str) \
                        and v.lower().startswith(('0x', '-0x')):
                    cells[k] = str(int(v, 0))
            out[key] = {**base, **cells}
        return list(out.values())


def of(source):
    """The Files of a folder, a workspace.Workspace or a Files."""
    if isinstance(source, Files):
        return source
    if hasattr(source, 'files'):
        return source.files
    if os.path.isfile(os.path.join(source, 'mod.json')) \
            and not os.path.isdir(os.path.join(source, *ORIGINAL)):
        from ffta.workspace import Workspace    # it reads this module
        return Workspace(source).files
    return Files(source)
