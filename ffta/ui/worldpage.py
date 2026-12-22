"""The World map page: the places, their towns and the wandering clans."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QCheckBox, QFormLayout, QGridLayout, QLineEdit,
                               QPushButton,
                               QScrollArea, QTabWidget, QVBoxLayout, QWidget)

from ffta.gamedata import worldmap
from ffta.gamedata.jobs import ITEM_TYPES
from ffta.ui import worlddata
from ffta.ui.i18n import words
from ffta.ui.lawspage import LawsPage
from ffta.ui.pages import _heading, _note

# columns shown as the numbers the file holds, under "advanced"
ADVANCED = ('safe_percent', 'items_by_freed_areas',
            'fee_discount_percent_by_freed', 'description_id')


class WorldPage(worlddata.World):
    tr_ = staticmethod(words('en'))     # the window sets its own
    combo, mark, number = LawsPage.combo, LawsPage.mark, LawsPage.number

    def place(self, n):
        return self.sheets['locations'].get(n, 'name')

    def title(self, i, tr):
        if i == worlddata.CLANS:
            return tr('world_clans')
        n = int(i.split()[1])
        return '%2d  %s' % (n, self.place(n))

    def label(self, i):
        return self.title(i, self.tr_)

    def searched(self, i):
        return self.label(i)

    def icon(self, i):
        return QIcon()

    def choice(self, window, i, column, choices):
        value = self.get(i, column)
        value = value if column == 'goal' else int(value, 0)
        box = self.combo(window, choices, value)
        box.activated.connect(lambda *_, b=box: window.commit(
            column, str(b.currentData())))
        self.mark(window, i, column, box)
        window.editors[column] = box
        return box

    def flag(self, window, i, column):
        box = QCheckBox(window.tr_('world_' + column.replace(' ', '_')))
        box.setChecked(self.get(i, column) != '0')
        box.clicked.connect(
            lambda on: window.commit(column, str(int(on))))
        self.mark(window, i, column, box)
        window.editors[column] = box
        return box

    def discounts(self, window, i):
        """One box per item type, all stored in one cell."""
        column = 'discount_item_types'
        chosen = {int(v) for v in self.get(i, column).split()}
        holder = QWidget()
        grid = QGridLayout(holder)
        grid.setContentsMargins(0, 0, 0, 0)
        boxes = {}

        def clicked(*_):
            # a bit past the named types stays as the file has it
            kept = {t for t in chosen if t not in boxes}
            on = {t for t, b in boxes.items() if b.isChecked()}
            window.commit(column, ' '.join(map(str, sorted(on | kept))))
        for k, name in enumerate(ITEM_TYPES[1:33]):
            box = boxes[k + 1] = QCheckBox(name)
            box.setChecked(k + 1 in chosen)
            box.clicked.connect(clicked)
            self.mark(window, i, column, box)
            grid.addWidget(box, k // 4, k % 4)
        grid.setColumnStretch(4, 1)
        window.editors[column] = boxes[1]
        window.editors.update(('discount %d' % t, b) for t, b in boxes.items())
        return holder

    def goals(self, tr):
        places = self.sheets['locations'].original
        return ([('0', tr('none'))]
                + [(str(n), self.place(n)) for n in places]
                + [('s%d' % n, tr('world_spot', n))
                   for n in range(1, worldmap.N + 1)])

    def missions(self, window, tr):
        return [(0, tr('none'))] + [
            (i, '%3d  %s' % (i, window.name_of('missions', i)))
            for i in window.tables['missions'].ids() if i]

    def form(self, window, i):
        tr = window.tr_
        page = QWidget()
        column = QVBoxLayout(page)
        column.addWidget(_heading(self.title(i, tr).strip() + (
            '   ● ' + tr('modified') if self.modified(i) else '')))
        look = window.editors['map'] = QPushButton(tr('worldview_open'))
        look.clicked.connect(lambda *_: window.show_world_map())
        column.addWidget(look, alignment=Qt.AlignLeft)
        tabs = QTabWidget()

        def tab(key):
            body = QWidget()
            inner = QVBoxLayout(body)
            form = QFormLayout()
            inner.addLayout(form)
            inner.addStretch()
            scroll = QScrollArea(widgetResizable=True)
            scroll.setWidget(body)
            tabs.addTab(scroll, tr(key))
            return form

        def add(form, name, widget):
            form.addRow(tr('world_' + name), widget)

        cells = self.cells[i]
        if i == worlddata.CLANS:
            form = tab('general')
            for name in cells:
                if name.startswith('chance '):
                    form.addRow(tr('world_chance', int(name.split()[1])),
                                self.number(window, i, name))
                else:
                    add(form, name, self.number(window, i, name))
            column.addWidget(tabs)
            column.addWidget(_note(tr('world_chance_help')))
            return page

        form = tab('general')
        add(form, 'type', self.choice(window, i, 'type', [
            (k, tr('world_type_%d' % k)) for k in worldmap.TYPE_NAMES]))
        add(form, 'attack_interval', self.number(window, i, 'attack_interval'))
        add(form, 'days_to_respond', self.number(window, i, 'days_to_respond'))
        add(form, 'help_mission', self.choice(
            window, i, 'help_mission', self.missions(window, tr)))
        form = tab('world_clan_tab')
        add(form, 'clan_weight', self.number(window, i, 'clan_weight'))
        add(form, 'behaviour', self.choice(window, i, 'behaviour', [
            (k, tr('world_behaviour_%d' % k))
            for k in range(len(worldmap.BEHAVIOURS))]))
        add(form, 'goal', self.choice(window, i, 'goal', self.goals(tr)))
        if 'discount_item_types' in cells:
            form = tab('world_town')
            for name in worldmap.FACILITIES:
                if name in ('pub', 'shop'):
                    add(form, name, self.number(window, i, name))
                else:
                    form.addRow(self.flag(window, i, name))
            add(form, 'fee_surcharge_percent_unfreed', self.number(
                window, i, 'fee_surcharge_percent_unfreed'))
            add(form, 'discount_item_types', self.discounts(window, i))
        form = tab('advanced')
        for name in ADVANCED:
            if name in cells:
                box = self.number(window, i, name)
                box.setMaximumWidth(16777215)
                box.setCursorPosition(0)
                form.addRow(name, box)
        tabs.setCurrentIndex(min(window.tab, tabs.count() - 1))
        column.addWidget(tabs)
        return page
