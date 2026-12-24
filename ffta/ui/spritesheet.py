"""The pictures of a shipped sprite set, from its sheet.png (gfx/sheets.py).

sheet.png is the workspace's own; sprite.json and frames.tsv are the game's,
which it was drawn for.  A picture is cut out of its cell by the rectangles of
its objects: that is how an added set gets its single pictures.  A single picture put into a shipped set's folder is still
built, so it shows, with what the sheet changes drawn over it."""
import csv
import json
import os
import shutil

from ffta.gfx import ownpal, sheets, spritewrite
from ffta.gfx import sprites as sp
from ffta.gfx.screens_gba import read_indexed, write_indexed
from ffta.ui.data import engine


def _signed(text):
    """A signed 16-bit number as frames.tsv writes it, 0..0xFFFF."""
    v = int(text)
    return v - 0x10000 if v >= 0x8000 else v


class Sheets:
    def __init__(self, workspace):
        self.ws = workspace
        self.seen = {}          # key -> what a file held
        self.shared = None

    def _once(self, path, make, *key):
        """`make()`, again only when the file at `path` has changed."""
        s = os.stat(path)
        key = (path, *key)
        stamp = s.st_mtime_ns, s.st_size
        if key not in self.seen or self.seen[key][0] != stamp:
            self.seen[key] = stamp, make()
        return self.seen[key][1]

    def _original(self, number, name):
        return self.ws.was('sprites/%03d/%s' % (number, name))

    def has(self, number):
        return self.ws.files.shipped.has('sprites/%03d' % number)

    def plain(self, number):
        """Whether the set looks as the game has it: its sheet is not edited
        and no single picture was put beside it."""
        folder = 'sprites/%03d' % number
        try:
            names = os.listdir(self.ws.at(folder))
        except OSError:
            return True
        return all(n == sheets.SHEET or not n.endswith('.png')
                   for n in names) \
            and not self.ws.edited(folder + '/' + sheets.SHEET)

    def meta(self, number):
        path = self._original(number, sheets.META)

        def make():
            with open(path, encoding='utf-8') as f:
                return json.load(f)
        return self._once(path, make)

    def read(self, number, original=False):
        """(rows of colour numbers, own colours or None) of the sheet, as
        the build reads it: saved in other colours, it is reduced to 15."""
        rel = 'sprites/%03d/%s' % (number, sheets.SHEET)
        path = self.ws.at(rel) if not original and self.ws.edited(rel) \
            else self.ws.was(rel)
        meta = self.meta(number)

        def make():
            rows, found = sheets.read(path, meta)
            colours = None if found is None \
                else [(0, 0, 0)] + [ownpal.rgb(v) for v in found]
            return rows, colours
        return self._once(path, make, number)

    def places(self, number):
        """{(action, k): (flip_x, flip_y, dx, dy)} of the k-th frame of an
        action as sprite.json counts them: without the event rows."""
        path = self._original(number, spritewrite.SHEET)

        def make():
            out, count = {}, {}
            with open(path, encoding='utf-8-sig', newline='') as f:
                for r in csv.DictReader(f, delimiter='\t'):
                    if int(r['command']) == sp.EVENT:
                        continue
                    action = int(r['action'])
                    k = count.get(action, 0)
                    count[action] = k + 1
                    out[action, k] = (int(r['flip_x']), int(r['flip_y']),
                                      _signed(r['dx']), _signed(r['dy']))
            return out
        return self._once(path, make)

    def objects(self, name):
        """[(x, y, w, h)] of picture `name`, from the unit's position."""
        oam = int(name.split('.')[0].split('_')[1], 16)
        return [(x, y - 256 if y >= 128 else y, w, h)
                for x, y, w, h, _ in sp.frame_sprites(self.ws.rom, oam)]

    def box(self, name, place):
        """(left, top, right, bottom) of picture `name` as a frame places it,
        from the unit's position."""
        found = self.objects(name)
        left = min(x for x, _, _, _ in found)
        top = min(y for _, y, _, _ in found)
        right = max(x + w for x, _, w, _ in found)
        bottom = max(y + h for _, y, _, h in found)
        flip_x, flip_y, dx, dy = place
        if flip_x:
            left, right = -right, -left
        if flip_y:
            top, bottom = -bottom, -top
        return left + dx, top + dy, right + dx, bottom + dy

    def region(self, number, rows, cell, box):
        """The pixels of `box` (from the unit's position) in cell `cell` of
        sheet `rows`; a null cell is blank."""
        meta = self.meta(number)
        width, height = meta['cell']
        ax, ay = meta['anchor']
        left, top, right, bottom = box
        out = [bytearray(right - left) for _ in range(bottom - top)]
        if cell:
            column, row = cell
            for y in range(max(top + ay, 0), min(bottom + ay, height)):
                line = rows[row * height + y]
                for x in range(max(left + ax, 0), min(right + ax, width)):
                    out[y - ay - top][x - ax - left] = line[column * width + x]
        return out

    def shown(self, number, rows, was, name, cell, box, place):
        """The pixels of a frame's picture: its cell of sheet `rows`, over the
        folder's own PNG of the picture if there is one (the build writes that
        first, then what the sheet changes from `was`)."""
        part = self.region(number, rows, cell, box)
        path = self.ws.at('sprites/%03d/%s' % (number, name)) if name else None
        if not path or not os.path.isfile(path):
            return part

        def make():
            return read_indexed(path)[0]
        single = self._once(path, make)
        flip_x, flip_y = place[:2]
        out = [bytearray(line) for line in (single[::-1] if flip_y
                                            else single)]
        if flip_x:
            out = [line[::-1] for line in out]
        if (len(out), len(out[0])) != (len(part), len(part[0])):
            return part                     # the build refuses it
        before = self.region(number, was, cell, box)
        for y, line in enumerate(part):
            for x, v in enumerate(line):
                if v != before[y][x]:
                    out[y][x] = v
        return out

    # ---- single pictures -----------------------------------------------------
    def cut(self, number, original=False):
        """({name: rows} of every picture of the set, own colours or None).
        A picture shown by several cells is taken from an edited one."""
        rows, colours = self.read(number, original)
        was = rows if original else self.read(number, True)[0]
        places = self.places(number)
        found, edited = {}, set()
        for told in self.meta(number)['rows']:
            for k, frame in enumerate(told['frames']):
                if not frame['cell']:
                    continue
                name = frame['picture'] + '.png'
                if name in edited:
                    continue
                flip_x, flip_y, _, _ = place = places[told['action'], k]
                box = self.box(name, place)
                part = self.region(number, rows, frame['cell'], box)
                changed = rows is not was \
                    and part != self.region(number, was, frame['cell'], box)
                if not original:
                    part = self.shown(number, rows, was, name, frame['cell'],
                                      box, place)
                if name in found and not changed:
                    continue
                if flip_x:
                    part = [line[::-1] for line in part]
                found[name] = part[::-1] if flip_y else part
                if changed:
                    edited.add(name)
        return found, colours

    def palette(self, colours=None):
        """The 16 colours a single picture is written with."""
        if colours is None:
            if self.shared is None:
                words = next(r['colours'] for r in
                             engine(self.ws, 'sprite_palettes')
                             if (r['table'], int(r['index'])) == ('shared', 0))
                self.shared = [ownpal.rgb(int(w, 16)) for w in words.split()]
            colours = self.shared
        return list(colours) + [(0, 0, 0)] * (16 - len(colours))

    def write(self, number, folder, original=False):
        """The single pictures of set `number` and its frames.tsv, into
        `folder`: what an added set is made of."""
        found, colours = self.cut(number, original)
        pal = self.palette(colours)
        os.makedirs(folder, exist_ok=True)
        for name, rows in found.items():
            write_indexed(os.path.join(folder, name), rows, pal,
                          transparent=[0])
        shutil.copyfile(
            self._original(number, spritewrite.SHEET) if original
            else self.ws.find('sprites/%03d/%s' % (number, spritewrite.SHEET)),
            os.path.join(folder, spritewrite.SHEET))
