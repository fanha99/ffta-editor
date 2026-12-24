"""The page of the race learn lists (learn.tsv): which abilities the jobs of
each race can learn.

A record is one entry, keyed 'race entry'.  The lists keep their length."""
import csv
import os
import re

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QFormLayout, QLineEdit, QVBoxLayout, QWidget

from ffta.battle import laws
from ffta.gamedata import learn
from ffta.gamedata.jobs import RACES
from ffta.ui import data
from ffta.ui.i18n import words
from ffta.ui.lawspage import CHANGED, LawsPage
from ffta.ui.pages import _heading, _note, split

TYPES = range(6)
ACTION = (1, 4)             # `ref` is an ability id
# (first message id, bank) of the ability and the combo descriptions
DESCRIPTIONS = ((105, 17), (478, 19))
NAMES, GRANTS = 'names/ui.tsv', 'stats/grants.tsv'


def _rows(path):
    """(columns, {'race entry': row})."""
    with open(path, encoding='utf-8-sig', newline='') as f:
        r = csv.DictReader(f, delimiter='\t')
        return list(r.fieldnames), {
            '%s %s' % (row['race'], row['entry']): row for row in r}


def _stamp(path):
    try:
        s = os.stat(path)
    except FileNotFoundError:
        return None
    return s.st_mtime_ns, s.st_size


class LearnPage(data.Table):
    name = 'learn'
    tr_ = staticmethod(words('en'))     # the window sets its own
    combo = LawsPage.combo

    def __init__(self, workspace):
        self.workspace, self.fields = workspace, {}
        self.path = workspace.at('learn.tsv')
        self.original_path = workspace.was('learn.tsv')
        self.original_columns, self.original = _rows(self.original_path)
        self.load()
        self.load_others()

    def load(self):
        self.stamp = self._stamp()
        self.columns, self.rows = _rows(
            self.path if self.stamp else self.original_path)

    def load_others(self):
        ws = self.workspace
        self.other_stamps = [_stamp(ws.at(r)) for r in (NAMES, GRANTS)]
        self.names = {i: laws.clean(text)
                      for i, text in data.name_texts(ws, 'ui').items()}
        self.grants = data._read(ws.find(GRANTS))[1]

    def reload_if_changed(self):
        own = super().reload_if_changed()
        if self.other_stamps == [_stamp(self.workspace.at(r))
                                 for r in (NAMES, GRANTS)]:
            return own
        self.load_others()
        return True

    def ids(self):
        return list(self.original)

    def number(self, i, column):
        return int(self.get(i, column), 0)

    def check(self, column, text):
        value = int(text.strip(), 0)
        learn.pack(dict(dict.fromkeys(learn.FIELDS, 0), **{column: value}))
        return str(value)

    def set(self, i, column, text):
        super().set(i, column, text)
        if column == 'name_id' and i in self.rows:
            # the sheet's `name` is read by the unit form
            original = self.original[i]
            n = self.number(i, column)
            self.rows[i]['name'] = original['name'] \
                if n == int(original[column]) else self.names.get(n, '')
            self.save()

    # ---- the list -----------------------------------------------------------
    def shown_name(self, i):
        if not int(i.split()[1]):
            return self.tr_('learn_reserved')
        if not self.number(i, 'type'):
            return self.tr_('learn_free')
        return self.names.get(self.number(i, 'name_id'), '?')

    def label(self, i):
        return '%3d  %s' % (int(i.split()[1]), self.shown_name(i))

    def searched(self, i):
        kind = self.number(i, 'type')
        return ' '.join((self.label(i), self.race_name(int(i.split()[0])),
                         self.tr_('learn_type_%d' % kind)
                         if kind in TYPES else ''))

    def icon(self, i):
        return QIcon()

    def race_name(self, race):
        if not race:
            return self.tr_('learn_items')
        if race in RACES:
            return RACES[race].title()
        jobs = self.window.tables['jobs']
        first = next((jobs.get(k, 'name') for k in jobs.ids()
                      if self.window.race_of(k) == race), '')
        return '%s %d · %s' % (self.tr_('race'), race, first)

    def arranged(self, ids):
        out, race = [], None
        for i in ids:
            if int(i.split()[0]) != race:
                race = int(i.split()[0])
                out.append((race,))
            out.append(i)
        return out

    # ---- who has an entry ---------------------------------------------------
    def jobs_of(self, i):
        """The jobs whose range of the race's list holds entry `i`."""
        race, entry = map(int, i.split())
        jobs, number = self.window.tables['jobs'], self.window.number
        return [k for k in jobs.ids()
                if entry and self.window.race_of(k) == race
                and (number(jobs.get(k, 'first_ability')) or 0) <= entry
                <= (number(jobs.get(k, 'last_ability')) or 0)]

    def items_of(self, i):
        """The items whose grant record teaches entry `i`."""
        race, entry = map(int, i.split())
        items, number = self.window.tables['items'], self.window.number
        found = []
        for k in items.ids():
            text = items.get(k, 'grant') or items.get(items.source_of(k),
                                                      'grant')
            grant = self.grants.get(number(text), {})
            if any(number(grant['entry%d' % n]) == entry
                   and self.window.race_of(number(grant['job%d' % n])) == race
                   for n in range(min(number(grant.get('count', '0')), 9))):
                found.append(k)
        return found

    # ---- what `ref` can be --------------------------------------------------
    def ability(self, i, column):
        """A cell of ability `i`; an added one has its source's blank cells."""
        table = self.window.tables['abilities']
        return table.get(i, column) or table.get(table.source_of(i), column)

    def family(self, kind):
        """{ref: an entry of the game} of reactions, supports or combos."""
        found = {}
        for row in self.original.values():
            if int(row['type']) == kind:
                found.setdefault(int(row['ref']), row)
        return found

    def ref_choices(self, kind):
        if kind in ACTION:
            found = [(n, '%d  %s' % (n, self.names.get(
                        self.window.number(self.ability(n, 'name_id')), '?')))
                     for n in self.window.tables['abilities'].ids() if n]
        else:
            found = [(n, self.names.get(int(row['name_id']), '?'))
                     for n, row in sorted(self.family(kind).items())]
        return [(0, self.tr_('learn_pick'))] + found

    def filled(self, i, kind, ref):
        """{column: value} that go with choosing `ref`."""
        if not ref:
            return {}
        if kind not in ACTION:
            row = self.family(kind).get(ref)
            return {c: row[c] for c in ('name_id', 'text_id', 'ap')} \
                if row else {}
        race = int(i.split()[0])
        out = {'name_id': self.ability(ref, 'name_id')}
        if race:            # the item commands are listed at no AP
            out['ap'] = self.ability(ref, 'ap')
        # the description an entry of the game has for it, or for its source
        for wanted in (ref, self.window.tables['abilities'].source_of(ref)):
            donors = [r for r in self.original.values()
                      if int(r['type']) in ACTION and int(r['ref']) == wanted]
            if donors:
                donors.sort(key=lambda r: int(r['race']) != race)
                out['text_id'] = donors[0]['text_id']
                break
        return out

    # ---- the descriptions ---------------------------------------------------
    def descriptions(self):
        """{message id: the text, as the workspace's dialogue.txt has it}."""
        lines, found = self.window.tables['dialogue'], {}
        first = {'table %d' % bank: at for at, bank in DESCRIPTIONS}
        for key in lines.original:
            bank, _, index = key.partition(':')
            if bank in first:
                body = split(lines.get(key))[0].replace('@p', '\n')
                found[first[bank] + int(index)] = laws.clean(
                    re.sub(r'@.(\([0-9A-Fa-f]+\))?', '', body))
        return found

    # ---- the form -----------------------------------------------------------
    def mark(self, window, i, column, box):
        if self.changed(i, column):
            box.setStyleSheet(CHANGED)
        box.setToolTip(window.tr_('restore_tip', self.original[i][column]))
        window.editors[column] = box

    def pick(self, window, i, column, choices, call=None):
        box = self.combo(window, choices, self.number(i, column))
        call = call or (lambda v: window.commit(column, str(v)))
        box.activated.connect(lambda *_: call(box.currentData()))
        self.mark(window, i, column, box)
        return box

    def line(self, window, i, column):
        box = QLineEdit(self.get(i, column))
        box.setMaximumWidth(140)
        box.editingFinished.connect(
            lambda: window.commit(column, box.text()))
        self.mark(window, i, column, box)
        return box

    def store(self, window, label, values):
        """Several cells as one step of undo."""
        window.undo.beginMacro(window.tr_(label))
        for column, value in values.items():
            window.commit(column, str(value))
        window.undo.endMacro()

    def set_type(self, window, i, kind):
        """`ref` means something else in another family: choose anew."""
        old = self.number(i, 'type')
        if kind == old:
            return
        original = self.original[i]
        values = {'type': kind}
        if kind == int(original['type']):
            values.update((c, original[c])
                          for c in ('ref', 'name_id', 'text_id', 'ap'))
        elif kind and not (kind in ACTION and old in ACTION):
            values['ref'] = 0
        self.store(window, 'learn_kind', values)

    def set_ref(self, window, i, ref):
        values = {'ref': ref}
        values.update(self.filled(i, self.number(i, 'type'), ref))
        self.store(window, 'ref', values)

    def form(self, window, i):
        tr = window.tr_
        race, entry = map(int, i.split())
        page = QWidget()
        column = QVBoxLayout(page)
        column.addWidget(_heading(self.shown_name(i) + (
            '   ● ' + tr('modified') if self.modified(i) else '')))
        column.addWidget(_note(tr('learn_entry', self.race_name(race), entry)))
        jobs = [window.name_of('jobs', k) for k in self.jobs_of(i)]
        column.addWidget(_note(tr('learn_jobs', ', '.join(jobs)) if jobs
                               else tr('learn_no_job')))
        items = [window.name_of('items', k) for k in self.items_of(i)]
        column.addWidget(_note(tr('learn_taught', ', '.join(items)) if items
                               else tr('learn_no_item')))
        form = QFormLayout()
        column.addLayout(form)
        kind = self.number(i, 'type')
        form.addRow(tr('learn_kind'), self.pick(
            window, i, 'type',
            [(k, tr('learn_type_%d' % k)) for k in TYPES],
            lambda v: self.set_type(window, i, v)))
        if kind and kind in TYPES:
            ref = self.pick(window, i, 'ref', self.ref_choices(kind),
                            lambda v: self.set_ref(window, i, v))
        else:
            ref = self.line(window, i, 'ref')
        form.addRow(tr('ref'), ref)
        form.addRow(tr('learn_name'), self.pick(
            window, i, 'name_id',
            [(n, '%d · %s' % (n, text)) for n, text in self.names.items()]))
        texts = self.descriptions()
        form.addRow(tr('text_id'), self.pick(
            window, i, 'text_id',
            [(n, '%d · %s' % (n, text.replace('\n', ' ')[:40]))
             for n, text in texts.items()]))
        shown = _note(texts.get(self.number(i, 'text_id'), ''))
        shown.setMinimumHeight(60)
        form.addRow('', shown)
        form.addRow(tr('ap'), self.line(window, i, 'ap'))
        column.addWidget(_note(tr('learn_help')))
        column.addStretch()
        return page
