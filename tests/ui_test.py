#!/usr/bin/env python3
"""Checks for FFTA Editor (ffta/ui/), with the window off screen.

    python tests/ui_test.py [--keep]

--keep opens the workspace of the last run instead of making one (which takes
most of the two minutes), so the check of "new workspace" is left out.
"""
import os
import shutil
import sys

import testlib as t

# Windows: the real platform, for its fonts; the window is never put on screen
if os.name != 'nt':
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'

try:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QComboBox
except ModuleNotFoundError:
    print('[ok] skipped: PySide6 is not installed')
    sys.exit(0)

from ffta.ui import app, data, i18n, pages


def finish(qt, window):
    """Wait for the window's slow call and let its answer arrive."""
    window.job.wait()
    qt.processEvents()


def quests(qt, window, ws, errors):
    """The page of new missions, which writes new_battles.json."""
    from PySide6.QtTest import QTest
    if os.path.exists(ws.at('new_battles.json')):
        os.remove(ws.at('new_battles.json'))
    window.load(ws.path)
    window.show_table('quests')
    page = window.tables['quests']
    t.check('an empty list, with buttons to add',
            not window.list.count() and not window.adders.isHidden())

    def record():
        return page.record(window.current)

    def pick(name, value):
        box = window.editors[name]
        box.setCurrentIndex(box.findData(value))
        box.activated.emit(box.currentIndex())

    window.add_buttons['battles'].click()
    t.check('a battle is added', os.path.isfile(page.path)
            and window.current == 'b0' and ws.status()['added']
            == ['new_battles.json'])
    found = window.checked()
    t.check('as made, it builds', not found, found)

    name = window.editors['name']
    name.selectAll()
    name.insert('Night Raid')
    window.flush()
    t.check('a typed name is stored', record()['name'] == 'Night Raid'
            and 'Night Raid' in window.list.currentItem().text())
    def type_in(text):
        box = window.editors['description']
        box.setPlainText(text)
        box.document().setModified(True)
        window.flush()

    type_in('Trận đêm')
    t.check('a letter the font lacks is refused', not record()['description'])
    type_in('A goblin@nis loose.\nHurry!')
    window.editors['gil'].setValue(2000)
    t.check('description and pay are stored',
            record()['description'].endswith('@nHurry!')
            and record()['mission'] == {'gil': 2000}, record())

    # the map: choose the second enemy by clicking it, then move it
    enemies = record()['encounter']['units']
    view = window.editors['map_view']

    def click(x, y):
        at = window.editors['map_view'].spot(x, y).toPoint()
        QTest.mouseClick(window.editors['map_view'], Qt.LeftButton, pos=at)

    def open_tile():
        view = window.editors['map_view']
        used = {(u['x'], u['y']) for u in record()['encounter']['units']}
        used |= {tuple(x) for x in record()['encounter']['deploy']}
        return next((x, y) for y in range(16) for x in range(16)
                    if view.playable(x, y) and (x, y) not in used
                    and view.tile_at(view.spot(x, y)) == (x, y))

    click(enemies[1]['x'], enemies[1]['y'])
    t.check('clicking an enemy chooses it', page.unit == 1
            and window.editors['unit'].currentData() == 1)
    x, y = open_tile()
    click(x, y)
    moved = record()['encounter']['units'][1]
    t.check('clicking a tile moves it', (moved['x'], moved['y']) == (x, y))
    before = len(record()['encounter']['deploy'])
    window.editors['edit_tiles'].setChecked(True)
    x, y = open_tile()
    click(x, y)
    t.check('a start tile is added', [x, y] in record()['encounter']['deploy'])
    click(x, y)
    t.check('and taken back', len(record()['encounter']['deploy']) == before)
    window.editors['edit_tiles'].setChecked(False)

    window.editors['add_unit'].click()
    qt.processEvents()
    window.editors['level'].setValue(9)
    units = record()['encounter']['units']
    t.check('an enemy is added', len(units) == len(enemies) + 1
            and units[-1]['level'] == 9
            and len({(u['x'], u['y']) for u in units}) == len(units), units)
    window.editors['remove_unit'].click()
    t.check('and removed', len(record()['encounter']['units']) == len(enemies))

    pick('ending', 'defeat')
    t.check('no one to defeat until an enemy has a name',
            'defeat' not in record())
    pick('who', 13)
    pick('ending', 'defeat')
    t.check('then that one is the target', record().get('defeat') == 13)
    found = window.checked()
    t.check('which builds', not found, found)
    pick('ending', 'protect')
    pick('target', 3)
    found = window.checked()
    t.check('protecting a clan unit builds', not found
            and record()['protect'] == 3, found)
    pick('ending', 'survive')
    window.editors['turns'].setValue(5)
    found = window.checked()
    t.check('surviving turns builds', not found
            and record()['survive'] == {'turns': 5}, found)

    window.add_buttons['dispatches'].click()
    t.check('a dispatch is added', window.current == 'd0'
            and window.list.count() == 2)
    found = window.checked()
    t.check('both build', not found, found)
    window.table.duplicate(window, 'b0')
    t.check('a battle is duplicated', window.current == 'b1'
            and len(page.spec['battles']) == 2)
    window.editors['delete'].click()
    t.check('and deleted', len(page.spec['battles']) == 1)
    window.undo.undo()
    t.check('undo brings it back', len(page.spec['battles']) == 2)
    window.show_table('quests', 'b0')
    pick('template', next(i for i in page.game.templates if i != 41
                          and page.game.templates[i][0] != 298))
    t.check('another mission to copy brings its field and no ending',
            record()['encounter']['template'] != 298
            and 'survive' not in record())

    with open(page.path, 'w', encoding='utf-8') as f:
        f.write('{"battles": [')
    page.load()
    window.show_table('quests')
    errors.clear()
    window.add_buttons['battles'].click()
    with open(page.path, encoding='utf-8') as f:
        t.check('a broken file is reported, not overwritten',
                errors and f.read() == '{"battles": [', errors)
    os.remove(page.path)
    page.load()
    window.show_table('quests')
    window.add_buttons['battles'].click()
    window.editors['delete'].click()
    t.check('deleting the last one removes the file',
            not os.path.exists(page.path) and not any(ws.status().values()))


def law_page(qt, window, ws, errors):
    """The Laws page, which writes three files under laws/."""
    window.load(ws.path)
    window.show_table('laws')
    page = window.tables['laws']
    t.check('the calendar, the penalties and the laws are listed',
            window.list.count() == 7 + 4 + 85 and window.current == 'set 0')
    t.check('nothing is edited by looking', not any(ws.status().values()))

    def pick(name, value):
        box = window.editors[name]
        box.setCurrentIndex(box.findData(value))
        box.activated.emit(box.currentIndex())

    def read(name):
        with open(ws.at('laws/%s.tsv' % name), 'rb') as f:
            return f.read()
    dumped = {n: read(n) for n in ('law_sets', 'law_table', 'law_fines')}
    pick('day1', 5)
    t.check('a day of the calendar gets another law',
            page.get('set 0', 'day1') == '5'
            and ws.status()['modified'] == ['laws/law_sets.tsv']
            and '\u25cf' in window.list.currentItem().text())
    window.undo.undo()
    t.check('undo gives the extracted file again',
            read('law_sets') == dumped['law_sets'])
    window.undo.redo()

    window.show_table('laws', 'law 5')
    pick('type', 2)
    t.check('another test starts with no targets',
            page.get('law 5', 'type') == '2'
            and all(page.get('law 5', 'p%d' % k) == '0' for k in range(1, 8)))
    pick('p1', 1)
    found = window.checked()
    t.check('a law forbidding fire builds', not found
            and page.get('law 5', 'p1') == '1', found)
    pick('type', int(page.original['law 5']['type']))
    t.check('its own test again brings its own targets',
            read('law_table') == dumped['law_table'])
    window.commit('rank', '99')
    t.check('a rank out of range is not written',
            page.get('law 5', 'rank') == page.original['law 5']['rank'])
    sold = next(i for i in page.ids() if i.startswith('law')
                and page.in_stock(int(i.split()[1])))
    window.show_table('laws', sold)
    for name in ('law_card', 'antilaw_card'):
        if window.editors[name].isChecked():
            window.editors[name].click()
    t.check('a law the card keeper sells keeps a card',
            page.get(sold, 'law_card') == '1'
            or page.get(sold, 'antilaw_card') == '1')
    window.restore_row()

    window.show_table('laws', 'fine 2')
    before = page.get('fine 2', 'items').split()
    pick('item0', 364)
    t.check('a penalty item is swapped', page.get('fine 2', 'items').split()
            == ['364'] + before[1:], page.get('fine 2', 'items'))
    window.commit('cards_taken', '12')
    found = window.checked()
    t.check('penalties and calendar build', not found
            and sum(x.startswith('laws/')
            for x in ws.status()['modified']) == 2, ws.status())
    image = ws.build()[0].result()
    t.check('and the build differs from the ROM', image != ws.rom)
    window.restore_row()
    t.check('a tier comes back', read('law_fines') == dumped['law_fines'])

    # a value typed into the file: the build's complaint leads to the law
    page.sheets['law'].set(5, 'rank', '3')
    with open(ws.at('laws/law_table.tsv'), 'rb') as f:
        text = f.read().split(b'\n')
    cells = text[5].split(b'\t')
    cells[2] = b'99'
    text[5] = b'\t'.join(cells)
    with open(ws.at('laws/law_table.tsv'), 'wb') as f:
        f.write(b'\n'.join(text))
    page.reload_if_changed()
    try:
        window.checked()
        error = ''
    except SystemExit as e:
        error = str(e)
    window.show_problems(error)
    window.show_table('items')
    row = next((x for x in (window.problems.item(k) for k in
                            range(window.problems.count()))
                if 'line 6' in x.text()), None)
    if row:
        window.go_to(row)
    t.check('a build error leads to its law', window.table is page
            and window.current == 'law 5', error)
    for name in ('law_sets', 'law_table', 'law_fines'):
        shutil.copyfile(os.path.join(ws.original, 'laws', name + '.tsv'),
                        ws.at('laws/%s.tsv' % name))
    window.load(ws.path)


def main():
    w = t.work('ui', 'w')
    keep = '--keep' in sys.argv and os.path.isfile(os.path.join(w, 'mod.json'))
    if not keep:
        if os.path.exists(w):
            shutil.rmtree(w)
        os.makedirs(w)
    qt = QApplication.instance() or QApplication([])
    window = app.Window(settings=False)
    errors = []
    window.fail = errors.append
    window.rom_path = lambda: t.ROM
    window._new_folder = lambda: w
    if keep:            # undo what the last run left edited
        t.check('the workspace opens', window.load(w), errors)
        ws = window.ws
        for rel in ws.status()['modified']:
            shutil.copyfile(os.path.join(ws.original, *rel.split('/')),
                            ws.at(rel))
        window.load(w)
    else:
        window.new_workspace()
        finish(qt, window)
        ws = window.ws
        t.check('a new workspace is made and opens', ws is not None
                and not errors, errors or window.problems.count())
    ws = window.ws

    for name in data.FILES:
        window.show_table(name)
        t.check('%s: list and form' % name,
                window.list.count() > 50 and window.editors)
    window.show_table('items', 1)
    t.check('items have their pictures',
            not window.list.currentItem().icon().isNull())
    window.show_table('abilities')
    fire = next(i for i in window.tables['abilities'].ids()
                if window.tables['abilities'].get(i, 'name') == 'Fire')
    window.show_table('abilities', fire)
    number = window.number(window.tables['abilities'].get(fire, 'animation'))
    box = window.editors['animation']
    t.check('an animation is picked by ability name',
            isinstance(box, QComboBox) and 'Fire' in box.currentText(),
            box.currentText())
    t.check('its colours and pictures are found',
            window.animations.colours(number)
            and window.animations.pictures(number))
    window.show_table('jobs', 2)
    t.check('nothing is edited by looking', not any(ws.status().values()))

    path = ws.at(data.FILES['jobs'])
    with open(path, 'rb') as f:
        dumped = f.read()
    hp = window.table.get(2, 'hp')
    window.commit('hp', '77')
    t.check('a typed value reaches the file',
            data.Table(ws, 'jobs').get(2, 'hp') == '77' and hp != '77'
            and ws.status()['modified'] == ['stats/jobs.tsv'])
    t.check('the list marks the record', '●' in window.list.currentItem().text())
    window.commit('hp', '999')
    window.commit('hp', 'abc')
    t.check('a value the build would refuse is not written',
            data.Table(ws, 'jobs').get(2, 'hp') == '77')
    window.undo.undo()
    with open(path, 'rb') as f:
        t.check('undo gives the extracted file again', f.read() == dumped
                and not any(ws.status().values()))
    window.undo.redo()

    element = window.editors['innate_element']
    t.check('an element is picked by name', isinstance(element, QComboBox)
            and element.count() == 9)
    element.setCurrentIndex(1)
    element.activated.emit(1)
    found = window.checked()
    t.check('the edited workspace passes the check', not found, found)
    image = ws.build()[0].result()
    changed = [image[i] for i in
               t.diff_offsets(ws.rom, image[:len(ws.rom)])]
    t.check('the build holds both edits and no more',
            sorted(changed) == [1, 77], changed)
    window.restore_row()
    t.check('back to the original undoes both', not any(ws.status().values()),
            ws.status())

    # another program writes the file while the window is open
    data.Table(ws, 'jobs').set(3, 'move', '6')
    window.commit('jump', '5')
    again = data.Table(ws, 'jobs')
    t.check('an outside edit is kept', again.get(3, 'move') == '6'
            and again.get(2, 'jump') == '5')

    # a hand-written value the build refuses: the problem leads to the row
    with open(path, encoding='utf-8') as f:
        lines = f.read().split('\n')
    head = lines[0].split('\t')
    cells = lines[5].split('\t')
    cells[head.index('hp')] = '999'
    lines[5] = '\t'.join(cells)
    with open(path, 'w', encoding='utf-8', newline='') as f:
        f.write('\n'.join(lines))
    window.tables['jobs'].load()
    try:
        window.checked()
        error = ''
    except SystemExit as e:
        error = str(e)
    window.show_problems(error)
    rows = [window.problems.item(k) for k in range(window.problems.count())]
    row = next((x for x in rows if 'line 6' in x.text()), None)
    window.show_table('items')
    if row:
        window.go_to(row)
    t.check('a build error leads to its record', row
            and window.table.name == 'jobs' and window.current == 4, error)

    # dialogue
    shutil.copyfile(window.tables['jobs'].original_path, path)
    for name in data.FILES:
        window.tables[name].load()
    with open(ws.at('dialogue.txt'), 'rb') as f:
        dumped = f.read()
    window.show_table('dialogue')
    lines = window.tables['dialogue']
    t.check('every line survives the editor\'s form of it', len(lines.ids()) > 6000
            and all(pages.join(*pages.split(lines.get(i))) == lines.get(i)
                    for i in lines.ids()))
    key = next(i for i in lines.ids() if i.startswith('story'))
    window.show_table('dialogue', key)
    tail = pages.split(lines.get(key))[1]
    window.editors['text'].selectAll()
    window.editors['text'].insertPlainText('Hello\nthere.')
    window.editors['text'].document().setModified(True)
    window.flush()              # as a toolbar button does
    t.check('a typed line reaches dialogue.txt',
            pages.Dialogue(ws).get(key) == 'Hello@nthere.' + tail
            and ws.status()['modified'].count('dialogue.txt') == 1)
    window.commit('text', 'Xin chào' + tail)
    t.check('a letter the font lacks is not written',
            pages.Dialogue(ws).get(key) == 'Hello@nthere.' + tail)
    b = ws.build()[0]
    t.check('the edited line builds', b.result() != ws.rom)
    window.restore_row()
    with open(ws.at('dialogue.txt'), 'rb') as f:
        t.check('back to the original gives the extracted file', f.read() == dumped)

    # portraits
    window.show_table('portraits', 8)
    art = window.tables['portraits']
    t.check('portraits in the list are twice their size',
            window.list.iconSize().height() >= 2 * 88, window.list.iconSize())
    mine = t.work('ui', 'mine.png')
    same = next(i for i in art.ids() if i != 8
                and art.get(i) != art.get(8) and not art.refusal(8, art.path(i)))
    shutil.copyfile(art.path(same), mine)
    bad = t.work('ui', 'bad.png')
    with open(bad, 'wb') as f:
        f.write(b'not a picture')
    app.QFileDialog.getOpenFileName = lambda *a: (bad, '')
    errors.clear()
    window.editors['replace'].click()
    t.check('a file the build would refuse is not taken',
            errors and not art.changed(8), errors)
    app.QFileDialog.getOpenFileName = lambda *a: (mine, '')
    errors.clear()
    window.editors['replace'].click()
    t.check('a portrait is replaced', not errors and art.changed(8)
            and 'portraits/portrait008.png' in ws.status()['modified'], errors)
    t.check('and builds', ws.build()[0].result() != ws.rom)
    window.restore_row()
    t.check('and comes back', not art.changed(8)
            and not any(x.startswith('portraits') for x in ws.status()['modified']))

    law_page(qt, window, ws, errors)
    quests(qt, window, ws, errors)

    missing = [k for k, v in i18n.WORDS.items() if len(v) != 2 or not all(v)]
    t.check('every word is in both languages', not missing, missing)
    window.set_language('en')
    t.check('the window switches language',
            window.actions_['check'].text() == 'Check')
    window.set_language('vi')
    t.check('and back', window.actions_['check'].text() == 'Kiểm tra')

    # the toolbar's slow actions, with the dialogs answered here
    window.load(w)
    window.show_table('jobs', 4)
    window.restore_row()        # the refused value above
    window.show_table('jobs', 2)
    window.commit('hp', '77')
    told, opened, started = [], [], []
    window.tell = told.append
    app.QDesktopServices.openUrl = opened.append
    window.export()
    finish(qt, window)
    t.check('export writes the patches', told and opened and all(
        os.path.isfile(ws.at('build/mod.' + x)) for x in ('gba', 'bps', 'ips')))
    mod = t.work('ui', 'mod.fftamod')
    app.QFileDialog.getSaveFileName = lambda *a: (mod, '')
    window.save_mod()
    finish(qt, window)
    t.check('save .fftamod', os.path.isfile(mod))
    os.environ['RECOMP'] = 'emulator'
    app.subprocess.Popen = lambda args, **k: started.append(args)
    window.play()
    finish(qt, window)
    t.check('play starts the emulator on the build', started == [
        ['emulator', 'play', ws.at('build/mod.gba')]], started)

    window.setAttribute(Qt.WA_DontShowOnScreen)
    window.show()
    qt.processEvents()
    shot = t.work('ui', 'jobs.png')
    window.grab().save(shot)
    t.check('a picture of the window', os.path.getsize(shot) > 5000, shot)
    return t.finish()


if __name__ == '__main__':
    sys.exit(main())
