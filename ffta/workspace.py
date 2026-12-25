#!/usr/bin/env python3
"""A mod workspace: a folder of what is edited, built back into a ROM.

    python -m ffta.workspace create DIR         an empty workspace
    python -m ffta.workspace export DIR [FILE]  the game's files, to edit them:
                                                a file, a folder, or all
    python -m ffta.workspace status DIR         what was edited, added
    python -m ffta.workspace diff DIR [FILE]    the edited cells and lines
    python -m ffta.workspace restore DIR FILE   bring back the ROM's version
    python -m ffta.workspace check DIR          build in memory, report errors
    python -m ffta.workspace build DIR          DIR/build/mod.gba, .bps, .ips
    python -m ffta.workspace play DIR           build, then run in the emulator
    python -m ffta.workspace save DIR [FILE]    the edits only, as a .fftamod
    python -m ffta.workspace open FILE DIR      a new workspace from a .fftamod
                                                or from a ROM built by one

A workspace may also be made from a modded image (`create --rom`): it is then
compared with that image and built on it.

Edit the files with any program: what changed is found by comparing each file
in DIR with the ROM's (ffta/shipped.py).  A file whose size and time are those in
DIR/.ffta/files.jsonl is not read again.  A file that is not there means "no
change".  `--rom PATH` names a ROM other than
rom/Final Fantasy Tactics Advance (USA).gba (FFTA_ROM does the same).  Folder layout: docs/workspace.md.
"""
import contextlib
import difflib
import glob
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile

from ffta import campaign, modfile
from ffta.export_assets import read_only
from ffta.core.rompath import MISSING, ROOT, default_rom
from ffta.battle import actors
from ffta import shipped
from ffta.core.build import ROM_SHA1, allow_base
from ffta.core.files import Files
from ffta.gfx.spells import playfiles as spellfiles
from ffta.sound import playfiles

FORMAT = 1

# campaign key -> the folder or file of the workspace that feeds it
WHOLE = {'stats': 'stats', 'laws': 'laws', 'worldmap': 'world', 'ai': 'ai',
         'scene': 'scene',
         'spells': 'spells', 'battles': 'battles', 'units': 'units/units.tsv',
         'clan_rules': 'clan/rules.tsv',
         'dialogue': 'dialogue.txt', 'scripts': 'scripts.txt',
         'names': 'names', 'learn': 'learn.tsv',
         'portraits': 'portraits', 'screens': 'screens', 'audio': 'audio'}
# raised when the export writes a file otherwise: what .ffta/files.jsonl says of
# the game's files is then found again
EXPORT = '33'
# keys of mod.json "campaign", passed to the build as they are
EXTRA = ('sprites', 'encounter_maps', 'redrawn_screens', 'music_voices')


def _accept(rom, base=None):
    """Refuse a ROM the workspace cannot be built on.  `base` is the SHA-1 of
    the modded image a workspace was made from, None for the shipped ROM."""
    digest = hashlib.sha1(rom).hexdigest()
    if digest != (base or ROM_SHA1):
        raise SystemExit(
            'this is not the ROM the workspace was made from\n'
            '  expected SHA-1 %s\n  got          %s' % (base or ROM_SHA1, digest))
    if base:
        _allow(rom)


def _allow(rom):
    try:
        return allow_base(rom)
    except ValueError as e:
        raise SystemExit(str(e))


def _files(root):
    """{'/'-separated name: (size, mtime_ns)} of every file under root, but
    hidden ones and build/."""
    out = {}

    def walk(path, prefix):
        try:
            with os.scandir(path) as entries:
                entries = list(entries)
        except OSError:
            return
        for entry in entries:
            name = entry.name
            if entry.is_dir():
                if not (name.startswith('.') or name == 'build' and not prefix
                        or entry.is_symlink()):
                    walk(entry.path, prefix + name + '/')
            elif not name.startswith('.'):
                try:
                    s = entry.stat()        # no extra system call on Windows
                    out[prefix + name] = s.st_size, s.st_mtime_ns
                except OSError:             # a broken link: reading says so
                    out[prefix + name] = None

    walk(root, '')
    return out


# What an earlier look found, so that an unchanged file is not read again:
# first a line about the list, then a line for each file looked at: [name, size
# and SHA-1 of the game's (null: the game has none), the size and mtime_ns of the
# workspace's, whether the two were equal]
LIST = '.ffta/files.jsonl'
LIST_FORMAT = 2
_SETTLED = 2 * 10 ** 9          # ns; a younger file can change within its stamp
# the same for files looked at by this process, which may save no list:
# file -> (its stamp, SHA-1 of the game's, whether they were equal)
_compared = {}


def _hash(path):
    with open(path, 'rb') as f:
        return hashlib.sha1(f.read()).hexdigest()


def _same(a, b):
    with open(a, 'rb') as x, open(b, 'rb') as y:
        return x.read() == y.read()


def _head(rom, body):
    return {'format': LIST_FORMAT, 'export': EXPORT, 'rom': rom,
            'sha1': hashlib.sha1(body).hexdigest()}


def _read_list(folder, rom):
    """{name: the rest of its line}, None if there is no list to trust."""
    try:
        with open(os.path.join(folder, *LIST.split('/')), 'rb') as f:
            head, _, body = f.read().partition(b'\n')
        if json.loads(head) != _head(rom, body):
            return None
        return {row[0]: row[1:]
                for row in map(json.loads, body.splitlines())}
    except (OSError, ValueError):
        return None


def _write_list(folder, listed, rom):
    """Replace the list at once; a folder that cannot be written keeps none."""
    body = ''.join(json.dumps([rel] + listed[rel]) + '\n'
                   for rel in sorted(listed)).encode('ascii')
    path = os.path.join(folder, *LIST.split('/'))
    temp = '%s.%d-%d.tmp' % (path, os.getpid(), threading.get_ident())
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(temp, 'wb') as f:
            f.write(json.dumps(_head(rom, body)).encode('ascii') + b'\n'
                    + body)
        os.replace(temp, path)
    except OSError:
        with contextlib.suppress(OSError):
            os.remove(temp)


class Workspace:
    def __init__(self, path, rom_path=None, keep_list=True):
        """`keep_list` False: the list of files is used but never written."""
        self.keep_list = keep_list
        self.path = os.path.abspath(path)
        # the whole export an older version kept beside the workspace
        self.original = os.path.join(self.path, '.ffta', 'original')
        try:
            with open(self.at('mod.json'), encoding='utf-8-sig') as f:
                self.mod = json.load(f)
        except FileNotFoundError:
            raise SystemExit('%s is not a workspace: no mod.json' % path)
        except ValueError as e:
            raise SystemExit('mod.json: %s' % e)
        if self.mod.get('format') != FORMAT:
            raise SystemExit('mod.json: format %r, this program reads %d'
                             % (self.mod.get('format'), FORMAT))
        self._rom_path, self._rom = rom_path, None
        self._game = self._listed = self._digest = None
        self._built = {}        # image(): steps -> (stamp, what it gives)

    def at(self, rel):
        return os.path.join(self.path, *rel.split('/'))

    @property
    def rom(self):
        if self._rom is None:
            note = self.at('.ffta/rom.txt')
            path = self._rom_path or os.environ.get('FFTA_ROM')
            if not path and os.path.exists(note):
                with open(note, encoding='utf-8') as f:
                    noted = f.read().strip()
                path = noted if os.path.isfile(noted) else None
            path = path or default_rom()
            if not os.path.isfile(path):
                raise SystemExit('ROM not found at %s: %s' % (path, MISSING))
            with open(path, 'rb') as f:
                self._rom = f.read()
            try:
                _accept(self._rom, self.mod.get('base_sha1'))
            except SystemExit:
                self._rom = None
                raise
        return self._rom

    @property
    def files(self):
        """The workspace's own files over the ROM's."""
        if self._game is None:
            self._game = Files(self.path, shipped=shipped.of(self.rom))
        return self._game

    # ---- a workspace of before, with every file of the game -----------------
    def convert(self):
        """Take the files that are as they were extracted out of a workspace
        made with all of them, and .ffta/original: the ROM has them.  Returns
        how many, None for a workspace that has no .ffta/original."""
        if not os.path.isdir(self.original):
            return None
        self.rom                        # without it nothing may go
        gone = [rel for rel in _files(self.path)
                if rel != 'mod.json' and self._as_extracted(rel)
                and not self._named(rel)]
        self._remove(gone)
        for name in ('original.done', 'files.jsonl'):
            with contextlib.suppress(FileNotFoundError):
                os.remove(self.at('.ffta/' + name))
        shutil.rmtree(self.at('.ffta/cache'), ignore_errors=True)
        shutil.rmtree(self.original)    # last: until then it is converted again
        self._listed = None
        return len(gone)

    def _as_extracted(self, rel):
        """Whether `rel` is a file an older version extracted, unedited."""
        was, mine = os.path.join(self.original, *rel.split('/')), self.at(rel)
        try:
            return os.path.getsize(was) == os.path.getsize(mine) \
                and _same(was, mine)
        except OSError:
            return False

    def _named(self, rel):
        """Whether `rel` is in a folder mod.json names, which the build reads
        as it is."""
        own = self.mod.get('campaign', {})
        named = [row.get('dir') for row in own.get('sprites', [])]
        if isinstance(own.get('redrawn_screens'), str):
            named.append(own['redrawn_screens'])
        return any(n and rel.startswith(n.replace('\\', '/').rstrip('/') + '/')
                   for n in named)

    def _remove(self, names):
        """Delete these files, and the folders that leaves empty."""
        folders = set()
        for rel in names:
            os.remove(self.at(rel))
            while '/' in rel:
                rel = rel.rpartition('/')[0]
                folders.add(rel)
        for rel in sorted(folders, key=len, reverse=True):
            with contextlib.suppress(OSError):      # something is left in it
                os.rmdir(self.at(rel))

    # ---- the game's files ---------------------------------------------------
    def export(self, rel=''):
        """Put the game's files of `rel`, a file or a folder ('' for all),
        into the workspace to be edited.  A file already there stays.  Returns
        the names written."""
        game, out = self.files.shipped, []
        found = game.names(rel)
        if not found:
            raise SystemExit('the game has no file %s' % rel)
        for name in found:
            path = self.at(name)
            if not os.path.exists(path):
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, 'wb') as f:
                    f.write(game.read(name))
                out.append(name)
        return out

    def find(self, rel):
        """The file to read for `rel`: the workspace's own, else (deleted
        means unchanged) the ROM's, in a temporary folder."""
        return self.files.find(rel)

    def was(self, rel):
        """The ROM's own `rel`, in a temporary folder."""
        return self.files.was(rel)

    def edited(self, rel):
        """Whether the workspace has a `rel` of its own that is not the
        game's.  Reads a file only if it changed since it was last looked at."""
        try:
            s = os.stat(self.at(rel))
        except OSError:
            return False
        return self._differs(rel, (s.st_size, s.st_mtime_ns))

    def edited_in(self, folder):
        """The names of the files right in `folder` that are edited(), but for
        those no build takes."""
        try:
            with os.scandir(self.at(folder)) as entries:
                found = [(e.name, e.stat()) for e in entries if e.is_file()]
        except OSError:
            return []
        return sorted(
            name for name, s in found if not read_only(folder + '/' + name)
            and self._differs(folder + '/' + name,
                              (s.st_size, s.st_mtime_ns)))

    def _differs(self, rel, stamp):
        return self._judge(rel, stamp)[0] != 'same'

    def _judge(self, rel, stamp):
        """(whether the workspace's `rel` is the 'same' as the game's, 'edited'
        or its 'own' where the game has none, whether the list learned
        something).  `stamp` is its size and mtime_ns, None for a file that
        cannot be looked at."""
        if os.path.isdir(self.original) and self._as_extracted(rel):
            return 'same', False        # not converted: nothing may be written
        if self._listed is None:
            self._listed = _read_list(self.path, self._rom_sha1()) or {}
        learned = rel not in self._listed
        if learned:
            data = self._game_data(rel)
            self._listed[rel] = [None, None] if data is None else [
                len(data), hashlib.sha1(data).hexdigest()]
        row = self._listed[rel]
        if row[1] is None:
            return 'own', learned
        equal, told = self._equal(rel, row, stamp)
        if told:
            self._listed[rel] = row[:2] + [*stamp, equal]
        return 'same' if equal else 'edited', learned or told

    def _rom_sha1(self):
        if self._digest is None:
            self._digest = hashlib.sha1(self.rom).hexdigest()
        return self._digest

    def _game_data(self, rel):
        try:
            return self.files.was_data(rel)
        except ValueError as e:         # a modded image that lacks this part
            if read_only(rel):
                return None
            raise SystemExit(str(e))

    def status(self):
        """{'modified' | 'added' | 'unknown' | 'readonly': [rel]}"""
        if self.keep_list:
            self.convert()
        now = _files(self.path)
        now.pop('mod.json', None)
        out = {k: [] for k in ('modified', 'added', 'unknown', 'readonly')}
        learned = False
        for rel in sorted(now):
            how, told = self._judge(rel, now[rel])
            learned |= told
            if how == 'own' and self._may_add(rel):
                out['added'].append(rel)
            elif how != 'same':
                out['readonly' if read_only(rel) else 'modified'
                    if how == 'edited' else 'unknown'].append(rel)
        if learned and self.keep_list:
            _write_list(self.path, self._listed, self._rom_sha1())
        return out

    def _equal(self, rel, row, stamp):
        """(whether the workspace's `rel` is the game's file of the list's
        `row`, whether the list may be told so)."""
        size, digest, *seen = row
        if stamp and stamp[0] != size:
            return False, False
        if stamp and seen[:2] == list(stamp):
            return seen[2], False
        path = self.at(rel)
        known = _compared.get(path)
        equal = known[2] if known and known[:2] == (stamp, digest) \
            else _hash(path) == digest
        settled = bool(stamp) and stamp[1] < time.time_ns() - _SETTLED
        if settled:
            _compared[path] = stamp, digest, equal
        return equal, settled

    def _may_add(self, rel):
        parts = rel.split('/')
        own = [row.get('dir') for row in
               self.mod.get('campaign', {}).get('sprites', [])]
        return (rel == 'new_battles.json' or rel.endswith('.md')
                or len(parts) == 2 and parts[0] == 'tilesets'
                and parts[1].endswith('.png')
                or len(parts) == 2 and parts[0] == 'scenes'
                and parts[1].endswith('.json')
                or len(parts) == 3 and parts[0] == 'maps'
                and parts[1].startswith('new')
                or any(d and rel.startswith(d.rstrip('/') + '/') for d in own)
                or len(parts) == 2 and parts[0] == 'music'
                and parts[1].endswith('.mid') and parts[1][:-4].isdigit()
                or len(parts) == 3 and parts[0] == 'sprites'
                and parts[2] in self._pictures(parts[1]))

    def _pictures(self, number):
        """The file names a shipped set's single pictures have.  An export has
        none (they are in sheet.png), one put there is still written."""
        data = self._game_data('sprites/%s/sprite.json' % number)
        if data is None:
            return ()
        return {cell['picture'] + '.png' for row in json.loads(data)['rows']
                for cell in row['frames'] if cell['cell']}

    def project(self, temp):
        """The campaign description of what was edited.  Each step gets a
        folder under `temp` with the edited files alone, or with the game's
        beside them where it reads those too."""
        status = self.status()
        changed = status['modified'] + status['added']
        game = self.files.shipped
        project = {}

        def lay(names):
            for rel in names:
                path = os.path.join(temp, *rel.split('/'))
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, 'wb') as f:
                    f.write(self.files.data(rel))

        for key, where in WHOLE.items():
            names = [r for r in changed
                     if r == where or r.startswith(where + '/')]
            if not names:
                continue
            if key in ('spells', 'scene'):
                names = spellfiles.wanted(names)
            elif key == 'audio':        # its rows are told from the game's
                game.write('audio', temp)
                os.rename(os.path.join(temp, 'audio'),
                          os.path.join(temp, 'audio' + playfiles.GAME))
            lay(names)
            project[key] = os.path.join(temp, *where.split('/'))

        def unit_of(top):
            return sorted({r.split('/')[1] for r in changed
                           if r.startswith(top + '/') and r.count('/') == 2})

        def merged(rel):
            """The game's folder with the edited files put over it."""
            game.write(rel, temp)
            lay(r for r in changed if r.startswith(rel + '/'))
            return os.path.join(temp, *rel.split('/'))

        maps = unit_of('maps')
        edited = {str(int(n)): merged('maps/' + n)
                  for n in maps if n.isdigit()}
        if edited:
            project['edited_maps'] = edited
        new = [self.at('maps/' + n) for n in maps if n.startswith('new')]
        if new:
            project['maps'] = new
        # an added set is built whole, by its campaign row
        added = {int(r['set']) for r in
                 self.mod.get('campaign', {}).get('sprites', [])}
        # a set's single pictures, and its sheet
        sets = {str(int(n)): merged('sprites/' + n)
                for n in unit_of('sprites')
                if n.isdigit() and int(n) not in added
                and any(r.startswith('sprites/%s/' % n)
                        and not r.endswith('/sheet.png') for r in changed)}
        if sets:
            project['sprite_edits'] = sets
        drawn = [merged('sprites/' + n) for n in unit_of('sprites')
                 if n.isdigit() and int(n) not in added
                 and 'sprites/%s/sheet.png' % n in changed]
        if drawn:
            project['sheets'] = drawn
        songs = {str(int(r[6:-4])): self.at(r) for r in changed
                 if r.startswith('music/') and r.endswith('.mid')}
        if songs:
            project['music'] = songs
        scenes = [self.at(r) for r in changed
                  if r.startswith('scenes/') and r.endswith('.json')]
        if scenes:
            project['scenes'] = scenes
        if 'new_battles.json' in changed:
            project['new_battles'] = self.at('new_battles.json')
        extra = self.mod.get('campaign', {})
        unknown = sorted(set(extra) - set(EXTRA))
        if unknown:
            raise SystemExit('mod.json: "campaign" takes %s, not %s'
                             % (', '.join(EXTRA), ', '.join(unknown)))
        project.update(extra)
        return project, status

    def image(self, steps):
        """(the ROM with the edits of these steps of campaign.build, {name of
        a new scene: its event}), kept until a file changes."""
        status = self.status()
        stamp = [json.dumps(self.mod, sort_keys=True)]
        for rel in status['modified'] + status['added']:
            s = os.stat(self.at(rel))
            stamp.append((rel, s.st_size, s.st_mtime_ns))
        kept = self._built.get(steps)
        if not kept or kept[0] != stamp:
            b = self.build(steps)[0]
            kept = self._built[steps] = stamp, (b.result(), dict(b.scenes))
        return kept[1]

    def build(self, steps=None):
        """(RomBuilder, steps, status); exits with every error found.  With
        `steps`, only those of campaign.build."""
        with tempfile.TemporaryDirectory() as temp:
            project, status = self.project(temp)
            if steps is not None:
                project = {k: v for k, v in project.items() if k in steps}
            try:
                b, done = campaign.build(self.rom, project, self.path)
            except (Exception, SystemExit) as first:
                errors = []
                # each step alone, with what it cannot do without
                needs = {'music': ('music_voices',),
                         'new_battles': ('maps', 'scenes'),
                         'sprites': ('stats',), 'sprite_edits': ('stats',),
                         'sheets': ('stats',),
                         'portraits': ('stats',)}
                for key, value in project.items():
                    if key == 'music_voices':
                        continue
                    alone = {key: value}
                    alone.update({k: project[k] for k in needs.get(key, ())
                                  if k in project})
                    try:
                        campaign.build(self.rom, alone, self.path)
                    except (Exception, SystemExit) as e:
                        errors.append('%s: %s' % (key, _why(e)))
                errors = errors or [_why(first)]
                raise SystemExit('not built:\n  ' + '\n  '.join(errors)
                                 .replace(temp + os.sep, '')
                                 .replace(self.path + os.sep, ''))
        return b, done, status


def _why(e):
    text = str(e) or type(e).__name__
    return text if isinstance(e, (ValueError, SystemExit, OSError)) \
        else '%s: %s' % (type(e).__name__, text)


def create(rom_path, out):
    """A workspace without edits on the shipped ROM, or on a modded image of it,
    which then is what the workspace is compared with and built on."""
    with open(rom_path, 'rb') as f:
        rom = f.read()
    digest = hashlib.sha1(rom).hexdigest()
    if digest != ROM_SHA1:
        holds = modfile.MAGIC in rom
        try:
            allow_base(rom)
        except ValueError as e:
            raise SystemExit('%s%s' % (e, '\nthis image holds the workspace '
                             'that built it: `open` it instead' if holds else ''))
        print('%s is a modded ROM: the workspace builds on it' % rom_path)
        if holds:
            print('it holds the workspace that built it: `open` it to go on '
                  'with those edits')
    if os.path.exists(out) and os.listdir(out):
        raise SystemExit('%s is not empty' % out)
    if digest != ROM_SHA1:
        for label, why in shipped.of(rom).problems():
            raise SystemExit('cannot read %s: %s' % (label, why))
    os.makedirs(os.path.join(out, '.ffta'), exist_ok=True)
    with open(os.path.join(out, '.ffta', 'rom.txt'), 'w',
              encoding='utf-8') as f:
        f.write(os.path.abspath(rom_path))
    mod = {'format': FORMAT, 'name': os.path.basename(os.path.abspath(out)),
           'version': '0.1', 'author': '', 'campaign': {}}
    if digest != ROM_SHA1:
        mod['base_sha1'] = digest
    with open(os.path.join(out, 'mod.json'), 'w', encoding='utf-8') as f:
        json.dump(mod, f, indent=2)
    # for a user who keeps the workspace under git: leave the program's own
    # folders out, and never let git rewrite a file's line ends
    for name, text in (('.gitignore', '.ffta/\nbuild/\n'),
                       ('.gitattributes', '* -text\n')):
        with open(os.path.join(out, name), 'w', newline='\n') as f:
            f.write(text)
    print('a workspace without edits -> %s' % out)


def report(status):
    notes = {'readonly': 'read only, the build ignores the change',
             'unknown': 'not a name the build knows: ignored'}
    if not any(status.values()):
        print('no changes')
    for kind, names in status.items():
        if names:
            print('%s (%d)%s' % (kind, len(names), ': ' + notes[kind]
                                 if kind in notes else ''))
            for name in names[:40]:
                print('    ' + name)
            if len(names) > 40:
                print('    ... and %d more' % (len(names) - 40))


def diff(ws, only=None):
    for rel in ws.status()['modified']:
        if only and rel != only:
            continue
        if not rel.endswith(('.tsv', '.txt', '.json')):
            print('%s: binary file changed' % rel)
            continue
        sides = [data.decode('utf-8-sig', 'replace').splitlines()
                 for data in (ws.files.was_data(rel), ws.files.data(rel))]
        for line in difflib.unified_diff(*sides, 'rom/' + rel, rel, n=1,
                                         lineterm=''):
            print(line)


def restore(ws, rel):
    """Take the workspace's own version of a file or folder of the game away:
    the ROM's is used again.  What was added stays."""
    ws.convert()
    rel = rel.replace('\\', '/').rstrip('/')
    if rel.startswith(('.', '/')) or '..' in rel.split('/') \
            or not ws.files.shipped.names(rel):
        raise SystemExit('%s is not a file of the game' % rel)
    ws._remove([r for r in _files(ws.path)
                if (r == rel or r.startswith(rel + '/'))
                and ws._game_data(r) is not None])
    print('restored %s' % rel)


def write_build(ws):
    b, done, status = ws.build()
    # "embed": false in mod.json leaves the sources out of the image
    if done and ws.mod.get('embed', True) and any(
            status[k] for k in ('modified', 'added')):
        try:
            modfile.embed(b, modfile.pack(ws, status)[1])
        except ValueError as e:
            print('warning: the image does not keep the workspace (%s): it '
                  'cannot be opened again' % e)
    out = ws.at('build')
    os.makedirs(out, exist_ok=True)
    patches = [('gba', b.result()), ('bps', b.patch('bps'))]
    if len(b.result()) <= 0x1000000:     # IPS cannot address past 16 MiB
        patches.append(('ips', b.patch('ips')))
    elif os.path.exists(os.path.join(out, 'mod.ips')):
        os.remove(os.path.join(out, 'mod.ips'))
    for ext, data in patches:
        with open(os.path.join(out, 'mod.' + ext), 'wb') as f:
            f.write(data)
    for key, n in done:
        print('%-16s %7d byte(s) changed in place or repointed' % (key, n))
    warn(ws, b, status)
    print('%s\n-> %s' % (b.summary(), os.path.join(out, 'mod.gba')))
    return os.path.join(out, 'mod.gba')


def warn(ws, b, status):
    for line in getattr(b, 'notes', ()):
        print('note: ' + line)
    for kind in ('unknown', 'readonly'):
        for name in status[kind]:
            print('warning: %s is ignored (%s)' % (name, kind))
    for problem in actors.check(ws.rom, b.result()):
        print('warning: ' + actors.describe(problem))


def save(ws, out=None):
    out = out or ws.at('build/%s.fftamod' % os.path.basename(ws.path))
    files, status = modfile.save(ws, out)
    for kind in ('unknown', 'readonly'):
        for name in status[kind]:
            print('warning: %s is not saved (%s)' % (name, kind))
    print('%d file(s) -> %s (%d bytes)'
          % (len(files), out, os.path.getsize(out)))


def open_mod(mod_path, out, rom_path):
    rom_path = rom_path or default_rom()
    if not os.path.isfile(rom_path):
        raise SystemExit('ROM not found at %s: %s' % (rom_path, MISSING))
    try:
        with zipfile.ZipFile(io.BytesIO(modfile.source(mod_path))) as z:
            with open(rom_path, 'rb') as f:
                modfile.read_mod(z, f.read())   # refuse before extracting
            create(rom_path, out)
            count = len(modfile.overlay(z, Workspace(out, rom_path)))
    except (zipfile.BadZipFile, KeyError, ValueError, OSError) as e:
        raise SystemExit('%s: %s' % (mod_path, e))
    print('%d file(s) from %s' % (count, mod_path))


def emulator(rom):
    """The command that plays `rom` in a window: $RECOMP, else mGBA from
    thirdparty/ or PATH, else gba-recomp."""
    recomp = os.environ.get('RECOMP')
    if recomp:
        return [recomp, 'play', rom]
    for name, verb in (('mGBA', []), ('recomp', ['play'])):
        found = glob.glob(os.path.join(ROOT, 'thirdparty', '**', name + (
            '.exe' if os.name == 'nt' else '')), recursive=True)
        exe = next((p for p in found if os.path.isfile(p)), None) \
            or shutil.which(name)
        if exe:
            return [exe, *verb, rom]
    raise SystemExit('no emulator: put mGBA in thirdparty/ '
                     '(see thirdparty/README.md)')


def main(argv):
    argv = list(argv)
    rom_path = None
    if '--rom' in argv:
        i = argv.index('--rom')
        rom_path = argv[i + 1]
        del argv[i:i + 2]
    takes = {'create': (2, 3), 'status': (2,), 'diff': (2, 3), 'restore': (3,),
             'check': (2,), 'build': (2,), 'play': (2,), 'save': (2, 3),
             'open': (3,), 'export': (2, 3)}
    if not argv or len(argv) not in takes.get(argv[0], ()):
        print(__doc__)
        return 2
    command = argv[0]
    if command == 'create':
        source = argv[1] if len(argv) == 3 else rom_path or default_rom()
        if not os.path.isfile(source):
            raise SystemExit('ROM not found at %s: %s' % (source, MISSING))
        create(source, argv[-1])
        return 0
    if command == 'open':
        open_mod(argv[1], argv[2], rom_path)
        return 0
    ws = Workspace(argv[1], rom_path)
    if command == 'status':
        report(ws.status())
    elif command == 'diff':
        diff(ws, argv[2].replace('\\', '/') if len(argv) == 3 else None)
    elif command == 'export':
        try:
            names = ws.export(argv[2].replace('\\', '/').strip('/')
                              if len(argv) == 3 else '')
        except ValueError as e:
            raise SystemExit(str(e))
        print('%d file(s) written to %s; those already there are as they were'
              % (len(names), ws.path))
    elif command == 'restore':
        restore(ws, argv[2])
    elif command == 'check':
        b, done, status = ws.build()
        warn(ws, b, status)
        print('ok: %s' % (', '.join(k for k, _ in done) or 'no changes'))
    elif command == 'build':
        write_build(ws)
    elif command == 'save':
        save(ws, argv[2] if len(argv) == 3 else None)
    else:
        return subprocess.call(emulator(write_build(ws)))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
