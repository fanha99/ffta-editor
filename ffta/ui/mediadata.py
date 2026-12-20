"""The art and music files of a workspace: screens, unit sprites, spell tiles
and songs.  A file is replaced by another; its content is what is edited."""
import hashlib
import os
import struct

SCREENS = ('title', 'menu', 'opening', 'ending', 'worldmap')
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
    """{entry: {file: digest}} of the extracted files, read when asked."""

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
        self.files, self.kinds = {}, {}     # entry -> its files, its kind
        for folder in SCREENS:
            self._each('screens/' + folder, '.png', 'screens_' + folder)
        for n in self._names('sprites'):
            files = ['sprites/%s/%s' % (n, f)
                     for f in self._names('sprites/' + n) if f.endswith('.png')]
            if files:
                self._add('sprites/' + n, 'sprite', files)
        self._each('spells/tiles', '.png', 'spell')
        self._each('music', '.mid', 'song')
        self.columns = {f for files in self.files.values() for f in files}
        self.seen = {}          # path -> ((mtime, size), digest)
        self.contents = {}      # digest -> the bytes, for undo
        self.original = _Original(self)

    def _names(self, rel):
        path = os.path.join(self.workspace.original, rel)
        return sorted(os.listdir(path)) if os.path.isdir(path) else []

    def _add(self, entry, kind, files):
        if kind in SECTIONS[self.name]:
            self.files[entry], self.kinds[entry] = files, kind

    def _each(self, folder, suffix, kind):
        for name in self._names(folder):
            if name.endswith(suffix):
                rel = '%s/%s' % (folder, name)
                self._add(rel, kind, [rel])

    def ids(self):
        return list(self.files)

    def original_path(self, rel):
        return os.path.join(self.workspace.original, rel)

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
            with open(path, 'wb') as f:
                f.write(data)
        elif os.path.isfile(path):      # undo of putting a lost file back
            os.remove(path)
        self.seen.pop(path, None)

    def changed(self, i, rel):
        return rel in self.files.get(i, ()) and \
            self.digest(self.workspace.at(rel)) != \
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
