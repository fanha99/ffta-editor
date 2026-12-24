"""The art and music files of a workspace: screens, unit sprites, spell tiles
and songs.  A file is replaced by another; its content is what is edited."""
import functools
import hashlib
import json
import os
import shutil
import struct

from ffta.gfx import sheets
from ffta.ui.spritesheet import Sheets

SCREENS = ('title', 'menu', 'opening', 'ending', 'worldmap')
# the empty sprite sets, in the order the game's tables take them
FREE_SETS = (112, 117, 186) + tuple(range(248, 256))
# a page of the window -> the kinds it lists; each kind has its own format
SECTIONS = {
    'screens': tuple('screens_' + f for f in SCREENS if f != 'worldmap'),
    'worldart': ('screens_worldmap',),
    'sprites': ('sprite',),
    'spells': ('spell',),
    'songs': ('song',),
}


def size_of(data):
    """(width, height) of a PNG, or None for anything else."""
    if data[:8] != b'\x89PNG\r\n\x1a\n' or len(data) < 24:
        return None
    return struct.unpack_from('>II', data, 16)


class _Original:
    """{entry: {file: digest}} of the game's own files, read when asked."""

    def __init__(self, media):
        self.media = media

    def get(self, i, default=None):
        if i not in self.media.files:
            return default
        return {rel: self.media.digest(self.media.original_path(rel))
                for rel in self.media.files[i]}

    def __getitem__(self, i):
        return self.get(i, {})


class Media:
    error = None
    fields = {}

    def __init__(self, workspace, section):
        self.name, self.workspace = section, workspace
        self.sheets = Sheets(workspace)
        self.cuts = {}          # donor -> the folder of its unedited PNGs
        self.seen = {}          # path -> ((mtime, size), digest)
        self.contents = {}      # digest -> the bytes, for undo
        self.original = _Original(self)

    # ---- what there is, found when the page is first opened -----------------
    @functools.cached_property
    def _found(self):
        """(entry -> its files, entry -> its kind, added sprite set -> the
        copied one)"""
        self._found = files, kinds, donors = {}, {}, {}
        if self.name in ('screens', 'worldart'):
            self._screens()
        elif self.name == 'sprites':
            # a set the game has is edited as its sheet, one added as its PNGs
            for n in self._names('sprites'):
                self._add('sprites/' + n, 'sprite',
                          ['sprites/%s/%s' % (n, sheets.SHEET)])
            for row in self._new_sets():
                self._take(int(row['set']), int(row['donor']))
        elif self.name == 'spells':
            self._each('spells/tiles', '.png', 'spell')
        elif self.name == 'songs':
            self._each('music', '.mid', 'song')
        return self._found

    @property
    def files(self):
        return self._found[0]

    @property
    def kinds(self):
        return self._found[1]

    @property
    def donors(self):
        return self._found[2]

    @property
    def columns(self):
        return {f for files in self.files.values() for f in files}

    # ---- added sprite sets: mod.json "campaign" "sprites" -------------------
    def _new_sets(self):
        return self.workspace.mod.get('campaign', {}).get('sprites', [])

    def _take(self, number, donor):
        entry = 'sprites/%03d' % number
        folder = self.workspace.at(entry)
        files = ['%s/%s' % (entry, f) for f in sorted(os.listdir(folder))
                 if f.endswith('.png') and f != sheets.SHEET] \
            if os.path.isdir(folder) else []
        if files:
            self.donors[entry] = donor
            self._add(entry, 'sprite', files)
        return entry

    def _write_mod(self):
        with open(self.workspace.at('mod.json'), 'w', encoding='utf-8') as f:
            json.dump(self.workspace.mod, f, indent=2)

    def is_new(self, i):
        return i in self.donors

    def free(self):
        """The number the next added sprite set takes, or None."""
        used = {int(r['set']) for r in self._new_sets()}
        return next((n for n in FREE_SETS if n not in used), None)

    def add_set(self, source):
        """A new set with the pictures of entry `source`, cut out of its
        sheet if the game has it; returns its entry."""
        number = self.free()
        if number is None:
            raise ValueError('no room for another sprite set')
        entry = 'sprites/%03d' % number
        donor = self.donors.get(source, int(source.rsplit('/', 1)[1]))
        if os.path.exists(self.workspace.at(entry)):
            raise ValueError('%s is in the way' % entry)
        if source in self.donors:
            shutil.copytree(self.workspace.at(source), self.workspace.at(entry))
        else:
            self.sheets.write(donor, self.workspace.at(entry))
        self.workspace.mod.setdefault('campaign', {}).setdefault(
            'sprites', []).append(
                {'set': number, 'donor': donor, 'dir': entry})
        self._write_mod()
        return self._take(number, donor)

    def removable(self, i):
        """Only the newest added set: the others keep their numbers."""
        rows = self._new_sets()
        return bool(rows) and i == 'sprites/%03d' % int(rows[-1]['set'])

    def users_of(self, i, tables):
        """The jobs and special units drawn with added set `i`."""
        number, out = int(i.rsplit('/', 1)[1]), []
        for name in ('jobs', 'specials'):
            table = tables[name]
            for k in table.ids():
                for column in ('sprite', 'water_sprite'):
                    if column in table.columns \
                            and str(table.get(k, column)).isdigit() \
                            and int(table.get(k, column)) == number:
                        out.append('%s %d' % (name, k))
        return out

    def remove_set(self, i):
        """Move the newest added set to build/removed/."""
        if not self.removable(i):
            raise ValueError('only the newest added set can be removed')
        aside = self.workspace.at('build/removed/' + i.replace('/', '-'))
        os.makedirs(os.path.dirname(aside), exist_ok=True)
        if os.path.exists(aside):
            shutil.rmtree(aside)
        shutil.move(self.workspace.at(i), aside)
        campaign = self.workspace.mod['campaign']
        campaign['sprites'].pop()
        if not campaign['sprites']:
            del campaign['sprites']
        if not campaign:
            del self.workspace.mod['campaign']
        self._write_mod()
        del self.files[i], self.kinds[i], self.donors[i]

    def _names(self, rel):
        try:
            return self.workspace.files.shipped.listdir(rel)
        except ValueError:          # a modded image that has them elsewhere
            return []

    def _add(self, entry, kind, files):
        if kind in SECTIONS[self.name]:
            self.files[entry], self.kinds[entry] = files, kind

    def _screens(self):
        """The screens' files, the bank sheets first (ffta/gfx/banks), then
        the rest; a tile sheet they cover only if it was edited."""
        for folder in SCREENS:
            for name in self._names('screens/banks/' + folder):
                rel = 'screens/banks/%s/%s/sheet.png' % (folder, name)
                self._add(rel, 'screens_' + folder, [rel])
        try:
            covered = {'screens/%s.png' % n for n in json.loads(
                self.workspace.files.was_data(
                    'screens/banks/coverage.json'))['covered']}
        except ValueError:
            covered = set()
        for folder in SCREENS:
            for name in self._names('screens/' + folder):
                rel = 'screens/%s/%s' % (folder, name)
                if name.endswith('.png') and (
                        rel not in covered or self.workspace.edited(rel)):
                    self._add(rel, 'screens_' + folder, [rel])

    def _each(self, folder, suffix, kind):
        for name in self._names(folder):
            if name.endswith(suffix):
                rel = '%s/%s' % (folder, name)
                self._add(rel, kind, [rel])

    def ids(self):
        return list(self.files)

    def original_path(self, rel):
        entry, _, name = rel.rpartition('/')
        if entry in self.donors:        # an added set starts as its donor
            return os.path.join(self._cut(self.donors[entry]), name)
        return self.workspace.was(rel)

    def _cut(self, donor):
        """A folder of the donor's pictures as the game has them, which an
        added set is compared with and restored from."""
        if donor not in self.cuts:
            folder = self.workspace.at('.ffta/cut/%03d' % donor)
            self.sheets.write(donor, folder, original=True)
            self.cuts[donor] = folder
        return self.cuts[donor]

    def digest(self, path):
        """Of the file at `path`, '' when there is none."""
        try:
            s = os.stat(path)
        except OSError:
            return ''
        key = s.st_mtime_ns, s.st_size
        if path not in self.seen or self.seen[path][0] != key:
            with open(path, 'rb') as f:
                self.seen[path] = key, hashlib.sha1(f.read()).hexdigest()
        return self.seen[path][1]

    def _keep(self, path):
        """Remember what is at `path`, so that it can be written back."""
        digest = self.digest(path)
        if digest and digest not in self.contents:
            with open(path, 'rb') as f:
                self.contents[digest] = f.read()
        return digest

    def get(self, i, rel):
        return self._keep(self.workspace.at(rel))

    def check(self, rel, source):
        """The digest of the file at `source`, if it can stand in for `rel`."""
        with open(source, 'rb') as f:
            data = f.read()
        with open(self.original_path(rel), 'rb') as f:
            was = f.read()
        if rel.endswith('.mid'):
            if data[:4] != b'MThd':
                raise ValueError('not a MIDI file')
        elif size_of(data) is None:
            raise ValueError('not a PNG')
        elif size_of(data) != size_of(was):
            raise ValueError('the picture is %dx%d, it must stay %dx%d'
                             % (size_of(data) + size_of(was)))
        digest = hashlib.sha1(data).hexdigest()
        self.contents[digest] = data
        return digest

    def set(self, i, rel, digest):
        path = self.workspace.at(rel)
        if digest:
            data = self.contents.get(digest)
            if data is None:            # the original, not yet read
                self._keep(self.original_path(rel))
                data = self.contents[digest]
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'wb') as f:
                f.write(data)
        elif os.path.isfile(path):      # undo of putting a lost file back
            os.remove(path)
        self.seen.pop(path, None)

    def changed(self, i, rel):
        if rel not in self.files.get(i, ()):
            return False
        if i not in self.donors:
            return self.workspace.edited(rel)
        return self.digest(self.workspace.at(rel)) != \
            self.digest(self.original_path(rel))

    def modified(self, i):
        return any(self.changed(i, rel) for rel in self.files[i])

    @property
    def rows(self):
        return [i for i in self.files if self.modified(i)]

    def reload_if_changed(self):
        moved = []
        for path, (key, _) in self.seen.items():
            try:
                s = os.stat(path)
            except OSError:
                moved.append(path)
                continue
            if (s.st_mtime_ns, s.st_size) != key:
                moved.append(path)
        for path in moved:
            del self.seen[path]
        return bool(moved)
