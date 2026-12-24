#!/usr/bin/env python3
"""The picture viewer (ffta/view): its pictures against the exports, the index
of shared tiles, a workspace built to an image, and the window off screen.

    python tests/view_test.py
"""
import hashlib
import json
import os
import shutil
import time

import testlib as t

os.environ['QT_QPA_PLATFORM'] = 'offscreen'

import numpy as np

from ffta import export_assets
from ffta.core.ffta_lzss import decompress
from ffta.gfx import banks, icons, portraits, screens_assets, screens_export
from ffta.gfx import sheets
from ffta.gfx.screens_gba import read_indexed, write_indexed
from ffta.view import index, kinds, source
from ffta.workspace import EXPORT

B = kinds.B


def fresh(*parts):
    path = os.path.dirname(t.work('view', *parts, 'x'))
    shutil.rmtree(path, ignore_errors=True)
    os.makedirs(path)
    return path


def png(*parts):
    return np.array(read_indexed(os.path.join(*parts))[0], np.uint8)


# ----------------------------------------------------- against the exports

def banks_equal(rom, reader, out):
    banks.export(rom, out)
    bad, count, names = [], 0, []
    for name, _ in kinds.listed(reader, 'banks'):
        folder = os.path.join(out, *name.split('/'))
        loaded = kinds.load(reader, 'banks', name)
        if not os.path.exists(os.path.join(folder, 'sheet.png')):
            if any(s.draw().numbers.any() for s in loaded.shots):
                bad.append(name)
            continue
        with open(os.path.join(folder, 'bank.json')) as f:
            meta = json.load(f)
        sheet = png(folder, 'sheet.png')
        width, height = meta['cell']
        ax, ay = meta['anchor']
        for n, (shot, cell) in enumerate(zip(loaded.shots, meta['cells'])):
            got = shot.draw((-ax, -ay, width, height)).numbers
            if cell is None:
                same = not got.any()
            else:
                x, y = cell[0] * width, cell[1] * height
                same = np.array_equal(got, sheet[y:y + height, x:x + width])
                count += 1
            if not same:
                bad.append((name, n))
        names.append(name)
    every = [e['name'] for e in banks.known()]
    t.check('%d pictures of %d banks are the export\'s' % (count, len(names)),
            not bad and count > 200
            and [k for k, _ in kinds.listed(reader, 'banks')] == every,
            str(bad[:5]))


def tilesheets_equal(rom, reader):
    store = screens_export.Store(rom)
    bad = []
    for sheet in screens_assets.SHEETS:
        rows = screens_export.render_sheet(store, sheet)
        want = np.array([list(r) for r in rows], np.uint8)
        got = kinds.load(reader, 'tilesheets', sheet.name).shots[0].draw(
            (0, 0, want.shape[1], want.shape[0])).numbers
        if not np.array_equal(got, want):
            bad.append(sheet.name)
    listed = [k for k, _ in kinds.listed(reader, 'tilesheets')]
    t.check('%d tile sheets are the export\'s' % len(listed),
            not bad and listed == [s.name for s in screens_assets.SHEETS],
            str(bad[:5]))


def portraits_equal(rom, reader, out):
    portraits.export(rom, out)
    bad = []
    listed = kinds.listed(reader, 'portraits')
    for i, _ in listed:
        loaded = kinds.load(reader, 'portraits', i)
        path = os.path.join(out, 'portrait%03d.png' % i)
        rows, colours = read_indexed(path)
        shown = loaded.palettes[0].colours
        if not np.array_equal(loaded.shots[0].draw().numbers,
                              np.array(rows, np.uint8)) \
                or [tuple(c) for c in shown[1:]] != colours[1:]:
            bad.append(i)
    files = sum(n.endswith('.png') for n in os.listdir(out))
    t.check('%d portraits and their colours are the export\'s' % len(listed),
            not bad and len(listed) == files > 100, str(bad[:5]))


def icons_equal(rom, reader, out):
    icons.export(rom, out)
    second = png(out, 'set2.png')
    bad = []
    listed = kinds.listed(reader, 'icons')
    for key, _ in listed:
        which, i = key.split('/')
        i = int(i)
        if which == 'items':
            want = png(out, 'items', '%03d.png' % i)
        else:
            x, y = i % 16 * 16, i // 16 * 16
            want = second[y:y + 16, x:x + 16]
        got = kinds.load(reader, 'icons', key).shots[0].draw((0, 0, 16, 16))
        if not np.array_equal(got.numbers, want):
            bad.append(key)
    t.check('%d icons are the export\'s' % len(listed),
            not bad and len(listed) > 400, str(bad[:5]))


def units_equal(rom, reader, out):
    written = sheets.export(rom, out)
    listed = [k for k, _ in kinds.listed(reader, 'units')]
    bad, count = [], 0
    for number in written:
        folder = os.path.join(out, '%03d' % number)
        with open(os.path.join(folder, sheets.META)) as f:
            meta = json.load(f)
        sheet = png(folder, sheets.SHEET)
        loaded = kinds.load(reader, 'units', number)
        cells = [f for row in meta['rows'] for f in row['frames']]
        width, height = meta['cell']
        ax, ay = meta['anchor']
        if len(cells) != len(loaded.shots):
            bad.append(number)
            continue
        for n, (shot, cell) in enumerate(zip(loaded.shots, cells)):
            got = shot.draw((-ax, -ay, width, height)).numbers
            if cell['cell'] is None:
                same = not got.any()
            else:
                x, y = cell['cell'][0] * width, cell['cell'][1] * height
                same = np.array_equal(got, sheet[y:y + height, x:x + width])
                count += 1
            if not same or shot.duration != cell['duration']:
                bad.append((number, n))
        if [tuple(c) for c in meta['palettes'][0]['colours']] \
                != loaded.palettes[0].colours:
            bad.append((number, 'palette'))
    t.check('%d frames of all %d unit sets, durations and colours, are the '
            'export\'s' % (count, len(written)),
            not bad and listed == written and count > 2000, str(bad[:5]))


# ------------------------------------------------------------------- index

def panel_b(rom, reader, found):
    from ffta.gfx import bankimport
    store = screens_export.Store(rom)
    covered, drawn = bankimport.coverage(
        rom, store, bankimport.pictures(rom, store))['menu/panel_b']
    shot = kinds.load(reader, 'tilesheets', 'menu/panel_b').shots[0]
    unshown = [tile for tile in set(shot.tiles_used())
               if shot.pixels[tile].any() and not any(
                   kind != 'tilesheets' for kind, _, _ in index.pictures(
                       found, kinds.tile_keys(*shot.locate(tile), 4)))]
    t.check('%d tiles of menu/panel_b are in no picture, as coverage.json '
            'counts (%d)' % (len(unshown), drawn - covered),
            len(unshown) == drawn - covered > 0)


# --------------------------------------------------------------- workspace

def small_workspace(rom):
    """A workspace holding the screens only: what is missing is unchanged."""
    path = fresh('ws')
    original = os.path.join(path, '.ffta', 'original')
    for step in ('screens', 'piece banks'):
        export_assets.export(rom, original, only=step)
    shutil.copytree(original, path, dirs_exist_ok=True)
    for name, text in (('.ffta/original.done', EXPORT),
                       ('.ffta/rom.txt', t.ROM),
                       ('mod.json', '{"format": 1, "name": "v"}')):
        with open(os.path.join(path, name), 'w') as f:
            f.write(text)
    return path


def hashes(path):
    out = {}
    for folder, _, files in os.walk(path):
        for name in files:
            with open(os.path.join(folder, name), 'rb') as f:
                out[os.path.relpath(os.path.join(folder, name), path)] = \
                    hashlib.sha1(f.read()).hexdigest()
    return out


def workspace(rom, reader, found):
    path = small_workspace(rom)
    before = hashes(path)
    src = source.Source(path)
    state = src.refresh()
    t.check('an unedited workspace marks no picture',
            not state.changed and not state.errors and state.image.rom == rom,
            str((state.errors, sorted(state.changed, key=str)[:5])))
    t.check('reading it writes nothing', hashes(path) == before)

    # one dot of a tile two banks and the sheet show
    shot = kinds.load(reader, 'tilesheets', 'menu/panel_a').shots[0]
    keys = kinds.tile_keys(*shot.locate(0), 4)
    want = {(kind, key) for kind, key, _ in index.pictures(found, keys)}
    png_path = os.path.join(path, 'screens', 'menu', 'panel_a.png')
    rows, colours = read_indexed(png_path)
    first = shot.pieces[0]
    x, y = next((i, j) for j in range(first.y, first.y + 8)
                for i in range(first.x, first.x + 8) if rows[j][i])
    original = [bytes(r) for r in rows]
    rows[y][x] = rows[y][x] // 16 * 16 + rows[y][x] % 16 % 15 + 1
    write_indexed(png_path, rows, colours, transparent=[0])
    before = hashes(path)
    state = src.refresh()
    t.check('an edited shared tile marks the %d pictures the index gives for '
            'it' % len(want),
            not state.errors and state.changed == want and len(want) > 2,
            str((state.errors, state.changed, want)))
    shown = kinds.load(state.image, 'tilesheets', 'menu/panel_a').shots[0]
    t.check('the image shows the edit, the base does not',
            shown.draw().numbers[y, x] == rows[y][x]
            and kinds.load(state.base, 'tilesheets', 'menu/panel_a')
            .shots[0].draw().numbers[y, x] == original[y][x])
    t.check('building it writes nothing', hashes(path) == before)

    write_indexed(png_path, rows + [rows[0]], colours, transparent=[0])
    before = hashes(path)
    refused = src.refresh()
    t.check('a refused edit is reported and the last pictures stay',
            refused.errors and 'panel_a' in ' '.join(refused.errors)
            and refused.image is state.image and refused.changed == want,
            str(refused.errors))
    t.check('refusing writes nothing', hashes(path) == before)
    first_open = source.Source(path).refresh()
    t.check('refused at the first open, the base ROM is shown',
            first_open.errors and first_open.image.rom == rom
            and not first_open.changed)
    write_indexed(png_path, rows, colours, transparent=[0])
    return path


# ------------------------------------------------------------------ window

def window(rom, path):
    from PySide6.QtWidgets import QApplication
    from ffta.view.window import Window
    app = QApplication.instance() or QApplication([])

    def wait(w, done, seconds=60):
        end = time.time() + seconds
        while not done(w) and time.time() < end:
            app.processEvents()
            time.sleep(0.01)
        app.processEvents()
        return done(w)

    w = Window('en')
    w.open(t.ROM)
    t.check('the window reads the ROM and indexes it',
            wait(w, lambda w: not w.busy) and w.tiles_index is not None,
            w.errors.toPlainText())

    slow, wrong, raw = [], [], []
    for kind, key in (('portraits', 1), ('units', 7),
                      ('banks', 'opening/book'),
                      ('tilesheets', 'menu/panel_b'),
                      ('tilesheets', 'title/obj_logo_letters'),
                      ('icons', 'items/1')):
        start = time.time()
        w.show_picture(kind, key)
        app.processEvents()
        if time.time() - start >= 0.2:
            slow.append((kind, time.time() - start))
        ys, xs = np.nonzero(w.drawn.numbers)
        for k in range(0, len(ys), max(1, len(ys) // 40)):
            dot = w.point(int(xs[k]), int(ys[k]))
            number = int(w.drawn.numbers[ys[k], xs[k]])
            if dot.block.codec == 'raw':
                byte = rom[dot.address - B]
                raw.append(kind)
            elif dot.block.codec == 'a7':
                entries = w.state.image.store.get(dot.block.address,
                                                  'a7').data
                byte = entries[dot.offset]
            else:
                byte = decompress(rom, dot.block.address - B)[0][dot.offset]
            if dot.block.bpp == 4:
                got, want = byte >> 4 * (dot.x & 1) & 15, number & 15
            else:
                got, want = byte, number + w.loaded.shift
            if got != want or dot.number != number:
                wrong.append((kind, key, int(xs[k]), int(ys[k]), got, want))
    t.check('a picture of each kind shows in under 0.2 s', not slow, str(slow))
    t.check('the dot under the pointer is the byte at the address given '
            '(raw blocks of %s)' % ', '.join(sorted(set(raw))),
            not wrong and {'units', 'tilesheets'} <= set(raw), str(wrong[:5]))
    t.check('the pointer text has the ROM address',
            '0x%08X' % dot.block.address in w.info.text(), w.info.text())

    w.show_picture('tilesheets', 'menu/panel_a')
    w.point(2, 3)
    others = [w.also.item(i).data(0x100) for i in range(w.also.count())]
    w._follow(w.also.item(0))
    t.check('other pictures of a tile are listed and open',
            others[0] and w.current == others[0][:2], str(others))
    w.tabs.setCurrentIndex(1)
    w.show_picture('tilesheets', 'menu/panel_b')
    from ffta.gfx import bankimport
    store = screens_export.Store(rom)
    covered, drawn = bankimport.coverage(
        rom, store, bankimport.pictures(rom, store))['menu/panel_b']
    grey = [r for r in w.tile_canvas.shaded if w.drawn.numbers[
        r.y():r.y() + 8, r.x():r.x() + 8].any()]
    t.check('the tile view greys what no picture shows, as coverage.json '
            'counts', len(grey) == drawn - covered > 0,
            '%d, %d' % (len(grey), drawn - covered))
    w.tabs.setCurrentIndex(0)
    w.search.setText('0x083B4214')
    left = [which for which, item in w.items.items() if not item.isHidden()]
    t.check('the search finds pictures by address',
            ('tilesheets', 'menu/panel_b') in left and len(left) < 20,
            str(left))
    w.search.clear()
    w.show_picture('units', 7)
    w.play.setChecked(True)
    seen = w.frame
    t.check('an animation plays',
            wait(w, lambda w: w.frame != seen, 3))
    w.play.setChecked(False)
    w.set_language('vi')
    t.check('the window changes language with its picture',
            w.current == ('units', 7) and 'Phóng' in [
                c.text() for c in w.findChildren(type(w.heading))])

    w.open(path)
    t.check('the window opens a workspace',
            wait(w, lambda w: not w.busy) and len(w.state.changed) > 2,
            w.errors.toPlainText())
    w.changed_only.setChecked(True)
    left = {which for which, item in w.items.items() if not item.isHidden()}
    w.show_picture('tilesheets', 'menu/panel_a')
    after = w.drawn.numbers.copy()
    w.before.setChecked(True)
    t.check('"changed only" and before/after show the edit',
            left == w.state.changed and (after != w.drawn.numbers).sum() == 1)
    w.reload()
    w.close()
    t.check('closing during a build leaves the window shut',
            not w.isVisible())


def main():
    start = time.time()
    rom = t.rom()
    reader = kinds.Reader(rom)
    out = fresh('export')
    banks_equal(rom, reader, os.path.join(out, 'banks'))
    tilesheets_equal(rom, reader)
    portraits_equal(rom, reader, os.path.join(out, 'portraits'))
    icons_equal(rom, reader, os.path.join(out, 'icons'))
    units_equal(rom, reader, os.path.join(out, 'units'))
    began = time.time()
    found = index.build(rom)
    print('index: %d tiles in %.1f s' % (len(found), time.time() - began))
    panel_b(rom, reader, found)
    before = hashlib.sha1(rom).hexdigest()
    path = workspace(rom, reader, found)
    window(rom, path)
    t.check('the ROM is unchanged', hashlib.sha1(t.rom()).hexdigest() == before)
    print('%.0f s' % (time.time() - start))
    t.finish()


if __name__ == '__main__':
    main()
