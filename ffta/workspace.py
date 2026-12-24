#!/usr/bin/env python3
"""A mod workspace: every editable asset in one folder, built back into a ROM.

    python -m ffta.workspace create DIR   extract everything into DIR
    python -m ffta.workspace status DIR         what was edited, added, removed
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
with the copy extracted from the ROM, kept in DIR/.ffta/original.  A file whose
size and time are those in DIR/.ffta/files.jsonl is not read again.  A file that
is missing means "no change".  `--rom PATH` names a ROM other than
rom/Final Fantasy Tactics Advance (USA).gba (FFTA_ROM does the same).  Folder layout: docs/workspace.md.
"""
import contextlib
import csv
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

from ffta import campaign, export_assets, modfile
from ffta.export_assets import STEPS, read_only
from ffta.core.rompath import MISSING, ROOT, default_rom
from ffta.battle import actors
from ffta import shipped
from ffta.core.build import ROM_SHA1, allow_base
from ffta.core.files import Files
from ffta.gfx.spells import playfiles as spellfiles

FORMAT = 1

# campaign key -> the folder or file of the workspace that feeds it
WHOLE = {'stats': 'stats', 'laws': 'laws', 'worldmap': 'world', 'ai': 'ai',
         'scene': 'scene',
         'spells': 'spells', 'battles': 'battles', 'units': 'units/units.tsv',
         'clan_rules': 'clan/rules.tsv',
         'dialogue': 'dialogue.txt', 'scripts': 'scripts.txt',
         'names': 'names', 'learn': 'learn.tsv',
         'portraits': 'portraits', 'screens': 'screens', 'audio': 'audio'}
# the format of .ffta/original: raised when the export writes new files
EXPORT = '30'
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


def _extract(rom, out, failed=None, only=None):
    """export_assets.export; on a modded image a step that only makes
    reference files may fail."""
    if hashlib.sha1(rom).hexdigest() == ROM_SHA1 or failed is not None:
        return export_assets.export(rom, out, failed, only)
    errors = []
    export_assets.export(rom, out, errors, only)
    needed = [e for e in errors
              if STEPS.index(e[0]) <= STEPS.index('music')]
    if needed:
        raise SystemExit('cannot extract %s: %s' % needed[0])
    for label, why in errors:
        print('warning: no %s from this ROM (%s)' % (label, why))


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
# first a line about the list, then a line for each file of .ffta/original:
# [name, its size, its SHA-1] and, once the workspace's own file has been read,
# [.., that file's size, its mtime_ns, whether the two were equal]
LIST = '.ffta/files.jsonl'
LIST_FORMAT = 1
_SETTLED = 2 * 10 ** 9          # ns; a younger file can change within its stamp
_BACKDATE = 3600 * 10 ** 9      # ns
# the same for files looked at by this process, which may save no list:
# file -> (its stamp, its original's SHA-1, whether they were equal)
_compared = {}


def _hash(path):
    with open(path, 'rb') as f:
        return hashlib.sha1(f.read()).hexdigest()


def _backdate(paths):
    """Give files just written a time an hour old, each its own: the stamp can
    be recorded at once, and any later write changes it."""
    then = time.time_ns() - _BACKDATE
    for i, path in enumerate(paths):
        os.utime(path, ns=(then - 1000 * i,) * 2)


def _mark(folder):
    """The stamp of original.done: a list made before another extraction has
    another."""
    s = os.stat(os.path.join(folder, '.ffta', 'original.done'))
    return [s.st_mtime_ns, s.st_size]


def _head(mark, body):
    return {'format': LIST_FORMAT, 'export': EXPORT, 'done': mark,
            'sha1': hashlib.sha1(body).hexdigest()}


def _read_list(folder, mark):
    """{name: the rest of its line}, None if there is no list to trust."""
    try:
        with open(os.path.join(folder, *LIST.split('/')), 'rb') as f:
            head, _, body = f.read().partition(b'\n')
        if json.loads(head) != _head(mark, body):
            return None
        return {row[0]: row[1:]
                for row in map(json.loads, body.splitlines())}
    except (OSError, ValueError):
        return None


def _write_list(folder, listed, mark):
    """Replace the list at once; a folder that cannot be written keeps none."""
    body = ''.join(json.dumps([rel] + listed[rel]) + '\n'
                   for rel in sorted(listed)).encode('ascii')
    path = os.path.join(folder, *LIST.split('/'))
    temp = '%s.%d-%d.tmp' % (path, os.getpid(), threading.get_ident())
    try:
        with open(temp, 'wb') as f:
            f.write(json.dumps(_head(mark, body)).encode('ascii') + b'\n'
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
        self._game = self._listed = None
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
        """The workspace's own files over the ROM's, .ffta/original not
        used."""
        if self._game is None:
            self._game = Files(self.path, shipped=shipped.of(self.rom))
        return self._game

    def need_original(self):
        """Extract the comparison copy again if it was deleted, and give a
        workspace of an older export what that one lacks."""
        done = self.at('.ffta/original.done')
        try:
            with open(done) as f:
                found = f.read().strip()
        except FileNotFoundError:
            self._forget()
            _extract(self.rom, self.original)
        else:
            if found == EXPORT:
                return
            self._forget()
            self._upgrade()
        with open(done, 'w') as f:
            f.write(EXPORT)
        if self.keep_list:
            self._compare()

    def _forget(self):
        """Drop the list before .ffta/original changes."""
        self._listed = None
        with contextlib.suppress(OSError):
            os.remove(self.at(LIST))

    def _upgrade(self):
        """Export again; a file the user has not edited becomes the new one,
        an edited one stays as it is and keeps its old original."""
        written = []
        with tempfile.TemporaryDirectory() as temp:
            _extract(self.rom, temp)
            for rel in _files(temp):
                new = os.path.join(temp, *rel.split('/'))
                was = os.path.join(self.original, *rel.split('/'))
                mine = self.at(rel)
                if not os.path.exists(was):
                    targets = [was] if os.path.exists(mine) else [was, mine]
                elif not _same(new, was) and os.path.exists(mine) \
                        and _same(mine, was):
                    targets = [was, mine]
                else:
                    continue
                for target in targets:
                    os.makedirs(os.path.dirname(target), exist_ok=True)
                    shutil.copyfile(new, target)
                if mine in targets:
                    written.append(mine)
        _backdate(written)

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
        if self._listed is None:
            self._listed = _read_list(self.path, _mark(self.path)) or {}
        if rel not in self._listed:
            try:
                path = os.path.join(self.original, *rel.split('/'))
                self._listed[rel] = [os.path.getsize(path), _hash(path)]
            except OSError:             # not one of the game's files
                return True
        return not self._equal(rel, self._listed[rel], stamp)[0]

    def status(self):
        """{'modified' | 'added' | 'missing' | 'unknown' | 'readonly': [rel]}"""
        self.need_original()
        return self._compare()

    def _compare(self):
        """status(), of .ffta/original as it is.  The originals are read only
        when there is no list of them."""
        mark = _mark(self.path)
        listed = _read_list(self.path, mark)
        learned = listed is None
        if learned:
            listed = {rel: [stamp[0], _hash(os.path.join(self.original, rel))]
                      for rel, stamp in _files(self.original).items()}
        now = _files(self.path)
        now.pop('mod.json', None)
        out = {k: [] for k in ('modified', 'added', 'missing', 'unknown',
                               'readonly')}
        for rel in sorted(listed.keys() | now.keys()):
            if rel not in now:
                out['missing'].append(rel)
                continue
            if rel not in listed:
                out['added' if self._may_add(rel) else 'unknown'].append(rel)
                continue
            equal, told = self._equal(rel, listed[rel], now[rel])
            if told:
                listed[rel] = listed[rel][:2] + [*now[rel], equal]
                learned = True
            if not equal:
                out['readonly' if read_only(rel) else 'modified'].append(rel)
        if learned and self.keep_list:
            _write_list(self.path, listed, mark)
        return out

    def _equal(self, rel, row, stamp):
        """(whether the workspace's `rel` is the original of the list's `row`,
        whether the list may be told so).  `stamp` is its size and mtime_ns,
        None for a file that cannot be looked at."""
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
        path = os.path.join(self.original, 'sprites', number, 'sprite.json')
        if not os.path.isfile(path):
            return ()
        with open(path, encoding='utf-8') as f:
            return {cell['picture'] + '.png' for row in json.load(f)['rows']
                    for cell in row['frames'] if cell['cell']}

    def project(self, temp):
        """The campaign description of what was edited.  A map folder with a
        file removed is completed from the original, under `temp`."""
        status = self.status()
        changed = status['modified'] + status['added']
        project = {}
        for key, where in WHOLE.items():
            if any(r == where or r.startswith(where + '/') for r in changed):
                project[key] = self.at(where)

        def unit_of(top):
            return sorted({r.split('/')[1] for r in changed
                           if r.startswith(top + '/') and r.count('/') == 2})

        def merged(rel):
            out = os.path.join(temp, *rel.split('/'))
            if os.path.isdir(os.path.join(self.original, rel)):
                shutil.copytree(os.path.join(self.original, rel), out)
            shutil.copytree(self.at(rel), out, dirs_exist_ok=True)
            return out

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
        sets = {str(int(n)): self.at('sprites/' + n)
                for n in unit_of('sprites')
                if n.isdigit() and int(n) not in added
                and any(r.startswith('sprites/%s/' % n)
                        and not r.endswith('/sheet.png') for r in changed)}
        if sets:
            project['sprite_edits'] = sets
        drawn = [self.at('sprites/' + n) for n in unit_of('sprites')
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

    def _only_edited(self, project, status, temp):
        """Point the steps that would read hundreds of unedited pictures at a
        folder with the edited ones alone."""
        changed = status['modified'] + status['added']
        for key in ('spells', 'portraits', 'screens'):
            if key not in project:
                continue
            names = [r for r in changed if r.startswith(WHOLE[key] + '/')]
            if key == 'spells':
                names = spellfiles.wanted(names)
            for rel in names:
                out = os.path.join(temp, *rel.split('/'))
                os.makedirs(os.path.dirname(out), exist_ok=True)
                shutil.copyfile(self.find(rel), out)
            project[key] = os.path.join(temp, WHOLE[key])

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
            self._only_edited(project, status, temp)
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


def _same(a, b):
    with open(a, 'rb') as x, open(b, 'rb') as y:
        return x.read() == y.read()


def _copy_hashed(source, out):
    """Copy the files of `source` into `out`, reading each once: {name: [its
    size, its SHA-1]}."""
    listed = {}
    for rel in sorted(_files(source)):
        with open(os.path.join(source, rel), 'rb') as f:
            data = f.read()
        path = os.path.join(out, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as f:
            f.write(data)
        listed[rel] = [len(data), hashlib.sha1(data).hexdigest()]
    return listed


def create(rom_path, out):
    """Extract a workspace from the shipped ROM, or from a modded image of it,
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
    original = os.path.join(out, '.ffta', 'original')
    _extract(rom, original)
    listed = _copy_hashed(original, out)
    _backdate([os.path.join(out, rel) for rel in listed])
    made = _files(out)      # before anything else can edit them
    with open(os.path.join(out, '.ffta', 'rom.txt'), 'w',
              encoding='utf-8') as f:
        f.write(os.path.abspath(rom_path))
    with open(os.path.join(out, '.ffta', 'original.done'), 'w') as f:
        f.write(EXPORT)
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
    for rel, row in listed.items():
        row += [*made[rel], True]
    _write_list(out, listed, _mark(out))
    print('%d files -> %s' % (len(_files(out)), out))


def report(status):
    notes = {'readonly': 'read only, the build ignores the change',
             'unknown': 'not a name the build knows: ignored',
             'missing': 'the ROM\'s version is used; `restore` brings it back'}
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
        sides = []
        for path in (os.path.join(ws.original, rel), ws.at(rel)):
            with open(path, encoding='utf-8-sig', errors='replace') as f:
                sides.append(f.read().splitlines())
        for line in difflib.unified_diff(*sides, 'rom/' + rel, rel, n=1,
                                         lineterm=''):
            print(line)


def restore(ws, rel):
    ws.need_original()
    rel = rel.replace('\\', '/').rstrip('/')
    source = os.path.join(ws.original, *rel.split('/'))
    if rel.startswith(('.', '/')) or '..' in rel.split('/') \
            or not os.path.exists(source):
        raise SystemExit('%s was not extracted from the ROM' % rel)
    if os.path.isdir(source):
        shutil.copytree(source, ws.at(rel), dirs_exist_ok=True)
        written = [ws.at(rel + '/' + n) for n in sorted(_files(source))]
    else:
        os.makedirs(os.path.dirname(ws.at(rel)), exist_ok=True)
        shutil.copyfile(source, ws.at(rel))
        written = [ws.at(rel)]
    _backdate(written)
    if ws.keep_list:
        ws._compare()
    print('restored %s' % rel)


def write_build(ws):
    b, done, status = ws.build()
    # "embed": false in mod.json leaves the sources out of the image
    if done and ws.mod.get('embed', True) and any(
            status[k] for k in ('modified', 'added', 'missing')):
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
            count = len(modfile.overlay(z, out))
    except (zipfile.BadZipFile, KeyError, ValueError, OSError) as e:
        raise SystemExit('%s: %s' % (mod_path, e))
    print('%d file(s) from %s put over it' % (count, mod_path))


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
             'open': (3,)}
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
