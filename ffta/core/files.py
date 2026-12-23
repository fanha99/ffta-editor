"""A data file as the workspace has it: every feature reads through this.

    found = files.of(folder)        # a workspace, or an assets folder
    found.find('stats/jobs.tsv')    # the root's file, else .ffta/original's
    found.listdir('screens/banks/worldmap')     # names in either
    found.rows('stats/jobs.tsv', keys=('id',))  # edited rows over the original
    found.was('dialogue.txt')       # as extracted: what an edit is told from

A workspace keeps what was extracted in .ffta/original; a file deleted from the
root counts as unchanged.  An assets folder has no such copy and reads itself.
"""
import csv
import os

ORIGINAL = ('.ffta', 'original')
# cells that are text of their own form, so not read as numbers
TEXT = ('abilities',)


def read(path):
    """[{column: text}] of a spreadsheet, [] when there is none."""
    if not os.path.isfile(path):
        return []
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(
            (x for x in f if not x.startswith('#')), delimiter='\t',
            quoting=csv.QUOTE_NONE))


class Files:
    def __init__(self, folder, original=None):
        """`original` is found in a workspace when not given."""
        self.folder = folder
        if original is None:
            found = os.path.join(folder, *ORIGINAL)
            original = found if os.path.isdir(found) else None
        self.original = original

    def find(self, rel):
        """The path to read for `rel`, '/' between its parts."""
        path = os.path.join(self.folder, *rel.split('/'))
        if self.original and not os.path.exists(path):
            return os.path.join(self.original, *rel.split('/'))
        return path

    def was(self, rel):
        """The path of `rel` as extracted."""
        return os.path.join(self.original or self.folder, *rel.split('/'))

    def listdir(self, rel):
        out = set()
        for root in (self.folder, self.original):
            path = root and os.path.join(root, *rel.split('/'))
            if path and os.path.isdir(path):
                out.update(os.listdir(path))
        return sorted(out)

    def rows(self, rel, keys=('id',)):
        """The rows of a spreadsheet: the root's over the original's, told
        apart by the columns `keys`.  The root's may be only some rows, their
        cells empty, their numbers in hexadecimal; a row with a `copy` column
        starts as that one, a new last row of a pair of keys as the one before
        it."""
        mine = os.path.join(self.folder, *rel.split('/'))
        if not self.original:
            return read(mine)
        out = {tuple(r.get(k) for k in keys): r for r in read(self.was(rel))}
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
    if hasattr(source, 'original'):
        return Files(source.path, source.original)
    return Files(source)
