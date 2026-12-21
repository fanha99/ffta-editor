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
with the copy extracted from the ROM, kept in DIR/.ffta/original.  A file that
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
import time
import zipfile

from ffta import campaign, modfile
from ffta.core.rompath import MISSING, ROOT, default_rom
from ffta.battle import actors, ai, battles, laws, unitsheet
from ffta.core.build import ROM_SHA1, allow_base
from ffta.field import mapdata
from ffta.gamedata import learn, names, stats, worldmap
from ffta.gfx.spells import assets as spells
from ffta.gfx import portraits, screens_export, sprites, spritewrite
from ffta.scene import scriptasm
from ffta.sound import midisong
from ffta.strings import dialogue

FORMAT = 1

# campaign key -> the folder or file of the workspace that feeds it
WHOLE = {'stats': 'stats', 'laws': 'laws', 'worldmap': 'world', 'ai': 'ai',
         'spells': 'spells', 'battles': 'battles', 'units': 'units/units.tsv',
         'dialogue': 'dialogue.txt', 'scripts': 'scripts.txt',
         'names': 'names', 'learn': 'learn.tsv',
         'portraits': 'portraits', 'screens': 'screens'}
# extracted for reference: nothing reads them back
READ_ONLY = ('spells/animations.tsv', 'screens/preview/', 'screens/index.json')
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


# the steps of _extract; each can run by itself
STEPS = ('data tables', 'names', 'learn lists', 'laws', 'world map',
         'battle tables', 'units', 'AI rules', 'spell colours', 'dialogue',
         'scripts', 'portraits', 'screens', 'maps', 'unit sprites', 'music')


def _extract(rom, out, failed=None, only=None):
    """Write every editable asset of `rom` under `out`.  With a list as
    `failed`, a step that cannot read the image is noted there as
    (label, why) instead of stopping the rest.  `only` names one step of
    STEPS."""
    def sub(*parts):
        path = os.path.join(out, *parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        return path

    def folder(*parts):
        path = sub(*parts)
        os.makedirs(path, exist_ok=True)
        return path

    def scripts():
        with open(sub('scripts.txt'), 'w', encoding='utf-8',
                  newline='\n') as f:
            f.write(scriptasm.dump_archive(rom))

    def maps():
        for i in range(1, mapdata.COUNT + 1):
            mapdata.write_dir(mapdata.read_map(rom, i),
                              folder('maps', '%03d' % i))

    def unit_sprites():
        count = len(sprites.sprite_sets(rom, sprites.bases(rom)))
        for i in range(count):
            if spritewrite.pictures(rom, i):
                spritewrite.export(rom, i, folder('sprites', '%03d' % i))

    def music():
        folder('music')
        for slot in range(50):
            try:
                midisong.export_song(rom, slot, sub('music', '%02d.mid' % slot))
            except ValueError:
                pass                        # an unused slot

    for label, step in (
            ('data tables', lambda: stats.dump(rom, folder('stats'))),
            ('names', lambda: names.dump(rom, folder('names'))),
            ('learn lists', lambda: learn.dump(rom, sub('learn.tsv'))),
            ('laws', lambda: laws.dump(rom, folder('laws'))),
            ('world map', lambda: worldmap.dump_tables(rom, folder('world'))),
            ('battle tables', lambda: battles.dump(rom, folder('battles'))),
            ('units', lambda: unitsheet.dump(rom, sub('units', 'units.tsv'))),
            ('AI rules', lambda: ai.dump(rom, folder('ai'))),
            ('spell colours', lambda: spells.dump(rom, folder('spells'))),
            ('dialogue', lambda: dialogue.dump(rom, sub('dialogue.txt'))),
            ('scripts', scripts),
            ('portraits', lambda: portraits.export(rom, folder('portraits'))),
            ('screens', lambda: screens_export.export(rom, folder('screens'))),
            ('maps', maps), ('unit sprites', unit_sprites), ('music', music)):
        if only not in (None, label):
            continue
        print('extracting %s' % label, flush=True)
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                step()
        except (Exception, SystemExit) as e:    # the tools exit on bad input
            if failed is None:
                raise
            failed.append((label, str(e) or type(e).__name__))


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


# file -> (stamps of it and of its original, whether they were equal)
_compared = {}
_SETTLED = 2 * 10 ** 9          # ns; a younger file can change within its stamp


def _unchanged(path, original, stamps):
    """Whether two files of _files hold the same bytes, reading them only if a
    size or time does not tell and no earlier call has read them as they are."""
    now, was = stamps
    if now and was:
        if now[0] != was[0]:
            return False
        seen = _compared.get(path)
        if seen and seen[0] == stamps:
            return seen[1]
    young = time.time_ns() - _SETTLED
    same = _same(path, original)
    if now and was and now[1] < young and was[1] < young:
        _compared[path] = stamps, same
    return same


class Workspace:
    def __init__(self, path, rom_path=None):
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

    def need_original(self):
        """Extract the comparison copy again if it was deleted."""
        if not os.path.exists(self.at('.ffta/original.done')):
            _extract(self.rom, self.original)
            with open(self.at('.ffta/original.done'), 'w'):
                pass
        self._add_new_files()

    def _add_new_files(self):
        """A workspace made before a file joined the extraction gets it."""
        rel = 'names/people.tsv'
        source = os.path.join(self.original, *rel.split('/'))
        if not os.path.exists(source):
            names.dump(self.rom, os.path.dirname(source), ('people',))
            if not os.path.exists(self.at(rel)):
                os.makedirs(os.path.dirname(self.at(rel)), exist_ok=True)
                shutil.copyfile(source, self.at(rel))

    def status(self):
        """{'modified' | 'added' | 'missing' | 'unknown' | 'readonly': [rel]}"""
        self.need_original()
        was, now = _files(self.original), _files(self.path)
        now.pop('mod.json', None)
        out = {k: [] for k in ('modified', 'added', 'missing', 'unknown',
                               'readonly')}
        for rel in sorted(was.keys() | now.keys()):
            if rel not in now:
                out['missing'].append(rel)
            elif rel not in was:
                out['added' if self._may_add(rel) else 'unknown'].append(rel)
            elif not _unchanged(self.at(rel),
                                os.path.join(self.original, rel),
                                (now[rel], was[rel])):
                out['readonly' if rel.startswith(READ_ONLY)
                    else 'modified'].append(rel)
        return out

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
                and parts[1].endswith('.mid') and parts[1][:-4].isdigit())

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
        sets = {str(int(n)): self.at('sprites/' + n)
                for n in unit_of('sprites')
                if n.isdigit() and int(n) not in added}
        if sets:
            project['sprite_edits'] = sets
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

    def build(self):
        """(RomBuilder, steps, status); exits with every error found."""
        with tempfile.TemporaryDirectory() as temp:
            project, status = self.project(temp)
            try:
                b, done = campaign.build(self.rom, project, self.path)
            except (Exception, SystemExit) as first:
                errors = []
                # each step alone, with what it cannot do without
                needs = {'music': ('music_voices',),
                         'new_battles': ('maps', 'scenes'),
                         'sprites': ('stats',), 'sprite_edits': ('stats',),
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
    shutil.copytree(original, out, dirs_exist_ok=True)
    with open(os.path.join(out, '.ffta', 'rom.txt'), 'w',
              encoding='utf-8') as f:
        f.write(os.path.abspath(rom_path))
    with open(os.path.join(out, '.ffta', 'original.done'), 'w'):
        pass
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
    else:
        os.makedirs(os.path.dirname(ws.at(rel)), exist_ok=True)
        shutil.copyfile(source, ws.at(rel))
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
