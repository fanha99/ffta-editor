#!/usr/bin/env python3
"""Checks for FFTA Editor (ffta/ui/), with the window off screen.

    python tests/ui_test.py [PART] [--keep]

PART is one of PARTS below (all of them if none is named); each makes its own
workspace, so parts can run at the same time.  --keep opens the workspace of the
last run instead of making one, so the check of "new workspace" is left out.
"""
import csv
import json
import os
import re
import struct
import shutil
import sys
import time

import testlib as t

# Windows: the real platform, for its fonts; the window is never put on screen
if os.name != 'nt':
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'

try:
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox,
                                   QPushButton, QWidget)
except ModuleNotFoundError:
    print('[ok] skipped: PySide6 is not installed')
    sys.exit(0)

from ffta import modfile, workspace
from ffta.gamedata import learn
from ffta.gfx.spells import PLAYABLE
from ffta.scene import preview, scriptasm, stage
from ffta.ui import app, commands, data, i18n, pages, scenedata
from ffta.ui.gamescenes import Context
from ffta.ui.spellview import SpellView


HERE = 'ui'             # this run's folder under build/test


def finish(qt, window):
    """Wait for the window's slow call and let its answer arrive."""
    window.job.wait()
    qt.processEvents()


def new(window, kind=None):
    """Press "New..." and, if it asks, choose `kind`."""
    window.dialog = None
    window.new_button.click()
    if window.dialog:
        if kind:
            window.dialog.pick(kind)
        window.dialog.accept()


def quests(qt, window, ws, errors):
    """The page of new missions, which writes new_battles.json."""
    from PySide6.QtTest import QTest
    if os.path.exists(ws.at('new_battles.json')):
        os.remove(ws.at('new_battles.json'))
    window.load(ws.path)
    window.show_table('quests')
    page = window.tables['quests']
    t.check('an empty list, with a button to add',
            not window.list.count() and window.new_button.isEnabled()
            and window.yours)
    window.show_table('missions')
    t.check('the missions entry lists the game\'s first',
            not window.yours and window.list.count() > 100
            and window.menu.currentItem().data(0, Qt.UserRole) == 'missions')
    window.new_button.click()
    asked = list(window.dialog.choices)
    window.dialog.reject()
    t.check('New asks which kind of mission',
            asked == ['battles', 'dispatches']
            and not os.path.exists(ws.at('new_battles.json')), asked)
    window.tabs.setCurrentIndex(1)

    def record():
        return page.record(window.current)

    def pick(name, value):
        box = window.editors[name]
        box.setCurrentIndex(box.findData(value))
        box.activated.emit(box.currentIndex())

    new(window, 'battles')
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
                    and view.tile_at(view.spot(x, y)) == (x, y)
                    and not view.unit_at(view.spot(x, y)))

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
    window.editors['unit_form'].accept()
    qt.processEvents()
    window.editors['level'].setValue(9)
    units = record()['encounter']['units']
    t.check('an enemy is added', len(units) == len(enemies) + 1
            and units[-1]['level'] == 9
            and len({(u['x'], u['y']) for u in units}) == len(units), units)
    window.editors['edit_unit'].click()
    form = window.editors['unit_form']
    form.widgets['equip1'].setCurrentIndex(form.widgets['equip1'].findData(2))
    form.accept()
    qt.processEvents()
    t.check('the form of an enemy stores what it changes',
            record()['encounter']['units'][-1].get('equip1') == 2
            and not window.checked())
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

    new(window, 'dispatches')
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
    new(window, 'battles')
    with open(page.path, encoding='utf-8') as f:
        t.check('a broken file is reported, not overwritten',
                errors and f.read() == '{"battles": [', errors)
    os.remove(page.path)
    page.load()
    window.show_table('quests')
    new(window, 'battles')
    window.editors['delete'].click()
    t.check('deleting the last one removes the file',
            not os.path.exists(page.path) and not any(ws.status().values()))


def battle_lists(qt, window, ws, errors):
    """The Battles page: the game's, ours, and the changed ones."""
    if os.path.exists(ws.at('new_battles.json')):
        os.remove(ws.at('new_battles.json'))
    window.load(ws.path)
    errors.clear()
    window.show_table('shipped')
    e = next(i for i in window.tables['shipped'].ids()
             if window.battle_template(i) is not None)
    window.show_table('shipped', e)
    t.check('a battle of the game can be copied',
            window.duplicate_button.isEnabled()
            and window.new_button.isEnabled())
    window.duplicate_button.click()

    def here():
        return window.menu.currentItem().data(0, Qt.UserRole)
    t.check('the copy is ours, on the same page', not errors
            and window.current == 'b0' and window.yours and here() == 'shipped'
            and window.list.count() == 1, (errors, window.current, here()))
    new(window)
    t.check('New adds another battle there', window.current == 'b1'
            and here() == 'shipped' and window.list.count() == 2)
    window.duplicate_button.click()
    t.check('and one of ours duplicates', window.current == 'b2'
            and window.list.count() == 3, window.current)
    window.tabs.setCurrentIndex(2)
    t.check('nothing of the game is changed yet', not window.list.count()
            and not window.duplicate_button.isEnabled())
    window.undo.setIndex(0)
    window.show_table('missions', 1)
    window.commit('gil', '800')
    window.tabs.setCurrentIndex(2)
    t.check('a changed record is listed under changed',
            window.shown == [1] and window.current == 1
            and window.tabs.tabText(2)[-3:] == '(1)', window.shown)
    window.undo.setIndex(0)
    window.show_table('screens')
    t.check('a page that takes no new records has two lists',
            not window.tabs.isTabVisible(1)
            and not window.new_button.isEnabled()
            and not window.duplicate_button.isEnabled())


def people_page(qt, window, ws, errors):
    """The random names of units who join the clan."""
    window.load(ws.path)
    window.show_table('people')
    page = window.tables['people']
    t.check('725 names, under three headings', len(page.ids()) == 725
            and window.list.count() == 728 and window.current == 0
            and not any(ws.status().values()))

    def type_in(text):
        box = window.editors['text']
        box.selectAll()
        box.insert(text)
        window.flush()

    first = page.get(0)
    type_in('Minh')
    t.check('a typed name is stored', page.get(0) == 'Minh'
            and ws.status()['modified'] == ['names/people.tsv']
            and 'Minh' in window.list.currentItem().text())
    type_in('a@b')
    t.check('a name the game cannot hold is refused', page.get(0) == 'Minh')
    window.undo.undo()
    t.check('undo restores it, byte for byte', page.get(0) == first
            and not any(ws.status().values()), ws.status())
    window.search.setText(page.get(310))
    shown = [window.list.item(k).data(Qt.UserRole)
             for k in range(window.list.count())
             if not window.list.item(k).isHidden()]
    t.check('a name can be searched for', 310 in shown and 0 not in shown)
    window.search.clear()


def law_page(qt, window, ws, errors):
    """The three law pages, which write three files under laws/."""
    window.load(ws.path)
    page, sets, fines = (window.tables[n]
                         for n in ('laws', 'lawsets', 'fines'))
    t.check('the laws, the calendar and the penalties have a page each',
            (len(page.ids()), len(sets.ids()), len(fines.ids()))
            == (85, 7, 4))
    window.show_table('lawsets')
    t.check('nothing is edited by looking', not any(ws.status().values()))

    def pick(name, value):
        box = window.editors[name]
        box.setCurrentIndex(box.findData(value))
        box.activated.emit(box.currentIndex())

    def read(name):
        return ws.files.data('laws/%s.tsv' % name)
    dumped = {n: read(n) for n in ('law_sets', 'law_table', 'law_fines')}
    pick('day1', 5)
    t.check('a day of the calendar gets another law',
            sets.get('set 0', 'day1') == '5'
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

    window.show_table('fines', 'fine 2')
    before = fines.get('fine 2', 'items').split()
    pick('item0', 364)
    t.check('a penalty item is swapped', fines.get('fine 2', 'items').split()
            == ['364'] + before[1:], fines.get('fine 2', 'items'))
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
        workspace.restore(ws, 'laws/%s.tsv' % name)
    window.load(ws.path)


def new_steps(lens, blocks):
    """Facing, gestures, box corners and steps run alongside, as lines."""
    corners = set()
    for block in blocks:
        for line in block.partition('\n')[2].splitlines():
            words = scriptasm.OFFSET.sub('', line).split()
            if words[:1] == ['message']:
                corners.add(int(words[3]))
    lines = ['message {0} 2 %d' % v for v in sorted(corners | {0, 7, 64})]
    steps = scenedata.parse(lines, ['x'])
    again = scenedata.lines_of(steps)[0]
    t.check('every box corner survives, shipped or not', corners >= {128, 130}
            and [s['op'] for s in steps] == ['say'] * len(lines)
            and [a.split()[-1] for a in again]
            == [b.split()[-1] for b in lines], (sorted(corners), again))

    script = ['place 2 8/8 0 0/2 0', 'facing 2 3 1', 'animate 2 8 0',
              'set_animation 2 0 0', 'refresh 2', 'spawn @a', 'goto @b', '@a:',
              'walk_to 2 9 8 0 0 1', 'end', '@b:', 'wait_all']
    steps = scenedata.parse(script, [])
    t.check('each new step reads and writes back its lines',
            [s['op'] for s in steps] == ['place', 'turn', 'gesture', 'pose',
                                         'stand', 'walk', 'join']
            and steps[5]['side'] == ['a', 'b']
            and scenedata.lines_of(steps)[0] == script, steps)
    other = ['facing 2 3 0', 'facing 2 7 1', 'spawn @a', 'wait 5']
    t.check('what the form cannot show stays a line',
            [s['op'] for s in scenedata.parse(other, [])]
            == ['other', 'other', 'other', 'wait'])
    t.check('the facing follows a turn',
            scenedata.facing_before(steps, 0) == {2: 0}
            and scenedata.facing_before(steps, 1) == {2: 3})
    mine = dict(scenedata.new_step('walk', 2), side=True)
    made = scenedata.lines_of([{'op': 'other', 'line': '@side1:'}, mine,
                               mine])[0]
    labels = [x for x in made if x.startswith('@')]
    t.check('new labels are not taken twice',
            len(set(labels)) == len(labels) == 5
            and scriptasm.loads('\n'.join(made), lens), labels)


def branches(lens):
    """Several commands in one branch, and how a branch is rearranged."""
    script = ['spawn @a', 'goto @b', '@a:', 'walk_to 2 9 8 0 0 1', 'wait 20',
              'shake 3 2 8 0', 'facing 2 1 1', 'end', '@b:', 'wait 5',
              'wait_all']
    steps = scenedata.parse(script, [])
    t.check('a branch of several commands reads and writes back',
            [s['op'] for s in steps]
            == ['walk', 'wait', 'other', 'turn', 'wait', 'join']
            and [s.get('side') for s in steps] == [['a', 'b']] * 4 + [None] * 2
            and scenedata.lines_of(steps)[0] == script, steps)
    t.check('a blank line warns of nothing',
            scenedata.problems(scenedata.parse(['', 'wait 5'], [])) == [])
    other = ['spawn @a', 'goto @b', '@a:', 'goto @b', 'end', '@b:']
    t.check('a branch with a jump stays lines',
            [s['op'] for s in scenedata.parse(other, [])] == ['other'] * 6)

    def order(new):
        out = [(n, s.get('side') and s['side'][0])
               for n, s in ((s['n'], s) for s in new)]
        lines = scenedata.lines_of(new)[0]
        scriptasm.loads('\n'.join(lines).format(0), lens)
        return out

    marked = [dict(s, n=n) for n, s in enumerate(steps)]
    moved, at = scenedata.move(marked, 4, -1)
    t.check('a step outside jumps over the whole branch',
            at == 0 and [n for n, _ in order(moved)] == [4, 0, 1, 2, 3, 5])
    moved, at = scenedata.move(marked, 3, 1)
    t.check('the last of a branch takes the branch along',
            at == 4 and [n for n, _ in order(moved)] == [4, 0, 1, 2, 3, 5])
    moved, at = scenedata.move(marked, 1, 1)
    t.check('inside a branch two steps change places',
            at == 2 and [n for n, _ in order(moved)] == [0, 2, 1, 3, 4, 5])
    left, at = scenedata.leave(marked, 1)
    t.check('a step leaves the middle of a branch to below it',
            at == 3 and order(left)[:4]
            == [(0, 'a'), (2, 'a'), (3, 'a'), (1, None)], order(left))
    cut = order(scenedata.split_branch(marked, 2))
    t.check('a branch is split and joined again',
            [s for _, s in cut] == ['a', 'a', 'side1', 'side1', None, None]
            and order(scenedata.join_above(marked, 4))[4] == (4, 'a'), cut)


def command_steps(qt, window, ws, page, key):
    """Any command, through the same form as the game's scenes."""
    def steps():
        return page.steps(key)

    def pick(name, value):
        box = window.editors[name]
        box.setCurrentIndex(box.findData(value))
        box.activated.emit(box.currentIndex())

    def open_new(command):
        pick('add_kind', 'other')
        window.editors['add_step'].click()
        form = window.editors['dialog']
        form.command.setCurrentIndex(form.command.findData(command))
        return form

    def select(n):
        window.editors['steps'].setCurrentRow(n)
        qt.processEvents()

    before = page.text_of(key)
    select(len(steps()) - 1)
    n = len(steps())
    lines = []
    for command in commands.COMMANDS:
        if command != 'message':
            form = open_new(command)
            lines.append(form.command.currentData() == command)
            form.reject()
    t.check('every command is offered, a line of dialogue by its own step',
            all(lines) and len(lines) == len(commands.COMMANDS) - 1
            and form.command.findData('message') < 0)
    form = open_new('shake')
    form.widget(1).setValue(2)
    form.accept()
    t.check('a command is added from its form',
            len(steps()) == n + 1
            and steps()[-1] == {'op': 'other', 'line': 'shake 0 2 0 0'}
            and '(shake)' not in window.editors['steps'].currentItem().text()
            and commands.title('shake', window.language).split('  (')[0]
            in window.editors['steps'].currentItem().text(), steps()[-1:])
    window.editors['edit_command'].click()
    form = window.editors['dialog']
    form.widget(2).setValue(9)
    form.accept()
    t.check('and edited again', steps()[-1]['line'] == 'shake 0 2 9 0')
    window.editors['step_up'].click()
    t.check('and moved', steps()[-2]['op'] == 'other')
    window.editors['step_drop'].click()
    t.check('and removed', len(steps()) == n)

    select(n - 1)
    form = open_new('goto')
    form.accept()
    t.check('a jump to no label is refused',
            len(steps()) == n and form.error.text(), form.error.text())
    form.reject()
    form = open_new(commands.LABEL)
    form.widget(0).setText('out')
    form.accept()
    t.check('a label the battle has is refused',
            len(steps()) == n and form.error.text())
    form.widget(0).setText('here')
    form.accept()
    open_new('goto').accept()
    t.check('a label and a jump to it',
            [s['line'] for s in steps()[-2:]] == ['@here:', 'goto @here'],
            steps()[-2:])
    select(len(steps()) - 2)
    window.editors['step_drop'].click()
    t.check('a label still jumped to is not removed',
            len(steps()) == n + 2)
    window.undo.undo()
    window.undo.undo()

    select(len(steps()) - 1)
    form = open_new('facing')
    form.widget(0).setCurrentIndex(form.widget(0).findData(9))
    form.accept()
    warning = window.editors.get('step_warning')
    t.check('a command about a character not on the map is warned of',
            warning is not None and str(len(steps())) in warning.text())
    window.undo.undo()

    pick('add_kind', 'walk')
    window.editors['add_step'].click()
    window.editors['side'].setChecked(True)
    qt.processEvents()
    first = window.editors['steps'].currentRow()
    for command in ('wait', 'shake'):
        row = window.editors['steps'].currentRow()
        open_new(command).accept()
        select(row + 1)
        window.editors['side_same'].setChecked(True)
        qt.processEvents()
    run = steps()[first:first + 3]
    t.check('several commands share a branch',
            [s['op'] for s in run] == ['walk', 'wait', 'other']
            and len({tuple(s['side']) for s in run}) == 1
            and steps()[first + 3]['op'] == 'join'
            and 'branch_info' in window.editors
            and window.editors['steps'].currentItem().text()[4] == '└', run)
    select(first)
    open_new('sfx').accept()
    t.check('a new step goes below the branch',
            steps()[first + 3]['line'].startswith('sfx')
            and 'side' not in steps()[first + 3])
    select(first + 2)
    window.editors['edit_command'].click()
    form = window.editors['dialog']
    form.command.setCurrentIndex(form.command.findData('wait_all'))
    form.accept()
    t.check('a branch does not take a wait for branches',
            steps()[first + 2]['line'].startswith('shake')
            and form.error.text())
    form.reject()
    select(first)
    window.editors['all_fields'].click()
    form = window.editors['dialog']
    form.widget(5).setValue(3)
    form.accept()
    t.check('every field of a friendly step, which stays in its branch',
            steps()[first]['op'] == 'walk' and steps()[first]['speed'] == 3
            and steps()[first]['side'] == steps()[first + 1]['side'])
    with open(ws.at('scenes/' + key), encoding='utf-8') as f:
        stored = f.read()
    t.check('the branch is read back to the same file',
            page.with_steps(key, steps()) == stored and not window.checked())
    while page.text_of(key) != before:
        window.undo.undo()


def saved_earlier(window, ws, page):
    """A file as the page wrote it before commands had forms."""
    script = ['setmap scene', 'maptype 1', 'load_units', 'bgm default',
              'brightness 19 60 100', 'wait 60', 'spawn @side1',
              'goto @side1_done', '@side1:', 'walk_to 2 9 8 0 0 1', 'end',
              '@side1_done:', 'shake_off', 'message {0} 2 0', 'wait_all']
    spec = {'name': 'Old', 'script': script, 'text': ['Hi@a@c@0'],
            'battle': True}
    old = json.dumps(spec, ensure_ascii=False, indent=1) + '\n'
    page.write('scene9.json', old)
    t.check('a scene saved earlier reads and writes the same',
            page.with_steps('scene9.json', page.steps('scene9.json')) == old,
            page.steps('scene9.json'))
    page.write('scene9.json', None)


def plays(ws, name):
    """Our own scene player runs a new scene to its battle."""
    data, event = preview.workspace_scene_data(ws, name)
    played = stage.Stage.of_event(data, event, tap=20)
    over = played.run()
    seen = {x[2] for x in played.seen}
    t.check('the scene player plays the new steps', over and not played.error
            and {'spawn', 'facing', 'animate', 'set_animation', 'refresh',
                 'wait_all'} <= seen and not played.skipped,
            (over, played.error, dict(played.skipped)))


def scene_page(qt, window, ws, errors):
    """The page of new scenes, and the mission that plays one."""
    shutil.rmtree(ws.at('scenes'), ignore_errors=True)
    if os.path.exists(ws.at('new_battles.json')):
        os.remove(ws.at('new_battles.json'))
    window.load(ws.path)

    # every shipped script line survives the form's model
    lens = scriptasm.lengths(ws.rom)
    with open(ws.was('scripts.txt'), encoding='utf-8') as f:
        blocks = f.read().split('[script ')[1:]
    differ, total = [], 0
    for block in blocks:
        head, _, body = block.partition('\n')
        lines = [scriptasm.OFFSET.sub('', x).strip()
                 for x in body.splitlines()]
        lines = [x for x in lines if x and not x.startswith('#')]
        again = scenedata.lines_of(scenedata.parse(lines, []))[0]
        total += 1
        if scriptasm.loads('\n'.join(again), lens) \
                != scriptasm.loads('\n'.join(lines), lens):
            differ.append(head)
    t.check('the shipped scripts keep their bytes as steps',
            total > 200 and not differ, (total, differ[:3]))
    new_steps(lens, blocks)
    branches(lens)

    window.show_table('scenes')
    page = window.tables['scenes']
    t.check('no scene yet, with a button to add one',
            not window.list.count() and window.new_button.isEnabled()
            and window.yours)
    new(window)
    key = window.current
    t.check('a scene is added', key == 'scene1.json'
            and ws.status()['added'] == ['scenes/scene1.json'])

    def steps():
        return page.steps(key)

    def pick(name, value):
        box = window.editors[name]
        box.setCurrentIndex(box.findData(value))
        box.activated.emit(box.currentIndex())

    def select(n):
        window.editors['steps'].setCurrentRow(n)
        qt.processEvents()

    select(len(steps()) - 1)
    n = len(steps())
    pick('add_kind', 'place')
    window.editors['add_step'].click()
    window.editors['x'].setValue(8)
    window.editors['y'].setValue(9)
    pick('actor', 8)
    t.check('a character is put on the map',
            len(steps()) == n + 1 and steps()[-1]['op'] == 'place'
            and (steps()[-1]['actor'], steps()[-1]['x'], steps()[-1]['y'])
            == (8, 8, 9), steps()[-1:])
    t.check('no map before a battle plays the scene',
            'map_view' not in window.editors)
    window.editors['step_up'].click()
    t.check('a step moves up', steps()[-2]['op'] == 'place'
            and window.editors['steps'].currentRow() == len(steps()) - 2)
    select(len(steps()) - 1)
    box = window.editors['text']
    box.setPlainText('Kupo!\nKupo!')
    box.done()
    t.check('a line is rewritten', steps()[-1]['text'] == 'Kupo!@nKupo!',
            steps()[-1])
    box = window.editors['text']
    box.setPlainText('Xin ch\u00e0o')
    box.done()
    t.check('a letter the font lacks is refused',
            steps()[-1]['text'] == 'Kupo!@nKupo!')
    spec = dict(page.files[key])
    spec['script'] = spec['script'] + ['.byte 6B']
    page.write(key, json.dumps(spec, ensure_ascii=False, indent=1) + '\n')
    window.show_table('scenes', key)
    select(len(steps()) - 1)
    line = window.editors['line']
    line.setText('no_such_command 1')
    line.editingFinished.emit()
    t.check('a line with no form that does not assemble is refused',
            steps()[-1]['line'] == '.byte 6B', steps()[-1])
    window.editors['step_drop'].click()
    command_steps(qt, window, ws, page, key)
    saved_earlier(window, ws, page)
    window.show_table('scenes', key)
    select(len(steps()) - 1)

    def add(kind):
        pick('add_kind', kind)
        window.editors['add_step'].click()

    before = page.text_of(key)
    n = len(steps())
    box = window.editors.get('flags')
    pick('flags', 146)
    t.check('the box corner is chosen by name', box is not None
            and steps()[-1]['flags'] == 146
            and window.editors['flags'].currentText()
            in commands.BOX[3][1:], steps()[-1])
    add('walk')
    window.editors['side'].setChecked(True)
    qt.processEvents()
    t.check('a walk that is not waited for gets a step that waits',
            [s['op'] for s in steps()[n:]] == ['walk', 'join']
            and steps()[n]['side'] and 'side_warning' not in window.editors,
            steps()[n:])
    add('turn')
    pick('facing', 2)
    t.check('a character is turned', steps()[n + 1] == {
        'op': 'turn', 'actor': steps()[n]['actor'], 'facing': 2},
        steps()[n + 1])
    add('gesture')
    pick('mode', 1)
    window.editors['anim'].setValue(34)
    add('pose')
    window.editors['picture'].setValue(2)
    add('stand')
    who = steps()[n]['actor']
    script = page.files[key]['script']
    t.check('gestures are written', all(line in script for line in (
        'animate %d 34 1' % who, 'set_animation %d 0 2' % who,
        'refresh %d' % who)), script)
    with open(ws.at('scenes/' + key), encoding='utf-8') as f:
        stored = f.read()
    t.check('storing the steps again keeps the file',
            page.with_steps(key, steps()) == stored)
    plays(ws, page.files[key]['name'])
    select(next(i for i, s in enumerate(steps()) if s.get('side')))
    window.editors['side'].setChecked(False)
    qt.processEvents()
    t.check('and can be waited for again',
            not any(s.get('side') for s in steps()))
    window.editors['side'].setChecked(True)
    qt.processEvents()
    select(next(i for i, s in enumerate(steps()) if s['op'] == 'join'))
    window.editors['step_drop'].click()
    t.check('a step left without a wait is warned about',
            'side_warning' in window.editors)
    window.undo.undo()
    t.check('the new steps build', not window.checked())
    while page.text_of(key) != before:
        window.undo.undo()
    window.flush()
    t.check('and it builds', not window.checked())

    # the mission that plays it
    window.show_table('quests')
    new(window, 'battles')
    quests_ = window.tables['quests']
    pick('scene', page.files[key]['name'])
    t.check('a battle takes the scene',
            quests_.record('b0')['event'] == page.files[key]['name'])
    found = window.checked()
    t.check('and both build together', not found, found)
    with_scene = ws.build()[0].result()
    window.show_table('scenes', key)
    select(next(i for i, s in enumerate(steps()) if s['op'] == 'place'))
    view = window.editors.get('map_view')
    if t.check('now the map is shown', view is not None):
        grid = quests_.game.terrain(quests_.record('b0')['encounter']['map'])
        free = next((x, y) for y in range(16) for x in range(16)
                    if grid[y][x][0] and not grid[y][x][1]
                    and (x, y) != (8, 9))
        view.clicked.emit(*free)
        place = next(s for s in steps() if s['op'] == 'place')
        t.check('a click moves the character', (place['x'], place['y'])
                == free, (free, place))
    box = window.editors['name']
    box.setText('Ambush')
    box.editingFinished.emit()
    t.check('renaming takes the mission along',
            page.files[key]['name'] == 'Ambush'
            and quests_.record('b0')['event'] == 'Ambush')
    window.undo.undo()
    t.check('as one step to undo',
            quests_.record('b0')['event'] == page.files[key]['name']
            != 'Ambush')
    window.show_table('quests')
    pick('ending', 'survive')
    t.check('an ending takes the place of the scene',
            'event' not in quests_.record('b0')
            and 'survive' in quests_.record('b0'))
    window.undo.undo()
    window.show_table('scenes', key)
    window.editors['duplicate'].click()
    t.check('a scene is duplicated under another name',
            len(page.files) == 2 and len(set(page.names())) == 2,
            page.names())
    window.editors['delete'].click()
    window.show_table('scenes', key)
    window.editors['delete'].click()
    t.check('deleting a scene frees its mission', not page.files
            and 'event' not in quests_.record('b0')
            and not os.path.exists(ws.at('scenes/' + key)))
    window.undo.undo()
    t.check('and can be undone', list(page.files) == [key]
            and ws.build()[0].result() != with_scene
            and quests_.record('b0')['event'] == page.files[key]['name'])
    shutil.rmtree(ws.at('scenes'))
    os.remove(ws.at('new_battles.json'))
    window.load(ws.path)


def ai_page(qt, window, ws, errors):
    """The AI page, which writes three files under ai/."""
    window.load(ws.path)
    window.show_table('ai', 3)
    page = window.tables['ai']
    t.check('every effect rule is listed',
            window.list.count() == 92 and window.current == 3)
    t.check('nothing is edited by looking', not any(ws.status().values()))

    def pick(name, value):
        box = window.editors[name]
        box.setCurrentIndex(box.findData(value))
        box.activated.emit(box.currentIndex())

    roll = page.parts(3, 'gate')[0]
    window.commit(roll, '200')
    t.check('a chance over 101 is refused', page.get(3, roll) == '11'
            and not any(ws.status().values()))
    window.commit(roll, '40')
    test = page.parts(3, 'check')[0]
    pick(test, 'Poison')
    pick('judged_like', 5)
    t.check('a roll, a tested status and the copied rule are stored',
            sorted(ws.status()['modified']) == [
                'ai/ai_checks.tsv', 'ai/ai_gates.tsv', 'ai/ai_rules.tsv']
            and not page.parts(3, 'gate') and page.rows == [3])
    t.check('and build', not window.checked())
    window.undo.undo()
    t.check('an edited roll marks its rule', page.get(3, roll) == '40'
            and '\u25cf' in window.list.item(2).text())
    for _ in range(2):
        window.undo.undo()
    t.check('undo gives the extracted files again',
            not any(ws.status().values()))

    window.show_table('ai', 50)
    shared = page.parts(50, 'gate')[0]
    window.commit(shared, '30')
    t.check('a shared roll marks every rule that copies its routine',
            page.rows == [15, 50] and '\u25cf' in window.list.item(14).text())
    window.restore_row()
    t.check('"back to the original" takes it back',
            not any(ws.status().values()))


def world_page(qt, window, ws, errors):
    """The World map page, which writes files under world/."""
    window.load(ws.path)
    window.show_table('worldmap', 'place 2')
    page = window.tables['worldmap']
    t.check('the places and the clan rules are listed',
            window.list.count() == 31 and window.current == 'place 2')
    t.check('nothing is edited by looking', not any(ws.status().values()))
    window.commit('pub', '9')
    t.check('a pub the game has no list for is refused',
            page.get('place 2', 'pub') == '1'
            and not any(ws.status().values()))
    types = page.get('place 2', 'discount_item_types')
    window.editors['discount 6'].click()        # broadsword
    window.editors['prison'].click()
    window.commit('goal', 's4')
    t.check('a town and a clan are stored',
            '6' in page.get('place 2', 'discount_item_types').split()
            and page.get('place 2', 'goal') == 's4'
            and sorted(ws.status()['modified']) == [
                'world/clans.tsv', 'world/facilities.tsv', 'world/towns.tsv']
            and '\u25cf' in window.list.currentItem().text())
    window.show_table('worldmap', 'clans 0')
    window.commit('clan_lifetime_days', '10')
    window.commit('chance 0', '101')
    t.check('a clan rule is stored, a chance over 100 is not',
            page.get('clans 0', 'clan_lifetime_days') == '10'
            and page.get('clans 0', 'chance 0') == '40')
    t.check('and they build', not window.checked())
    while window.undo.canUndo():
        window.undo.undo()
    t.check('undo gives the extracted files again',
            not any(ws.status().values())
            and page.get('place 2', 'discount_item_types') == types)


def world_map(qt, window, ws, errors):
    """The World map page's button: the map drawn and walked, off screen."""
    window.load(ws.path)
    window.show_table('worldmap', 'place 2')
    window.editors['map'].click()
    view = window.world_map
    t.check('the map opens and draws', view is not None
            and view.image is not None and view.image.width() == 240,
            view and view.status.text())
    first = view.image
    view.point(*view.world.slots[19])
    t.check('the cursor over a spot changes the picture', view.image != first)
    view.walk_to(20)
    view.step(1)
    walking = view.frames is not None
    view.step(10000)
    t.check('a click walks there and days pass',
            walking and view.frames is None and view.state['party'] == 20
            and view.state['day'] > 1, (view.state['party'], view.state['day']))
    view.toggle_clan(19)
    view.walk_to(19)
    view.step(10000)
    t.check('a clan stops the walk',
            view.state['markers'] and view.state['party']
            == view.state['markers'][0]['slot'], view.status.text())
    view.clan.setCurrentIndex(view.clan.count() - 1)
    view.put(5)
    view.step(10)
    falling = view.image
    view.step(1000)
    t.check('a new place drops onto a free spot',
            (5, 1) in view.state['places'].values() and view.frames is None
            and falling != view.image,
            (view.state['places'], view.state['scroll']))
    view.restart()
    still = view.image
    view.press('start')
    opened = view.image
    view.press('down')
    view.press('a')                     # a new game's second row: Area List
    listed = view.state.get('menu', {}).get('kind')
    view.press('down')
    view.press('a')
    view.step(10000)
    t.check('the menu opens, lists the places and goes to one',
            opened != still and listed == 'list' and 'menu' not in view.state
            and view.state['cursor'] != (view.world.slots[18][0] + 8,
                                         view.world.slots[18][1] + 8),
            '%s %s %s' % (listed, view.state.get('cursor'),
                          view.status.text()))
    view.restart()
    view.point(view.world.slots[18][0] + 8, view.world.slots[18][1] + 8)
    still = view.image
    view.press('r')
    info = view.state.get('menu', {}).get('place')
    shown = view.image
    view.press('b')
    t.check('a place shows its Info window and closes it',
            info == 2 and shown != still and 'menu' not in view.state,
            '%s' % info)
    view.restart()
    view.press('l')
    for _ in range(8):
        view.press('down')
    menu = view.state.get('menu', {})
    t.check('L shows the laws of the calendar and scrolls them',
            menu.get('kind') == 'law' and (menu.get('row'),
                                           menu.get('first')) == (6, 2),
            '%s' % menu)
    view.press('right')
    view.press('select')
    helped = view.state['menu']
    for _ in range(9):
        view.press('a')
    after = view.state['menu']
    view.press('b')
    view.restart()
    view.point(view.world.slots[18][0] + 8, view.world.slots[18][1] + 8)
    still = view.image
    view.press('select')
    kind = view.state.get('menu', {}).get('kind')
    shown = view.image
    view.press('a')
    t.check('SELECT shows the HELP of a law and of a place',
            helped.get('help') == 0 and helped.get('column') == 1
            and after.get('help') is None and kind == 'help'
            and shown != still and 'menu' not in view.state,
            '%s %s %s' % (helped, after, kind))
    view.restart()
    view.walk_to(19)
    view.step(10000)
    menu = view.state.get('menu', {})
    t.check('arriving at a town opens its menu',
            menu.get('kind') == 'town' and menu.get('place') == 3, '%s' % menu)
    view.restart()
    view.state['flags'] = {0x580}
    view.walk_to(19)
    view.step(10000)
    listed = view.state.get('missions', [])
    del view.state['menu']
    view.walk_to(18)
    view.step(10000)
    t.check('the story mission on offer is named on arriving at its place',
            (2, 0) in listed and '2' in view.status.text()
            and 'menu' not in view.state,
            '%s %s' % (listed, view.status.text()))
    view.places.setCurrentIndex(1)
    view.locked.setChecked(True)
    view.restart()
    t.check('every place can be shown', len(view.state['places']) > 25
            and view.state['open'] == 3 and view.image is not None,
            len(view.state['places']))
    bad = ws.at('scenes/refused.json')
    os.makedirs(os.path.dirname(bad), exist_ok=True)
    with open(bad, 'w') as f:
        f.write('{"name": "refused", "text": [], "script": ["no_such"]}')
    view.open_pub(2)
    t.check('the pub names an edit the build refuses',
            view.room is None and 'no_such' in view.status.text(),
            view.status.text())
    os.remove(bad)
    files = {n for _, _, names in os.walk(ws.at('maps')) for n in names}
    view.restart()
    before = view.image
    view.open_pub(2)
    t.check('the pub opens and puts no file in the workspace',
            view.room is not None and view.image != before
            and files == {n for _, _, names in os.walk(ws.at('maps'))
                          for n in names}, view.status.text())
    from ffta.gamedata import worldmenu
    view.restart()
    flag = view.world.rules['card_keeper_flag']
    view.state.setdefault('flags', set()).add(flag)
    view.open_town(5)                   # Cadoan, the town with a card keeper
    rows = [what for what, _ in worldmenu.items(view.world, view.state)]
    for _ in range([what[2] for what in rows].index('card keeper')):
        view.press('down')
    view.press('a')
    opened = dict(view.state['menu'])
    greeting = view.image
    view.press('a')                     # the first visit's words
    while view.state['menu']['screen'] == 'say':
        view.press('a')
    listed = view.image
    view.press('down')
    moved = view.state['menu']['row'], view.image != listed
    view.press('b')
    view.press('b')
    view.press('a')
    t.check('the card keeper shows its greeting and stock, and is left',
            opened['kind'] == 'cards' and listed != greeting
            and moved == (1, True) and view.state['menu']['kind'] == 'town',
            '%s %s %s' % (opened, moved, view.status.text()))
    t.check('the card keeper puts no file in the workspace',
            files == {n for _, _, names in os.walk(ws.at('maps'))
                      for n in names})
    t.check('looking at the map edits nothing', not any(ws.status().values())
            and not errors, errors)
    window.close_world_map()


def edit_and_delete(window, ws, page, errors):
    """The unit form and the deleting of a unit the game has."""
    errors.clear()
    before = ws.status()['modified']
    window.show_table('shipped', 1)
    was = ws.build()[0].get_units(1)
    page.unit = 0
    window.show_table('shipped', 1)
    window.editors['edit_unit'].click()
    form = window.editors['unit_form']
    form.accept()
    t.check('a form left alone changes nothing', not page.modified(1))
    window.editors['edit_unit'].click()
    form = window.editors['unit_form']
    form.widgets['level_random'].setValue(3)
    form.widgets['equip0'].setCurrentIndex(
        form.widgets['equip0'].findData(1))
    form.flags.item(1).setCheckState(Qt.Checked)
    form.tick(Qt.Checked)
    form.accept()
    now = ws.build()[0].get_units(1)
    t.check('every field of the form reaches the build',
            now[0][4] == 3 and now[0][8] == 1 and now[0][0x2B] & 8
            and now[0][0x14] == 0xFF and now[1:] == was[1:]
            and not errors and not window.checked(), errors)
    window.editors['remove_unit'].click()
    built = ws.build()[0]
    t.check('a unit of the game is deleted, the others stay as they were',
            built.get_units(1) == was[1:]
            and len(window.editors['map_view'].units) == len(was) - 1
            and not window.checked(), errors)
    window.restore_row()
    t.check('and restoring brings it back',
            not page.modified(1) and ws.status()['modified'] == before)


def battle_units_page(window, ws, page, errors):
    """The list of every unit: the same units as the Battles page."""
    errors.clear()
    before = ws.status()['modified']
    units = window.tables['battle_units']
    ids = units.ids()
    t.check('every unit of every battle is listed, in order',
            len(ids) == sum(page.shipped_units.values())
            and ids == sorted(ids) and 100 in ids)
    window.show_table('battle_units', 100)
    window.editors['edit_unit'].click()
    form = window.editors['unit_form']
    form.widgets['level'].setValue(77)
    form.accept()
    t.check('a unit edited in the list changes its battle',
            page.state(1)['units'][0]['level'] == '77'
            and units.modified(100) and not units.modified(101)
            and not errors, errors)
    window.show_table('shipped', 1)
    t.check('and the Battles page sees it',
            page.unit != 0 or page.state(1)['units'][0]['level'] == '77')
    while window.undo.canUndo():
        window.undo.undo()
    t.check('undo gives the extracted files again',
            ws.status()['modified'] == before and not units.modified(100))


def shipped_page(qt, window, ws, errors):
    """The shipped battles, stored in units.tsv and encounters.tsv."""
    errors.clear()                  # an earlier page leaves its refusals
    window.load(ws.path)
    window.show_table('shipped', 30)
    page = window.tables['shipped']
    before = ws.status()['modified']
    start = page.state(30)
    t.check('the shipped battles are listed, and looking edits nothing',
            window.list.count() == len(page.ids()) > 400
            and 'map_view' in window.editors and not page.modified(30))
    t.check('it says which units the opening scene places itself',
            page.scene_units(30) == list(range(9)) and not page.scene_maps(30)
            and '1, 2, 3' in window.editors['scene_warning'].text(),
            (page.scene_units(30), page.scene_maps(30)))
    window.show_table('shipped', 46)
    t.check('and which map a scene loads in place of the record\'s',
            page.scene_maps(46) == [55]
            and '55' in window.editors['scene_warning'].text(),
            page.scene_maps(46))
    window.show_table('shipped', 30)
    window.show_table('jobs', 2)        # its form, and the map's box, go
    qt.sendPostedEvents(None, QEvent.DeferredDelete)
    window.show_table('shipped', 30)
    t.check('a battle opens again after another page', 'map_view'
            in window.editors and window.current == 30)

    missions = window.tables['missions']
    window.show_table('missions', 3)
    labels = window.list.currentItem().text(), window.list.currentItem().toolTip()
    t.check('a mission wears the mark of its type',
            app.MISSION_MARKS[3] in labels[0] and labels[1], labels)
    window.editors['battle'].click()
    t.check('and leads to its battle', window.table is page
            and window.current == page.battle_of(
                int(missions.get(3, 'encounter_entry'))), window.current)
    dispatch = next(i for i in missions.ids()
                    if i and missions.get(i, 'type') == '0')
    window.show_table('missions', dispatch)
    t.check('a dispatch has no battle to open',
            'battle' not in window.editors
            and app.MISSION_MARKS[0] in window.list.currentItem().text())

    window.show_table('shipped', 30)
    view = window.editors['map_view']
    drawn = [u for u in view.units if u.get('picture')]
    n, u, tile = view.standing()[-1]        # the front one hides under none
    body = view.spot(*tile).toPoint()
    body.setY(body.y() - 12)
    t.check('units are drawn as their sprites, and a click on one is on it',
            len(drawn) == len(start['units']) and view.unit_at(body) == tile,
            (len(drawn), len(start['units']), view.unit_at(body), tile))
    window.editors['level'].setValue(42)
    taken = {(int(u['x']), int(u['y'])) for u in start['units']}
    view = window.editors['map_view']
    free = next((x, y) for y in range(16) for x in range(16)
                if view.playable(x, y) and (x, y) not in taken)
    view.clicked.emit(*free)
    window.editors['add_unit'].click()
    window.editors['unit_form'].accept()
    built = ws.build()[0]
    units = built.get_units(30)
    t.check('a unit moved, raised and copied is what the build writes',
            not errors and len(units) == len(start['units']) + 1
            and units[0][3] == 42 and tuple(units[0][5:7]) == free
            and not window.checked(), errors)
    window.editors['edit_tiles'].setChecked(True)
    window.editors['map_view'].clicked.emit(*start['deploy'][0])
    t.check('a start tile is taken away',
            len(page.state(30)['deploy']) == len(start['deploy']) - 1
            and 'battles/encounters.tsv' in ws.status()['modified']
            and not window.checked())
    window.editors['remove_unit'].click()
    t.check('the added unit is deleted',
            len(page.state(30)['units']) == len(start['units']))
    window.restore_row()
    t.check('restoring gives the extracted files again',
            not page.modified(30) and ws.status()['modified'] == before)
    while window.undo.canUndo():
        window.undo.undo()
    t.check('and so does undo', ws.status()['modified'] == before)

    edit_and_delete(window, ws, page, errors)
    battle_units_page(window, ws, page, errors)

    window.show_table('maps', page.state(30)['map'])
    window.editors['battles'].setCurrentIndex(
        window.editors['battles'].findData(30))
    window.editors['open_battle'].click()
    t.check('a map leads to the battles on it',
            window.table is page and window.current == 30)
    window.show_table('maps', 31)
    box = window.editors['scenes_here']
    box.setCurrentIndex(box.findData('game_scenes 25:0'))
    window.editors['open_scene'].click()
    t.check('and to the scenes played on it',
            window.table.name == 'game_scenes' and window.current == '25:0',
            window.current)
    maps = window.tables['maps']
    window.show_table('maps', 1)
    sizes = []
    for name in ('ground', 'props', 'tiles', 'terrain'):
        box = window.editors['view']
        box.setCurrentIndex(box.findData(name))
        box.activated.emit(box.currentIndex())
        sizes.append(window.editors['map_view'].width())
    was = maps.get(1, 'sky')
    box = window.editors['sky_night']
    box.setCurrentIndex(3)
    box.activated.emit(3)
    night = [int(v) for v in was.split()][0]
    built = ws.build()[0]
    t.check('a chosen sky is stored and built, and only its byte changes',
            maps.get(1, 'sky') == '%d 3' % night and maps.changed(1, 'sky')
            and maps.modified(1) and not window.checked()
            and bytes(built.buf[0x569104 + 0x54:0x569104 + 0x56])
            == bytes((night, 3)), errors)
    window.restore_row()
    t.check('and restoring gives the extracted file again',
            maps.get(1, 'sky') == was and not maps.modified(1))
    t.check('a map shows its layers and its tiles',
            maps.view == 'terrain' and all(sizes)
            and not any(x.startswith('maps') for x in ws.status()['modified']),
            sizes)


def tiles_page(qt, window, ws, errors):
    """The Map tiles page, and new maps from a set of tiles."""
    from ffta.field import mapdata, picmap, tilesets, tmx
    from ffta.ui import tilesetpage
    window.load(ws.path)
    window.show_table('tilesets', 1)
    page, maps = window.tables['tilesets'], window.tables['maps']
    shipped = len(page.shipped())
    t.check('the sets of the game cover every map once',
            sorted(m for i in page.ids() for m in page.used_by(i))
            == list(range(1, 163)) and not any(ws.status().values()))
    window.show_table('maps', 30)
    window.new_button.click()
    window.dialog.pick('tiles')
    box = maps.new_widgets['new_tileset']
    number = next(i for i in page.ids() if 30 in page.used_by(i))
    box.setCurrentIndex(box.findData(number))
    window.dialog.accept()
    i = window.current
    made = mapdata.read_dir(maps.folder(i))
    was = mapdata.read_map(ws.rom, 30)
    t.check('an empty map takes the tiles of the chosen set',
            maps.is_new(i) and made['tiles'] == was['tiles']
            and made['palette'] == was['palette']
            and not any(made['layers']) and any(made['terrain']))
    maps.remove(i)

    # a picture of two tiles, one of them two colours
    sheet = os.path.join(t.work(HERE), 'sheet.png')
    image = QImage(16, 8, QImage.Format_RGB32)
    for y in range(8):
        for x in range(16):
            image.setPixel(x, y, 0xFF0000F8 if x < 8 or y < 4 else 0xFFF80000)
    image.save(sheet)
    ask = tilesetpage.QFileDialog.getOpenFileName
    tilesetpage.QFileDialog.getOpenFileName = lambda *a: (sheet, '')
    window.show_table('tilesets', 1)
    new(window)
    tilesetpage.QFileDialog.getOpenFileName = ask
    added = window.current
    t.check('a picture becomes a set with its own id',
            added == shipped + 1 and 'tiles_view' in window.editors
            and ws.status()['added'] == ['tilesets/t01.png']
            and not ws.status()['unknown'])
    window.editors['tiles_new_map'].click()
    i = window.current
    folder = maps.folder(i)
    path, _ = maps.export_tiled(i)
    text = open(path, encoding='utf-8').read()
    t.check('its map offers the picture in Tiled',
            window.table is maps and 'name="sheet"' in text)
    first = 1 + tmx.BANKS * tmx.RAW
    head, _, rest = text.partition('<data encoding="csv">\n')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(head + '<data encoding="csv">\n'
                + rest.replace('0,0', '%d,%d' % (first, first + 1), 1))
    painted, recoloured, _ = maps.import_tiled(i, path)
    words = struct.unpack('<8192H', mapdata.read_dir(folder)['layers'])
    t.check('what is painted with it comes back in its own tiles',
            (painted, recoloured) == (0, 0)
            and [w & 0x3FF for w in words if w] == [32, 33],
            (painted, recoloured, [w for w in words if w]))
    maps.remove(i)
    page.remove(added)
    t.check('removing them leaves the workspace as extracted',
            not any(ws.status().values()), ws.status())
    wide = os.path.join(t.work(HERE), 'wide.png')
    QImage(264, 8, QImage.Format_RGB32).save(wide)
    try:
        page.add_picture(wide)
        said = ''
    except ValueError as e:
        said = str(e)
    t.check('a picture too wide for a set is refused', '264x8' in said, said)


def maps_page(qt, window, ws, errors):
    """The Maps page, which writes folders under maps/."""
    window.load(ws.path)
    window.show_table('maps', 1)
    page = window.tables['maps']
    t.check('every map is listed and nothing is edited by looking',
            window.list.count() == 162 and not any(ws.status().values())
            and 'map_view' in window.editors)
    was = page.get(1, 'cell 5 5')
    window.editors['brush_height'].setValue(9)
    window.editors['brush_flag_2'].setChecked(True)
    page.paint_cell(window, 5, 5, False)
    t.check('a painted tile is stored and marked',
            page.get(1, 'cell 5 5') == '9/2'
            and ws.status()['modified'] == ['maps/001/terrain.tsv']
            and '\u25cf' in window.list.currentItem().text())
    page.paint_cell(window, 5, 5, True)
    page.paint_cell(window, 6, 5, False)
    t.check('a picked tile paints another', page.get(1, 'cell 6 5') == '9/2')
    window.commit('cell 7 5', '32/0')
    t.check('a height the game cannot hold is refused',
            page.check('cell 7 5', '31/0') == '31/0'
            and page.get(1, 'cell 7 5') == page.original[1]['cell 7 5'])
    while window.undo.canUndo():
        window.undo.undo()
    t.check('undo gives the extracted files again',
            not any(ws.status().values()) and page.get(1, 'cell 5 5') == was)

    from ffta.ui import mapspage
    opened, ask = [], mapspage.QFileDialog.getOpenFileName
    desk = mapspage.QDesktopServices
    mapspage.QDesktopServices = type('Desk', (), {
        'openUrl': staticmethod(lambda url: opened.append(url.toLocalFile()))})
    mapspage.QFileDialog.getOpenFileName = lambda *a: (a[2], '')
    window.editors['map_tmx_export'].click()
    path = page.tiled_path(1)
    t.check('a map is exported for Tiled and opened',
            os.path.isfile(path) and len(opened) == 1
            and not any(ws.status().values()))
    window.editors['map_tmx_import'].click()
    t.check('and read back unchanged, the old folder kept',
            not any(ws.status().values())
            and os.path.isfile(ws.at('build/removed/before-import-001/map.json')))
    with open(path) as f:
        text = f.read()
    head, rows = text.split('<data encoding="csv">\n', 1)
    cells = rows.split(',', 4096)
    cells[0] = next(c for c in cells if c.strip() not in ('0', '1'))
    with open(path, 'w') as f:          # another picture in the first cell
        f.write(head + '<data encoding="csv">\n' + ','.join(cells))
    window.editors['map_tmx_import'].click()
    t.check('an edit in Tiled reaches the folder',
            ws.status()['modified'] == ['maps/001/layer1.tsv'],
            ws.status()['modified'])
    window.editors['map_tmx_export'].click()
    t.check('exporting again sets the earlier one aside',
            os.path.isfile(ws.at('build/removed/tiled-001/map.tmx')))
    shutil.copy(ws.was('maps/001/layer1.tsv'), ws.at('maps/001/layer1.tsv'))
    mapspage.QDesktopServices = desk
    mapspage.QFileDialog.getOpenFileName = ask

    window.show_table('maps', 1)
    window.duplicate_button.click()
    t.check('a copy is the next map id, in the list of added ones',
            window.current == 163 and window.yours and window.list.count() == 1
            and 'maps/new01/terrain.tsv' in ws.status()['added'])
    picture = os.path.join(ws.path, '.ffta', 'ground.png')
    ground = QImage(512, 512, QImage.Format_RGB32)
    ground.fill(0xFF208040)
    ground.save(picture)
    window.show_table('maps', page.from_picture(picture, (3, 3, 9, 9)))
    grid = page.grid(164)
    t.check('a picture becomes a map with tiles to stand on',
            window.current == 164 and grid[3][3] == (2, 0)
            and grid[10][10] == (0, 0) and 'map_view' in window.editors)
    t.check('and both build', not window.checked())
    window.tabs.setCurrentIndex(0)
    t.check('the game\'s maps and ours are two lists',
            window.list.count() == 162 and window.tabs.tabText(1)[-3:] == '(2)',
            window.tabs.tabText(1))
    window.show_table('maps', 164)
    quests = window.tables['quests']
    t.check('the added maps have terrain for new missions',
            quests.game.terrain(164)[9][9] == (2, 0))
    window.editors['map_remove'].click()
    window.editors['map_remove'].click()
    t.check('removed maps are set aside, not deleted',
            not window.list.count() and len(page.ids()) == 162
            and not any(ws.status().values())
            and os.path.isfile(ws.at('build/removed/new01/map.json')))


def media_page(qt, window, ws, errors):
    """The pages of art and music files, which replace files."""
    window.load(ws.path)
    window.show_table('screens')
    page = window.tables['screens']
    screen = next(i for i in page.ids() if i.startswith('screens/title/'))
    window.show_table('screens', screen)
    songs, units, world = (window.tables[n]
                           for n in ('songs', 'sprites', 'worldart'))
    t.check('each kind has its own page and nothing is edited by looking',
            window.current == screen and 'music/00.mid' in songs.files
            and 'sprites/000' in units.files and 'sprites/000' not in page.files
            and 'screens/worldmap/background.png' in world.files
            and window.tables['spells'].files
            and not any(ws.status().values()))

    def other(name, change):
        picture = QImage(ws.find(screen))
        change(picture)
        path = os.path.join(ws.path, '.ffta', name)
        picture.save(path, 'PNG')
        return path
    small = other('small.png', lambda p: p.swap(p.copy(0, 0, 8, 8)))
    page.replace(window, screen, small)
    t.check('a picture of another size is refused',
            not any(ws.status().values()))
    page.replace(window, screen, other(
        'edited.png', lambda p: p.setPixel(0, 0, p.pixelIndex(100, 60))))
    t.check('a picture is put in its place and marked',
            ws.status()['modified'] == [screen]
            and '\u25cf' in window.list.currentItem().text())
    window.show_table('songs', 'music/00.mid')
    songs.replace(window, 'music/00.mid', ws.find('music/02.mid'))
    t.check('so is a song', 'music/00.mid' in ws.status()['modified'])
    t.check('and they build', not window.checked())
    window.restore_row()
    t.check('the song goes back to the original',
            ws.status()['modified'] == [screen])
    while window.undo.canUndo():
        window.undo.undo()
    t.check('undo gives the extracted files again',
            not any(ws.status().values()))


def sheet_pictures(qt, window, ws, errors):
    """What the window draws of a set comes from its sheet.png."""
    window.load(ws.path)
    ws = window.ws
    page = window.tables['sprites']
    t.check('a set the game has is replaced as its sheet only',
            page.files['sprites/000'] == ['sprites/000/sheet.png']
            and window.tables['sprites'].ids()[-1] not in ('sprites/112',))
    ws.export('sprites/000/sheet.png')
    sheet = ws.at('sprites/000/sheet.png')
    with open(sheet, 'rb') as f:
        was = f.read()

    def pixels(picture):
        return [bytes(f.constBits()) for f, _ in picture.frames]
    before = window.looks.standing(0, 0)
    enemy = window.looks.standing(0, 1)
    edited = QImage(sheet)
    for x in range(edited.width()):
        for y in range(edited.height()):
            if edited.pixelIndex(x, y):
                edited.setPixel(x, y, edited.pixelIndex(x, y) % 15 + 1)
    edited.save(sheet, 'PNG')
    after = window.looks.standing(0, 0)
    t.check('an edited sheet shows, in the palette asked for',
            pixels(after) != pixels(before)
            and pixels(after) != pixels(window.looks.standing(0, 1)))
    own = QImage(sheet).convertToFormat(QImage.Format_ARGB32)
    for x in range(own.width()):
        for y in range(own.height()):
            if own.pixel(x, y) >> 24:
                own.setPixel(x, y, 0xFFFF00FF)
    own.save(sheet, 'PNG')
    mine = window.looks.standing(0, 0)
    t.check('a sheet with colours of its own shows in those',
            mine and pixels(mine) == pixels(window.looks.standing(0, 1))
            and any(f.pixel(x, y) == 0xFFFF00FF for f, _ in mine.frames
                    for x in range(f.width()) for y in range(f.height())))
    with open(sheet, 'wb') as f:
        f.write(was)
    t.check('put back, it is as before',
            pixels(window.looks.standing(0, 0)) == pixels(before)
            and pixels(window.looks.standing(0, 1)) == pixels(enemy))


def new_sprites(qt, window, ws, errors):
    """A sprite set added as a copy: replaced, built, packed, removed."""
    window.load(ws.path)
    ws = window.ws              # its mod.json is read when it opens
    errors.clear()
    window.show_table('sprites', 'sprites/000')
    page = window.table
    window.duplicate_button.click()
    made = 'sprites/112'
    t.check('Duplicate makes a new set in a free place',
            not errors and window.current == made and window.yours
            and window.list.count() == 1 and not page.modified(made)
            and ws.mod['campaign']['sprites'][0]['donor'] == 0,
            (errors, window.current))
    names = os.listdir(ws.at(made))
    t.check('its single pictures are cut out of the sheet',
            'frames.tsv' in names and 'sheet.png' not in names
            and len(page.files[made]) > 10
            and window.looks.standing(112, 0) is not None, len(names))
    rel = page.files[made][0]
    picture = QImage(ws.at(rel))
    picture.setPixel(0, 0, (picture.pixelIndex(0, 0) + 1) % 16)
    path = os.path.join(ws.path, '.ffta', 'set.png')
    picture.save(path, 'PNG')
    page.replace(window, rel, path)
    t.check('its pictures are replaced like any', page.modified(made))
    found = window.checked()
    t.check('and it builds, not as an edit of a set the game has',
            not found and '112' not in ws.project(t.work(HERE, 'temp'))[0].get(
                'sprite_edits', {}),
            found)
    out = ws.at('build/added.fftamod')
    modfile.save(ws, out)
    other = t.work(HERE, 'mod')
    if os.path.exists(other):
        shutil.rmtree(other)
    workspace.open_mod(out, other, t.ROM)
    again = workspace.Workspace(other)
    t.check('a .fftamod takes it along', again.mod['campaign']['sprites']
            == ws.mod['campaign']['sprites']
            and os.path.isfile(again.at(rel)))
    window.editors['remove'].click()
    t.check('removed, the folder is set aside and nothing is left',
            not errors and made not in page.ids()
            and 'campaign' not in ws.mod and not any(ws.status().values()),
            (errors, ws.status()))


def new_units(qt, window, ws, errors):
    """Special units past the shipped table: added, edited, built, removed."""
    window.load(ws.path)
    path = ws.at(data.FILES['specials'])
    dumped = ws.files.data(data.FILES['specials'])
    window.show_table('specials', 15)
    table = window.table
    t.check('special units have a button to add',
            window.new_button.isEnabled() and not window.yours)
    new(window)
    t.check('the new unit is a copy of the one selected', window.current == 95
            and all(table.get(95, c) == table.get(15, c)
                    for c in table.fields)
            and '\u25cf' in window.list.currentItem().text())
    box = window.editors['name_id']
    other = next(k for k in (31, 30) if str(k) != table.get(95, 'name_id'))
    box.setCurrentIndex(box.findData(other))
    box.activated.emit(box.currentIndex())
    t.check('its name follows the one picked',
            table.get(95, 'name') == table.text_of['name_id'][other]
            and table.get(95, 'name') in window.list.currentItem().text())
    window.commit('portrait', '57')
    b = ws.build()[0]
    t.check('the build grows the table', b.special_end == 96)
    new(window)
    window.show_table('specials', 95)
    t.check('only the last added unit can be removed',
            not window.editors['remove'].isEnabled())
    window.show_table('specials', 96)
    with open(ws.at('new_battles.json'), 'w', encoding='utf-8') as f:
        f.write('{"battles": [{"units": [{"copy": [32, 1], "id": 96}]}]}')
    errors.clear()
    window.editors['remove'].click()
    t.check('a unit a battle names is not removed',
            errors and 96 in table.ids(), errors)
    os.remove(ws.at('new_battles.json'))
    window.load(ws.path)
    window.show_table('specials', 96)
    errors.clear()
    window.editors['remove'].click()
    table = window.table
    t.check('else it is', not errors and 96 not in table.ids()
            and window.current == 95)
    window.undo.undo()
    t.check('and undo brings it back', 96 in table.ids())
    window.undo.redo()
    window.editors['remove'].click()
    with open(path, 'rb') as f:
        t.check('with none added the file is the extracted one',
                f.read() == dumped and not any(ws.status().values()))


def more_records(qt, window, ws, errors):
    """Jobs, abilities and items past the game's: added, named, built,
    removed."""
    for name, shown, first, field in (('jobs', 44, 116, 'move'),
                                      ('abilities', 23, 347, 'power'),
                                      ('items', 5, 1000, 'attack')):
        window.load(ws.path)
        path = ws.at(data.FILES[name])
        dumped = ws.files.data(data.FILES[name])
        window.show_table(name, shown)
        new(window)
        table = window.table
        box = window.editors['name_id']
        other = 1 if table.get(first, 'name_id') != '1' else 2
        box.setCurrentIndex(box.findData(other))
        box.activated.emit(box.currentIndex())
        window.commit(field, '7')
        t.check('%s: a new record copies the one selected' % name,
                not errors and window.current == first
                and table.get(first, 'copy') == str(shown)
                and table.get(first, 'name') == table.text_of['name_id'][other],
                errors)
        ws.build()
        t.check('%s: it builds' % name, ws.status()['modified']
                == [data.FILES[name]], ws.status())
        window.editors['remove'].click()
        with open(path, 'rb') as f:
            t.check('%s: removed, the file is the extracted one' % name,
                    not errors and f.read() == dumped, errors)
        errors.clear()
    window.load(ws.path)
    window.show_table('items', 5)
    new(window)
    window.show_table('missions', 1)
    window.commit('reward_item1', '1000')
    window.show_table('items', 1000)
    errors.clear()
    window.editors['remove'].click()
    t.check('an item a mission gives is not removed',
            errors and 1000 in window.table.ids(), errors)
    ws.build()
    window.undo.undo()
    window.undo.undo()
    errors.clear()


def learn_page(qt, window, ws, errors):
    """The Learn lists page, which writes learn.tsv."""
    window.load(ws.path)
    window.show_table('abilities', 23)
    new(window)
    added = window.current
    window.show_table('learn')
    page = window.tables['learn']
    path, dumped = ws.at('learn.tsv'), ws.files.data('learn.tsv')

    def changed():
        return [i for i in page.ids() if page.modified(i)]

    def pick(name, value):
        box = window.editors[name]
        box.setCurrentIndex(box.findData(value))
        box.activated.emit(box.currentIndex())

    t.check('every entry is listed, under its race; no new, no copy',
            len(page.ids()) == 700 and window.list.count() == 724
            and not window.new_button.isEnabled()
            and not window.duplicate_button.isEnabled())
    window.show_table('learn', '1 103')
    t.check('a free place is shown as one',
            page.label('1 103').endswith(page.tr_('learn_free'))
            and window.current == '1 103')
    pick('type', 1)
    pick('ref', added)
    source = window.tables['abilities'].source_of(added)
    t.check('an added ability is chosen, with its name and AP',
            not errors and added == 347
            and page.get('1 103', 'ref') == '347'
            and page.get('1 103', 'name_id')
            == window.tables['abilities'].get(source, 'name_id')
            and page.get('1 103', 'ap')
            == window.tables['abilities'].get(source, 'ap')
            and changed() == ['1 103'], errors)
    window.commit('ap', '250')
    with open(path, encoding='utf-8', newline='') as f:
        line = [x for x in f.read().split('\n') if x.startswith('1\t103\t')]
    t.check('the file has the entry',
            len(line) == 1 and line[0].split('\t')[5:] == ['347', '1', '250'],
            line)
    for value in ('255', '2560', '-10', 'x'):
        window.commit('ap', value)
    window.show_table('learn', '1 52')
    window.commit('text_id', '65536')
    t.check('what the build would refuse is refused',
            page.get('1 103', 'ap') == '250' and not page.modified('1 52'))
    builder = ws.build()[0]
    out, rom = builder.result(), ws.rom
    wrong, ours = [], None
    for race, (address, count) in enumerate(learn._lists(rom)):
        for n in range(count):
            at = address - 0x08000000 + 8 * n
            if (race, n) == (1, 103):
                ours = struct.unpack('<HHHBB', out[at:at + 8])
            elif out[at:at + 8] != rom[at:at + 8]:
                wrong.append((race, n))
    t.check('the build puts the 8 bytes there and changes no other entry',
            not wrong and learn._lists(out) == learn._lists(rom)
            and ours == (int(page.get('1 103', 'name_id')),
                         int(page.get('1 103', 'text_id')), 347, 1, 25),
            (ours, wrong[:5]))
    window.show_table('abilities', added)
    window.editors['remove'].click()
    t.check('an ability a list names is not removed',
            errors and added in window.table.ids(), errors)
    errors.clear()
    window.undo.undo()          # the AP
    window.undo.undo()          # what is learned, as one step
    t.check('one undo takes back the ability and what came with it',
            page.get('1 103', 'ref') == '0'
            and page.get('1 103', 'name_id') == '491')
    window.undo.undo()
    with open(path, 'rb') as f:
        t.check('undone, the file is the extracted one', f.read() == dumped
                and not changed())
    pick('type', 3)
    pick('ref', 6)
    window.show_table('learn', '1 103')
    t.check('a support is picked by name',
            page.get('1 103', 'type') == '3' and page.get('1 103', 'ref') == '6'
            and window.editors['ref'].currentText() == 'Monkey Grip')
    window.restore_row()
    with open(path, 'rb') as f:
        t.check('"back to the original" takes it back', f.read() == dumped)
    with open(path, 'wb') as f:
        f.write(dumped.replace(b'1\t9\tMonkey Grip\t237\t163\t6\t3\t300',
                               b'1\t9\tMonkey Grip\t237\t163\t6\t3\t400'))
    t.check('a file changed outside is read again',
            page.reload_if_changed() and changed() == ['1 9']
            and page.get('1 9', 'ap') == '400')
    os.remove(path)
    window.undo.clear()
    window.load(ws.path)
    window.show_table('abilities', added)
    window.editors['remove'].click()
    t.check('and nothing is left edited',
            not errors and not any(ws.status().values()),
            errors or ws.status())


def job_pictures(qt, window, ws, errors):
    """The pictures above a job's fields, and the list by race."""
    window.load(ws.path)
    window.show_table('jobs', 6)
    table, faces = window.tables['jobs'], window.tables['portraits']
    found = window.looks.pictures(table, 6, faces.path)
    kinds = [(group, side) for group, side, _, _ in found]
    t.check('a job shows its portrait, sprites and menu picture',
            kinds == [('portrait', 'player'), ('portrait', 'enemy'),
                      ('battle_sprite', 'player'), ('battle_sprite', 'enemy'),
                      ('menu_sprite', 'player')], kinds)
    t.check('the enemy has its own colours',
            found[0][2] != found[1][2] and found[2][2] != found[3][2])
    window.editors['edit_portrait'].click()
    t.check('its button opens the portrait',
            window.table.name == 'portraits'
            and window.current == int(table.get(6, 'portrait'), 0))
    window.show_table('jobs', 49)
    kinds = [group for group, _, _, _
             in window.looks.pictures(table, 49, faces.path)]
    t.check('a monster has no menu picture',
            'battle_sprite' in kinds and 'menu_sprite' not in kinds, kinds)
    window.show_table('jobs', 97)
    units = [k for k in window.editors if k.startswith('unit')]
    t.check('a job without a look shows its special units',
            not window.looks.pictures(table, 97, faces.path)
            and units == ['unit28', 'unit71'], units)
    window.editors['unit28'].click()
    t.check('a unit there opens it',
            window.table.name == 'specials' and window.current == 28)
    window.show_table('jobs', 73)
    t.check('a job nobody is of has no picture',
            not window.looks.pictures(table, 73, faces.path)
            and not any(k.startswith('unit') for k in window.editors))
    window.show_table('jobs', 45)
    window.grouping.setChecked(True)
    rows = [window.list.item(r) for r in range(window.list.count())]
    races = [window.race_of(x.data(Qt.UserRole)) for x in rows
             if x.data(Qt.UserRole) is not None]
    t.check('jobs group by race and the shown one stays',
            races == sorted(races) and len(rows) > len(races)
            and window.current == 45
            and window.list.currentItem().data(Qt.UserRole) == 45)
    window.search.setText('nu mou')
    seen = [x.text() for x in rows if not x.isHidden()]
    t.check('a heading with nothing under it is hidden',
            seen and seen[0] == 'Nu Mou'
            and all('(Nu Mou)' in x for x in seen[1:]), seen[:3])
    window.search.clear()
    window.grouping.setChecked(False)


def basics(qt, window, ws, errors):
    """Records, dialogue and portraits."""
    for name in data.FILES:
        window.show_table(name)
        t.check('%s: list and form' % name,
                window.list.count() >= len(window.tables[name].ids()) > 9
                and window.editors)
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
    shown = window.animations.preview(number, window.tr_)
    kinds = [type(w) for w in shown.children() if isinstance(w, QWidget)
             and not w.isHidden()]
    t.check('under the values only a play button and a sound box',
            isinstance(shown, SpellView) and shown.button.isEnabled()
            and kinds == [QPushButton, QCheckBox], str(kinds))
    still = next(i for i in window.animations.abilities if i not in PLAYABLE)
    t.check('an effect that cannot be played has them dead',
            not window.animations.preview(still, window.tr_)
            .button.isEnabled())
    window.show_table('jobs', 2)
    t.check('nothing is edited by looking', not any(ws.status().values()))

    path = ws.at(data.FILES['jobs'])
    dumped = ws.files.data(data.FILES['jobs'])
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
    window.copy_problems()
    t.check('the problems can be copied',
            QApplication.clipboard().text().split('\n')
            == [x.text() for x in rows], QApplication.clipboard().text())
    window.show_table('items')
    if row:
        window.go_to(row)
    t.check('a build error leads to its record', row
            and window.table.name == 'jobs' and window.current == 4, error)

    # dialogue
    shutil.copyfile(window.tables['jobs'].original_path, path)
    for name in data.FILES:
        window.tables[name].load()
    dumped = ws.files.data('dialogue.txt')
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
    t.check('portraits in the list are shown at their own size',
            88 <= window.list.iconSize().height() < 2 * 88,
            window.list.iconSize())
    mine = t.work(HERE, 'mine.png')
    same = next(i for i in art.ids() if i != 8
                and art.get(i) != art.get(8) and not art.refusal(8, art.path(i)))
    shutil.copyfile(art.path(same), mine)
    bad = t.work(HERE, 'bad.png')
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


def toolbar(qt, window, ws, errors):
    """The words and the toolbar's slow actions."""
    missing = [k for k, v in i18n.WORDS.items() if len(v) != 2 or not all(v)]
    t.check('every word is in both languages', not missing, missing)
    window.set_language('en')
    t.check('the window switches language',
            window.actions_['check'].text() == 'Check')
    window.set_language('vi')
    t.check('and back', window.actions_['check'].text() == 'Kiểm tra')

    # the toolbar's slow actions, with the dialogs answered here
    window.load(ws.path)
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
    mod = t.work(HERE, 'mod.fftamod')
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
    shot = t.work(HERE, 'jobs.png')
    window.grab().save(shot)
    t.check('a picture of the window', os.path.getsize(shot) > 5000, shot)


def mouse_wheel(qt, window, ws, errors):
    """The wheel over a drop-down or a number box changes nothing: it scrolls
    the page around it."""
    from PySide6.QtCore import QPoint, QPointF
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import (QAbstractSpinBox, QScrollArea, QSpinBox,
                                   QVBoxLayout)
    from shiboken6 import isValid
    path = ws.at('new_battles.json')
    if os.path.exists(path):
        os.remove(path)
    window.load(ws.path)
    window.setAttribute(Qt.WA_DontShowOnScreen)
    window.resize(1100, 600)
    window.show()

    def boxes():
        return [w for w in window.findChildren(QWidget)
                if isinstance(w, (QComboBox, QAbstractSpinBox))
                and w.isVisible() and w.isEnabled()]

    def areas(box):
        """The scroll areas around a box, the nearest first."""
        found, w = [], box.parentWidget()
        while w:
            if isinstance(w, QScrollArea):
                found.append(w)
            w = w.parentWidget()
        return found

    def reveal(box):
        for area in areas(box):
            area.ensureWidgetVisible(box, 0, 0)
            qt.processEvents()

    def value(box):
        return box.value() if isinstance(box, QSpinBox) else box.currentIndex()

    def state():
        text = None
        if os.path.exists(path):
            with open(path, 'rb') as f:
                text = f.read()
        return text, ws.status(), window.undo.index()

    def turn(box, delta, top=window):
        """As the mouse does it, so that Qt gives focus where it would; False
        if the pointer would not be over the box."""
        # near the left end: a wide box can reach past its page
        at = box.mapTo(top, QPoint(12, box.height() // 2))
        under = top.childAt(at)
        QTest.wheelEvent(top.windowHandle(), QPointF(at), QPoint(0, delta))
        qt.processEvents()
        return under is not None and (under is box or box.isAncestorOf(under))

    def turned(label):
        """Every box in sight, turned both ways, held and not."""
        wrong, numbers, lists = [], 0, 0
        for n in range(len(boxes())):
            for held in (False, True):
                for delta in (120, -120):
                    box = boxes()[n]
                    reveal(box)
                    if held:
                        box.setFocus()
                    elif window.focusWidget():
                        window.focusWidget().clearFocus()
                    focus, before = window.focusWidget(), (value(box), state())
                    under = turn(box, delta)
                    if (boxes()[n] is not box or not under
                            or (value(box), state()) != before
                            or window.focusWidget() is not focus
                            or box.focusPolicy() != Qt.StrongFocus):
                        wrong.append((n, type(box).__name__, held, delta))
                        break
                if wrong:
                    break
            if wrong:
                break
            numbers += isinstance(boxes()[n], QSpinBox)
            lists += isinstance(boxes()[n], QComboBox)
        t.check('%s: the wheel changes no box and takes no focus' % label,
                not wrong and lists, wrong or [lists, numbers])
        return numbers

    def scrolls(label):
        box = next(b for b in boxes() if areas(b))
        bars = [a.verticalScrollBar() for a in areas(box)]
        for bar in bars:
            bar.setValue(0)
        reveal(box)
        was = [bar.value() for bar in bars]
        room = any(bar.value() < bar.maximum() for bar in bars)
        under = turn(box, -120)
        # a box that takes the wheel changes, and the form is drawn again
        now = [bar.value() if isValid(bar) else -1 for bar in bars]
        t.check('%s: the wheel over a box scrolls its page' % label,
                under and room and sum(now) > sum(was),
                [under, room, was, now])

    window.show_table('missions')
    new(window, 'battles')
    qt.processEvents()
    scrolls('a new battle')
    t.check('which has number boxes too', turned('a new battle') > 0)
    window.show_table('jobs', 2)
    qt.processEvents()
    scrolls('a job')
    turned('a job')

    window.show_table('learn', '1 9')
    qt.processEvents()
    box = window.editors['name_id']
    view, index = box.view(), box.currentIndex()
    view.window().setAttribute(Qt.WA_DontShowOnScreen)
    box.showPopup()
    view.window().resize(view.window().width(), 300)     # shorter than the list
    qt.processEvents()
    bar = view.verticalScrollBar()
    was = bar.value()
    at = QPointF(view.viewport().rect().center())
    QApplication.sendEvent(view.viewport(), QWheelEvent(
        at, QPointF(view.viewport().mapToGlobal(at.toPoint())), QPoint(),
        QPoint(0, -120), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False))
    qt.processEvents()
    t.check('the opened list still scrolls',
            bar.value() != was and box.currentIndex() == index,
            [was, bar.value(), bar.maximum()])
    box.hidePopup()

    # a drop-down that is typed in: the wheel reaches the line inside it first
    area = QScrollArea(widgetResizable=True)
    body = QWidget()
    column = QVBoxLayout(body)
    picker = commands.Picker([(n, 'choice %d' % n) for n in range(9)], 4)
    column.addWidget(picker)
    for _ in range(30):
        column.addWidget(QWidget(minimumHeight=20))
    area.setWidget(body)
    area.setAttribute(Qt.WA_DontShowOnScreen)
    area.resize(400, 200)
    area.show()
    qt.processEvents()
    under = turn(picker, -120, area)
    t.check('nor does it change one that is typed in',
            under and picker.currentIndex() == 4
            and area.verticalScrollBar().value() > 0
            and picker.focusPolicy() == Qt.StrongFocus,
            [picker.currentIndex(), area.verticalScrollBar().value()])
    area.close()

    ui = os.path.dirname(app.__file__)
    kinds = (r'Q(?:FontComboBox|ComboBox|SpinBox|DoubleSpinBox|DateEdit'
             r'|TimeEdit|DateTimeEdit|Slider|Dial)\b')
    plain = re.compile(r'\b%s\s*\(|class \w+\([^)]*\b%s' % (kinds, kinds))
    found = []
    for name in sorted(os.listdir(ui)):
        if name.endswith('.py') and name != 'inputs.py':
            with open(os.path.join(ui, name), encoding='utf-8') as f:
                found += ['%s:%d' % (name, n) for n, line in enumerate(f, 1)
                          if plain.search(line)]
    t.check('every page makes its boxes from inputs.py', not found, found)
    if os.path.exists(path):
        os.remove(path)
    window.hide()
    window.load(ws.path)


# the parts, each able to run by itself
def dialogue_groups(qt, window, ws, errors):
    """The dialogue list, built a group at a time."""
    window.open_groups, window.line = set(), None
    window.show_table('dialogue', 'config 0:0')
    total = len(window.tables['dialogue'].ids())
    t.check('only the open group of dialogue is listed',
            window.list.count() < 50 < total, window.list.count())

    def click(key):
        window.list.itemClicked.emit(window.list.item(window.shown.index(key)))

    click(('story',))
    click(('story', 1))
    t.check('a heading opens its group', 'story 1:0' in window.shown)
    click(('story', 1))
    t.check('and closes it', 'story 1:0' not in window.shown)
    window.show_table('dialogue', 'story 3:2')
    t.check('going to a line opens its group', window.current == 'story 3:2'
            and window.list.currentItem().data(Qt.UserRole) == 'story 3:2')
    window.search.setText('kupo')
    found = [k for k in window.shown if isinstance(k, str)]
    t.check('a search lists what it finds, in any group',
            len(found) > 20 and window.current in found
            and all(k == window.current or 'kupo' in
                    window.table.searched(k).lower() for k in found),
            len(found))
    window.search.setText('')
    t.check('nothing is edited by looking', not any(ws.status().values()))


def new_lines(qt, window, ws, errors):
    """Lines of dialogue added, duplicated and taken away."""
    window.load(ws.path)
    errors.clear()
    window.show_table('dialogue', 'story 1:0')
    lines = window.tables['dialogue']
    total = len(lines.ids())
    new(window)
    first = window.current
    t.check('New adds a line to the bank of the one shown, under yours',
            not errors and first.startswith('story 1:') and window.yours
            and window.list.count() == 1 and len(lines.ids()) == total + 1,
            (errors, first))
    window.duplicate_button.click()
    second = window.current
    t.check('Duplicate copies it, numbered after it', second != first
            and lines.get(second) == lines.get(first)
            and window.list.count() == 2
            and window.editors['remove'].isEnabled(), (first, second))
    window.show_table('dialogue', first)
    t.check('only the last added line of a bank can be removed',
            not window.editors['remove'].isEnabled())
    window.show_table('dialogue', second)
    window.editors['remove'].click()
    t.check('and it goes', not errors and second not in lines.ids(), errors)
    ws.build()
    window.tabs.setCurrentIndex(0)
    t.check('the game\'s list does not show ours', first not in window.shown)
    window.undo.setIndex(0)
    t.check('undo takes the added lines away', len(lines.ids()) == total
            and not any(ws.status().values()), ws.status())


def game_scenes(qt, window, ws, errors):
    """The scenes the game ships with, read and edited."""
    window.show_table('game_scenes', '2:1')
    scenes = window.tables['game_scenes']
    t.check('the scripts of the game are listed', len(scenes.ids()) > 150,
            len(scenes.ids()))
    t.check('a scene shows its steps and its map',
            window.editors['steps'].rowCount() > 5 and 'map_view'
            in window.editors)
    line = window.editors['edit_line'].text()
    window.editors['edit_line'].click()
    qt.processEvents()
    t.check('a line leads to the dialogue page',
            window.table.name == 'dialogue' and window.current in line,
            (window.current, line))
    # a unit looks where the script last turned it
    looks = window.looks
    special = window.tables['specials'].ids()[0]
    faces = [looks.on_map(window.tables, 0, special, f) for f in range(4)]
    t.check('a unit faces four ways', all(faces)
            and faces[0] != faces[1] and faces[2] == looks.on_map(
                window.tables, 0, special, 6))
    t.check('and moves where it stands', len(faces[0].frames) > 1
            and faces[0].index(0) != faces[0].index(faces[0].frames[0][1]))
    t.check('nothing is edited by looking', not ws.status()['modified'],
            ws.status())
    edit_game_scene(qt, window, ws)


def forms_keep_lines(window, scenes):
    """Every command's form writes back the line it was opened with."""
    seen, differ = {}, []
    for key in scenes.ids():
        for n, line in enumerate(scenes.lines_of[key]):
            command = commands.split_line(line)[0]
            if command and (key == '2:1' or command not in seen):
                seen[command] = key
                context = Context(scenes, window, key, n, False)
                form = commands.CommandDialog(window, context, line,
                                              context.apply, '')
                if form.text() != line:
                    differ.append((key, line, form.text()))
                form.deleteLater()
    t.check('a form left alone gives its line back',
            len(seen) > 100 and not differ, (len(seen), differ[:3]))
    context = Context(scenes, window, '2:1', 0, True)
    bad = []
    for command in context.offered:
        line = 'message 0 2 128'
        form = commands.CommandDialog(window, context, line, context.apply, '')
        form.command.setCurrentIndex(form.command.findData(command))
        text = form.text()
        kinds = [k for _, k in commands.COMMANDS[command][3]]
        if command != commands.LABEL and 'label' not in kinds:
            try:
                scriptasm.loads(text, scenes.lens)
            except (scriptasm.AsmError, ValueError) as e:
                bad.append((text, str(e)))
        form.deleteLater()
    t.check('every command starts with a line that assembles', not bad,
            bad[:3])


def edit_game_scene(qt, window, ws):
    """Change, add, move and remove lines of a shipped scene, then undo."""
    window.show_table('game_scenes', '2:1')
    qt.processEvents()
    scenes = window.tables['game_scenes']
    said = window.tables['dialogue']
    forms_keep_lines(window, scenes)
    first = list(scenes.lines_of['2:1'])
    keys = len(said.ids())
    before = window.undo.index()
    shipped = ws.build()[0].result()

    def select(n):
        window.editors['steps'].selectRow(n)
        qt.processEvents()

    def lines():
        return scenes.lines_of['2:1']

    def press(name):
        window.editors[name].click()
        qt.processEvents()

    def open_form(n):
        window.editors['steps'].cellWidget(n, 1).click()
        qt.processEvents()
        return window.editors['dialog']

    def add_form():
        press('add_step')
        return window.editors['dialog']

    def choose(picker, value):
        picker.setCurrentIndex(picker.findData(value))
        qt.processEvents()

    def ok(form):
        form.accept()
        qt.processEvents()

    n = next(n for n, x in enumerate(first) if x.startswith('message '))
    form = open_form(n)
    words = first[n].split()
    speaker = form.widget(1)
    other = next(i for i in window.tables['specials'].ids()
                 if i > 2 and i != int(words[2]))
    choose(speaker, other)
    ok(form)
    t.check('the speaker is chosen in the form of a line',
            lines()[n] == 'message %s %d %s' % (words[1], other, words[3])
            and not said.changed(scenes.message('2:1', first[n])[0]),
            [lines()[n], form.error.text(), window.statusBar().currentMessage()])

    form = add_form()
    t.check('a new step offers a list of commands',
            form.command.count() == len(commands.COMMANDS))
    message = form.widget(0)
    message.add.click()
    qt.processEvents()
    t.check('making a line stores nothing before OK', len(lines()) == len(first)
            and len(said.ids()) == keys)
    ok(form)
    new = scenes.message('2:1', lines()[n + 1])[0]
    t.check('a line of dialogue is added', len(lines()) == len(first) + 1
            and len(said.ids()) == keys + 1 and said.has(new)
            and scenes.changed('2:1'), (lines()[n + 1], new))
    select(n + 1)
    press('step_up')
    t.check('a step moves', lines()[n].startswith('message ')
            and scenes.message('2:1', lines()[n])[0] == new, lines()[n])

    select(n)
    form = add_form()
    choose(form.command, 'wait')
    form.widget(0).setValue(45)
    ok(form)
    at = window.editors['steps'].currentRow()
    t.check('a command is chosen and filled in', lines()[at] == 'wait 45',
            lines()[at])
    edited = ws.build()[0].result()
    t.check('the edited scene builds', edited != shipped)
    press('step_drop')
    t.check('a step is removed', 'wait 45' not in lines())

    form = add_form()
    choose(form.command, 'walk_to')
    form.view.clicked.emit(3, 4)
    qt.processEvents()
    t.check('a click on the map of a form picks the tile',
            form.text().split()[2:4] == ['3', '4'], form.text())
    kept = list(lines())
    form.reject()
    qt.processEvents()
    t.check('cancel changes nothing', lines() == kept)

    form = add_form()
    choose(form.command, commands.LABEL)
    form.widget(0).setText('no good')
    ok(form)
    t.check('a line that does not assemble is refused',
            lines() == kept and form.isVisible() and form.error.text(),
            form.error.text())
    form.reject()
    qt.processEvents()

    window.undo.setIndex(before)
    qt.processEvents()
    t.check('undo gives the scene and its lines back', lines() == first
            and len(said.ids()) == keys
            and not ws.status()['modified'], ws.status())
    window.undo.setIndex(window.undo.count())
    qt.processEvents()
    t.check('redo makes them again', said.has(new) and scenes.changed('2:1'))
    window.show_table('game_scenes', '2:1')
    qt.processEvents()
    open_form(n).widget(0).edit.click()
    qt.processEvents()
    t.check('the form leads to the text of its line',
            window.table.name == 'dialogue' and window.current == new,
            window.current)
    window.show_table('game_scenes', '2:1')
    window.restore_row()
    qt.processEvents()
    t.check('“back to the original” restores the script', lines() == first
            and not scenes.changed('2:1'))
    window.undo.setIndex(before)
    qt.processEvents()


def rom_only(qt, window, ws, errors):
    """What the window shows of the game is from the ROM: a new workspace has
    none of its files, and looking at the pages puts none there."""
    before = workspace._files(ws.path)
    opened = window.load(ws.path)
    for name, table in window.tables.items():
        ids = list(table.ids())
        window.show_table(name)
        for i in ids[1:3] + ids[-1:]:
            window.show_table(name, i)
            qt.processEvents()
    t.check('every page opens in a workspace without the game\'s files',
            opened and not errors and list(before) == ['mod.json']
            and workspace._files(ws.path) == before,
            errors or list(workspace._files(ws.path))[:5])


def export_files(qt, window, ws, errors):
    """The button that puts files of the game there to be edited elsewhere."""
    window.load(ws.path)
    desk, shown = app.QDesktopServices.openUrl, []
    app.QDesktopServices.openUrl = lambda url: shown.append(url.toLocalFile())
    ask = app.QInputDialog.getItem
    try:
        window.show_table('songs', 'music/00.mid')
        window.editors['export_files'].click()
        finish(qt, window)
        window.show_table('maps', 5)
        window.editors['export_files'].click()
        finish(qt, window)
        app.QInputDialog.getItem = lambda *a: ('laws', True)
        window.actions_['export_files'].trigger()
        finish(qt, window)
    finally:
        app.QDesktopServices.openUrl, app.QInputDialog.getItem = desk, ask
    names = workspace._files(ws.path)
    t.check('a song, a map and a folder are exported, their folders shown',
            'music/00.mid' in names and 'music/01.mid' not in names
            and 'maps/005/tiles.png' in names and 'laws/law_sets.tsv' in names
            and [os.path.basename(p) for p in shown]
            == ['music', '005', 'laws'], (shown, len(names)))
    t.check('which is no edit', not any(ws.status().values()) and not errors,
            errors)
    for rel in ('music', 'maps', 'laws'):
        workspace.restore(ws, rel)


def combo_pages(qt, window, ws, errors):
    """Combos and thrown items: opened, named, edited, saved."""
    window.load(ws.path)
    for name, row, field, value in (('combos', 2, 'accuracy', '55'),
                                    ('thrown_items', 1, 'item3', '5')):
        window.show_table(name, row)
        heading = window.name_of(name, row)
        box = window.editors[field]
        if field.startswith('item'):
            box.setCurrentIndex(box.findData(int(value)))
            box.activated.emit(box.currentIndex())
        else:
            window.commit(field, value)
        with open(ws.at(data.FILES[name]), encoding='utf-8') as f:
            saved = list(csv.DictReader(f, delimiter='\t'))[row][field]
        ws.build()
        t.check('%s: the page edits, saves and builds' % name,
                not errors and saved == value and heading not in ('', '?')
                and ws.status()['modified'] == [data.FILES[name]],
                [errors, saved, heading, ws.status()])
        window.undo.undo()
    errors.clear()


def flag_pages(qt, window, ws, errors):
    """Flags as checkboxes, item properties by name."""
    from ffta.ui.i18n import words
    window.load(ws.path)

    def saved(name, row, column):
        with open(ws.at(data.FILES[name]), encoding='utf-8') as f:
            return int(next(r for r in csv.DictReader(f, delimiter='\t')
                            if int(r['id']) == row)[column], 0)

    def tick(column, bit):
        window.editors[column].checks[bit].click()
        qt.processEvents()

    for name, row, bit in (('abilities', 23, 12), ('items', 2, 3)):
        window.show_table(name, row)
        old = int(window.table.get(row, 'flags'), 0)
        unnamed = 1 << 25 if name == 'abilities' else 0
        if unnamed:
            window.commit('flags', str(old | unnamed))
        start = old | unnamed
        tick('flags', bit)
        flipped = saved(name, row, 'flags')
        marked = 'ffe9c7' in window.editors['flags'].styleSheet()
        tick('flags', bit)
        back = saved(name, row, 'flags')
        window.undo.undo()
        undone = saved(name, row, 'flags')
        t.check('%s: a checkbox changes its bit only' % name,
                not errors and flipped == start ^ 1 << bit and marked
                and back == start and undone == flipped,
                [errors, old, flipped, back, undone, marked])
        while window.undo.canUndo():
            window.undo.undo()

    window.show_table('items', 2)
    old = window.table.get(2, 'property_1')
    box = window.editors['property_1']
    code = 41 if old != '41' else 42
    box.setCurrentIndex(box.findData(code))
    box.activated.emit(box.currentIndex())
    changed = saved('items', 2, 'property_1')
    ws.build()
    window.undo.undo()
    t.check('items: a property is picked by name and undone',
            not errors and changed == code
            and saved('items', 2, 'property_1') == int(old)
            and window.editors['property_1'].currentData() == int(old),
            [errors, old, changed])

    before = window.tr_
    for language, frog, cover in (
            ('en', '41 · nullifies frog', 'a covering unit takes the hit'),
            ('vi', '41 · vô hiệu biến thành ếch', 'quân đỡ thay nhận đòn')):
        window.tr_ = words(language)
        window.show_table('items', 2)
        labels = [label for _, label, _ in window.choices('property_1')]
        window.show_table('abilities', 23)
        shown = window.editors['flags'].checks[12].text()
        t.check('%s: properties and flags have names' % language,
                len(labels) == 66 and labels[41] == frog and shown == cover
                and not any(re.search('(prop|efr|abf|resist)_', x)
                            for x in labels), [labels[41:42], shown])
    window.tr_ = before
    errors.clear()


def readable_names(qt, window, ws, errors):
    """Names where a number stood: monster races, effects, battle groups."""
    import re
    from ffta.gamedata.abilities import effect_label, read_effects
    from ffta.ui.i18n import words
    window.load(ws.path)
    window.show_table('abilities', 23)
    before = window.tr_
    keys = re.compile(r'(efr|eft|efh|efp|efl|race|group)_[a-z]')
    for language, race, effect, group in (
            ('en', 'Dragon', '14 · revive, all max HP · KO\'d, not undead',
             'story'),
            ('vi', 'Rồng', '14 · hồi sinh, đầy HP · đã gục, trừ xác sống',
             'cốt truyện')):
        window.tr_ = words(language)
        found = window.heading_text('jobs', (9,))
        t.check('%s: a monster race has a name' % language, found == race,
                found)
        shown = [label for _, label, _ in window.choices('effect1')]
        t.check('%s: an effect has a label' % language,
                len(shown) == 209 and shown[14] == effect, shown[14:15])
        made = [effect_label({'target': n % 29, 'routine': n % 93,
                              'hit': n % 32, 'power': n % 46}, window.tr_)
                for n in range(93 * 46)]
        made += [effect_label(e, window.tr_) for e in read_effects(ws.rom)]
        made.append(effect_label({'target': 255, 'routine': 255, 'hit': 255,
                                  'power': 255}, window.tr_))
        t.check('%s: every record gets a label, added ones too' % language,
                all(made) and not any(map(keys.search, made)))
        window.show_table('shipped', 30)
        page = window.tables['shipped']
        page.tr_ = window.tr_
        t.check('%s: a battle says its group' % language,
                page.label(30).endswith('· ' + group)
                and not page.label(29).endswith('· ' + group),
                page.label(30))
        window.show_table('abilities', 23)
        page.tr_ = before
    window.tr_ = before


def battle_numbers_page(qt, window, ws, errors):
    """The Battle numbers page, which writes stats/battle_numbers.tsv."""
    window.load(ws.path)
    window.show_table('battle_numbers')
    page = window.tables['battle_numbers']
    path = ws.at('stats/battle_numbers.tsv')
    dumped = ws.files.data('stats/battle_numbers.tsv')
    t.check('every battle number has a record',
            window.list.count() == len(page.ids()) == 16,
            (window.list.count(), len(page.ids())))

    def value(i):
        return page.get(i, 'value')

    window.show_table('battle_numbers', 'level_cap')
    window.editors['value'].setValue(70)
    t.check('a number typed on the page is saved',
            value('level_cap') == '70' and page.modified('level_cap')
            and b'level_cap\t70\t' in ws.files.data(
                'stats/battle_numbers.tsv'), value('level_cap'))
    window.restore_row()
    t.check('restore gives the game\'s number and file back',
            value('level_cap') == '50'
            and ws.files.data('stats/battle_numbers.tsv') == dumped)
    window.show_table('battle_numbers', 'facing_evade_divisor')
    window.editors['value3'].setValue(8)
    window.editors['value1'].setValue(3)
    t.check('a facing table has a box per facing',
            value('facing_evade_divisor') == '1 3 2 8',
            value('facing_evade_divisor'))
    t.check('a divisor box stops at 1',
            window.editors['value'].minimum() == 1)
    window.commit('value', '0 1 1 1')
    t.check('a divisor of 0 is refused',
            value('facing_evade_divisor') == '1 3 2 8')
    window.undo.undo()
    window.undo.undo()
    t.check('undo brings the game\'s table back',
            value('facing_evade_divisor') == '1 2 2 4'
            and os.path.isfile(path)
            and ws.files.data('stats/battle_numbers.tsv') == dumped)


PARTS = {
    'main': (rom_only, export_files, basics, dialogue_groups, new_lines, game_scenes, toolbar),
    'records': (new_units, more_records, combo_pages, flag_pages, people_page, law_page, ai_page, world_page,
                world_map, learn_page, readable_names,
                battle_numbers_page),
    'quests': (quests, scene_page, battle_lists, mouse_wheel),
    'maps': (shipped_page, maps_page, tiles_page, media_page, sheet_pictures,
             new_sprites, job_pictures),
}


def started(w):
    """What the program opens by itself, with `w` remembered by an older one."""
    opened = []

    class Seen(app.Window):
        def __init__(self):
            super().__init__(settings=False)

        def setting(self, key, default=''):
            return w if key == 'workspace' else super().setting(key, default)

        def show(self):
            pass

        def load(self, path):
            opened.append(path)

    real = app.Window, QApplication.exec
    app.Window, QApplication.exec = Seen, lambda *_: 0
    try:
        app.main([])
        alone = list(opened)
        app.main([w])
    finally:
        app.Window, QApplication.exec = real
    t.check('the program starts with no workspace, or with the one it is given',
            (alone, opened) == ([], [w]), [alone, opened])


def main():
    global HERE
    part = next((a for a in sys.argv[1:] if a in PARTS), None)
    if part:            # its own workspace, so that parts can run at once
        HERE = 'ui-' + part
    w = t.work(HERE, 'w')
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
            workspace.restore(ws, rel)
        window.load(w)
    else:
        window.new_workspace()
        finish(qt, window)
        ws = window.ws
        t.check('a new workspace is made and opens', ws is not None
                and not errors, errors or window.problems.count())
    ws = window.ws
    if part in (None, 'main'):
        started(w)
    for name in [part] if part else PARTS:
        for run in PARTS[name]:
            start = time.time()
            run(qt, window, ws, errors)
            print('(%s: %.0f s)' % (run.__name__, time.time() - start))
    return t.finish()


if __name__ == '__main__':
    sys.exit(main())
