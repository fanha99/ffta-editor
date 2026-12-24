#!/usr/bin/env python3
""".fftamod: the test quest saved, opened on a fresh folder and built.

    python tests/fftamod_test.py [--boot]

demo/quest_mod.py makes the quest by editing a workspace; the image built from
its .fftamod is compared with the one demo/quest.py writes directly, and with
--boot it is played through both missions.
"""
import json
import os
import shutil
import struct
import sys
import zipfile

import testlib as t

sys.path.insert(0, os.path.join(t.ROOT, 'demo'))

from ffta import modfile
from ffta.core.arcfmt import OffsetArchive
from ffta.core.build import B, PORTRAIT_LITERALS, PORTRAITS
from ffta.gamedata import learn, names, stats
from ffta.strings.text import decode
import quest
import quest_test


def ffta(*args):
    return t.tool('ffta.workspace', *args)


def read(path):
    with open(path, 'rb') as f:
        return f.read()


def portrait(image, i):
    """The stored bytes of portrait i, wherever the archive now is."""
    at = struct.unpack_from('<I', image, PORTRAIT_LITERALS[0] - B)[0]
    start = OffsetArchive(image, at).entry_offset(i)
    return image[start:start + 64]


def same(rom, mine, theirs):
    for table in stats.TABLES:
        a, b = stats.rows(mine, table), stats.rows(theirs, table)
        differ = [(x['id'], k) for x, y in zip(a, b) for k in x
                  if k != 'name' and x[k] != y.get(k)]
        if table == 'specials':     # the two builds pick their own name ids
            differ = [d for d in differ if d[1] != 'name_id']
        t.check('%s: every record as quest.py writes it' % table,
                len(a) == len(b) and not differ, differ[:4])

    def text(image, table, i):
        at = names.TABLES[table]
        if table == 'ui':
            at = struct.unpack_from('<I', image, ui_literal - B)[0]
        return decode(image, struct.unpack_from('<I', image,
                                                at - B + 4 * i)[0])

    ui = len(names.read(rom, 'ui'))
    ui_literal = names.pointers_to(rom, names.TABLES['ui'],
                                   names.TABLES['ui'] + 4)[0][0][0]
    wanted = [('ui', ui), ('units', quest.KNIFE + 123),
              ('units', 0x1F2 + quest.MISSION_ITEM)]
    t.check('the new spell, the knife and the item have their names',
            all(text(mine, *w) == text(theirs, *w) for w in wanted),
            [text(mine, *w) for w in wanted])

    def entry(image):
        ptr = struct.unpack_from('<I', image,
                                 learn.RACE_LISTS - B + 4 * quest.MOOGLE)[0]
        return image[ptr - B + 8 * quest.ENTRY:][:8]

    t.check('the learn-list entry is the same', entry(mine) == entry(theirs))
    t.check('both new portraits are the same',
            all(portrait(mine, face) == portrait(theirs, face)
                != portrait(rom, face) for _, _, face, _, _ in quest.CAST))


def main():
    was = '# note\nname\tvalue\na\t1\nb\t2\n'
    now = was.replace('b\t2', 'b\t9')
    part = modfile._rows_diff(was, now)
    t.check('a sheet with a # line above its header keeps a changed value',
            part is not None and modfile._rows_merge(was, part) == now, part)
    folder = t.work('fftamod', 'x')[:-2]
    shutil.rmtree(folder, ignore_errors=True)
    at = lambda *p: os.path.join(folder, *p)
    mod, ws, again = at('quest.fftamod'), at('made'), at('opened')
    rom = t.rom()

    code, out = t.tool(os.path.join(t.ROOT, 'demo', 'quest_mod.py'),
                       mod, ws, '--rom', t.ROM)
    t.check('the quest is made in a workspace and saved', code == 0, out[-800:])
    code, out = ffta('open', mod, again, '--rom', t.ROM)
    if not t.check('the .fftamod opens on a fresh folder', code == 0,
                   out[-800:]):
        return None

    with zipfile.ZipFile(mod) as z:
        sizes = {i.filename: i.file_size for i in z.infolist()}
        kept = z.read('stats/items.tsv').decode().splitlines()
    t.check('a spreadsheet keeps only its changed rows', len(kept) == 2, kept)
    t.check('the file holds no untouched asset',
            'scripts.txt' not in sizes and sum(sizes.values()) < 150000,
            sum(sizes.values()))
    code, out = ffta('save', again, at('again.fftamod'))
    with zipfile.ZipFile(mod) as a, zipfile.ZipFile(at('again.fftamod')) as b:
        differ = [n for n in set(a.namelist()) | set(b.namelist())
                  if n not in a.namelist() or n not in b.namelist()
                  or a.read(n) != b.read(n)]
    t.check('saving the opened folder gives the same file',
            code == 0 and not differ, differ or out[-800:])

    code, out = ffta('build', again)
    if not t.check('it builds', code == 0, out[-1500:]):
        return None
    image = read(os.path.join(again, 'build', 'mod.gba'))
    quest_test.check(rom, image)
    same(rom, image, quest.build(rom, at('direct')).result())

    # the built image holds the same edits, and opens again
    reopened = at('reopened')
    code, out = ffta('open', os.path.join(again, 'build', 'mod.gba'), reopened,
                     '--rom', t.ROM)
    if t.check('the built image opens as a workspace', code == 0, out[-800:]):
        code, out = ffta('build', reopened)
        t.check('which builds the same image', code == 0 and image == read(
            os.path.join(reopened, 'build', 'mod.gba')), out[-800:])
    touched = bytearray(image)
    touched[0x51D1A8] ^= 1          # a byte of the item table
    with open(at('touched.gba'), 'wb') as f:
        f.write(touched)
    for name, path, said in (('touched', at('touched.gba'), 'changed after'),
                             ('shipped', t.ROM, 'holds no workspace')):
        code, out = ffta('open', path, at(name), '--rom', t.ROM)
        t.check('a %s image is not opened' % name, code != 0 and said in out
                and not os.path.exists(at(name)), out[-400:])
    code, out = ffta('create', os.path.join(again, 'build', 'mod.gba'),
                     at('asbase'), '--rom', t.ROM)
    t.check('as a base it is refused with what to do instead',
            code != 0 and '`open` it' in out, out[-400:])

    # one saved when a workspace had every file, and a bad name
    with zipfile.ZipFile(mod) as z, zipfile.ZipFile(at('old.fftamod'),
                                                    'w') as old:
        for name in z.namelist():
            data = z.read(name)
            if name == 'mod.json':
                data = json.dumps(dict(json.loads(data), removed=[
                    'portraits/portrait000.png']))
            old.writestr(name, data)
    code, out = ffta('open', at('old.fftamod'), at('less'), '--rom', t.ROM)
    code2, out2 = ffta('save', at('less'), at('less.fftamod'))
    t.check('one that lists removed files opens to the same edits',
            code == code2 == 0 and read(at('less.fftamod')) == read(mod),
            out[-400:] + out2[-400:])
    t.check('an opened workspace holds the edits only',
            not os.path.exists(at('less', 'scripts.txt'))
            and not os.path.exists(at('less', '.ffta', 'original')))
    with zipfile.ZipFile(at('bad.fftamod'), 'w') as z:
        z.writestr('mod.json', json.dumps(
            {'format': 1, 'rom_sha1': modfile.ROM_SHA1}))
        z.writestr('../escaped.txt', 'x')
    code, out = ffta('open', at('bad.fftamod'), at('bad'), '--rom', t.ROM)
    t.check('a name that leaves the folder is refused', code != 0
            and 'refusing' in out and not os.path.exists(at('escaped.txt'))
            and not os.path.exists(at('bad')), out[-400:])
    return image


if __name__ == '__main__':
    image = main()
    if '--boot' in sys.argv and image:
        quest_test.boot(image, 'fftamod-boot')
    t.finish()
