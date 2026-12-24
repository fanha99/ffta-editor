"""The AI page: when a computer unit wants to use each effect."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QFormLayout, QScrollArea,
                               QVBoxLayout, QWidget)

from ffta.ui import aidata
from ffta.ui.i18n import words
from ffta.ui.inputs import ComboBox
from ffta.ui.lawspage import LawsPage
from ffta.ui.pages import _heading, _note

# the rules whose routine says more than "has" or "lacks" one status
DESCRIBED = (1, 2, 4, 5, 7, 8, 9, 11, 14, 15, 16, 29, 38, 49, 55, 63, 64, 65,
             75, 92)
SHOWN = 3       # ability names in a list line


class AiPage(aidata.Ai):
    tr_ = staticmethod(words('en'))     # the window sets its own
    combo, mark, number = LawsPage.combo, LawsPage.mark, LawsPage.number

    def abilities(self, n):
        text = self.sheets['rule'].original[n]['abilities']
        # {EE} is the game's code for the colon in "Aim: Arm"
        return [a for a in text.replace('{EE}', ':').split(', ') if a]

    def label(self, n):
        names = self.abilities(n)
        text = ', '.join(names[:SHOWN]) or self.tr_('ai_unused')
        if len(names) > SHOWN:
            text += ' +%d' % (len(names) - SHOWN)
        return '%2d  %s' % (n, text)

    def searched(self, n):
        return '%d %s' % (n, ' '.join(self.abilities(n)))

    def icon(self, n):
        return QIcon()

    def describe(self, n, tr):
        """What rule n's routine asks of the target, as the sheets now say."""
        if n in DESCRIBED:
            text = tr('ai_%d' % n)
        else:
            tests = [self.sheets['check'].original[a]
                     for (kind, a), rules in self.owners.items()
                     if kind == 'check' and n in rules]
            names = [self.sheets['check'].get(a, 'status')
                     for (kind, a), rules in self.owners.items()
                     if kind == 'check' and n in rules]
            if len(tests) == 1 and tests[0]['wants']:
                text = tr('ai_' + tests[0]['wants'], names[0])
            elif tests:
                text = tr('ai_mixed', ', '.join(dict.fromkeys(names)))
            else:
                text = tr('ai_other')
        dice = any(kind == 'gate' and n in rules
                   for (kind, _), rules in self.owners.items())
        return text + (' ' + tr('ai_dice') if dice else '')

    def rule_choices(self, tr):
        kinds = dict.fromkeys(int(r['judged_like'])
                              for r in self.sheets['rule'].original.values())
        return [(k, '%2d · %s' % (k, self.describe(k, tr)))
                for k in sorted(kinds)]

    def form(self, window, i):
        tr = window.tr_
        page = QWidget()
        column = QVBoxLayout(page)
        column.addWidget(_heading(tr('ai_rule', i) + (
            '   ● ' + tr('modified') if self.modified(i) else '')))
        column.addWidget(_note(tr('ai_used', ', '.join(self.abilities(i))
                                  or tr('ai_unused'))))
        body = QWidget()
        inner = QVBoxLayout(body)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.WrapAllRows)
        inner.addLayout(form)
        like = aidata.data_int(self.get(i, 'judged_like'))
        box = self.combo(window, self.rule_choices(tr), like)
        box.activated.connect(lambda *_, b=box: window.commit(
            'judged_like', str(b.currentData())))
        self.mark(window, i, 'judged_like', box)
        window.editors['judged_like'] = box
        form.addRow(tr('ai_judged_like'), box)
        for name in self.parts(i, 'gate'):
            gate = self.sheets['gate'].original[int(name.split()[1], 0)]
            label = tr('ai_chance_self' if gate['target'] == 'self' else
                       'ai_chance_other' if gate['target'] == 'other' else
                       'ai_chance')
            form.addRow(self.shared_label(tr, i, name, label),
                        self.number(window, i, name))
        for name in self.parts(i, 'check'):
            test = self.sheets['check'].original[int(name.split()[1], 0)]
            label = tr('ai_test_' + (test['wants'] or 'any'))
            box = ComboBox()
            box.setMaxVisibleItems(16)
            for status in self.statuses:
                box.addItem(status, status)
            box.setCurrentIndex(box.findData(self.get(i, name)))
            box.activated.connect(lambda *_, b=box, c=name: window.commit(
                c, b.currentData()))
            self.mark(window, i, name, box)
            window.editors[name] = box
            form.addRow(self.shared_label(tr, i, name, label), box)
        inner.addWidget(_note(tr('ai_help')))
        inner.addStretch()
        scroll = QScrollArea(widgetResizable=True)
        scroll.setWidget(body)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        column.addWidget(scroll)
        return page

    def shared_label(self, tr, i, column, label):
        others = self.sharers(i, column)
        if not others:
            return label
        listed = ', '.join(map(str, others[:8])) + (
            '…' if len(others) > 8 else '')
        return '%s  (%s)' % (label, tr('ai_shared', listed))
