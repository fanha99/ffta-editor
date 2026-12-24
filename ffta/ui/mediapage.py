"""The pages of art and music files (mediadata.SECTIONS): look at a picture or a
song, put another file in its place."""
from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QDesktopServices, QIcon, QPixmap
from PySide6.QtWidgets import (QFileDialog, QGridLayout, QHBoxLayout, QLabel,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from ffta.ui import mediadata
from ffta.ui.art import zoomed
from ffta.ui.i18n import words
from ffta.ui.pages import _heading, _note

ACROSS = 4                  # pictures of a sprite side by side


class MediaPage(mediadata.Media):
    tr_ = staticmethod(words('en'))     # the window sets its own

    def label(self, i):
        parts = i.split('/')
        # a piece bank's sheet is named by its folder
        name = parts[-2 if parts[:2] == ['screens', 'banks'] else -1]
        name = name.rsplit('.', 1)[0]
        return '%s  %s' % (self.tr_('media_' + self.kinds[i]), name)

    def searched(self, i):
        return self.label(i)

    def icon(self, i):
        return QIcon()

    def choose(self, window, rel):
        kind = 'MIDI (*.mid)' if rel.endswith('.mid') else 'PNG (*.png)'
        path = QFileDialog.getOpenFileName(window, window.tr_('media_replace'),
                                           '', kind)[0]
        if path:
            self.replace(window, rel, path)

    def replace(self, window, rel, path):
        try:
            window.commit(rel, path)
        except OSError as e:
            window.fail(str(e))

    def shown(self, window, rel, name):
        """One file: its picture and the button that replaces it."""
        holder = QWidget()
        column = QVBoxLayout(holder)
        if rel.endswith('.png'):
            picture = QPixmap(self.workspace.find(rel))
            label = QLabel()
            label.setPixmap(zoomed(picture))
            column.addWidget(label, 0, Qt.AlignLeft | Qt.AlignTop)
        if name:
            text = rel.rsplit('/', 1)[1]
            if self.changed(window.current, rel):
                text += '  ●'
            column.addWidget(QLabel(text))
        button = QPushButton(window.tr_('media_replace'))
        button.clicked.connect(lambda *_: self.choose(window, rel))
        window.editors[rel] = button
        column.addWidget(button, 0, Qt.AlignLeft)
        column.addStretch()
        return holder

    def form(self, window, i):
        tr = window.tr_
        page = QWidget()
        column = QVBoxLayout(page)
        heading = self.label(i)
        if self.modified(i):
            heading += '   ● ' + tr('modified')
        column.addWidget(_heading(heading))
        kind = self.kinds[i]
        column.addWidget(_note(tr(
            'media_help_song' if kind == 'song' else
            'media_help_sheet' if kind == 'sprite' and not self.is_new(i)
            else 'media_help_picture')))

        files = self.files[i]
        body = QWidget()
        grid = QGridLayout(body)
        for n, rel in enumerate(files):
            grid.addWidget(self.shown(window, rel, len(files) > 1),
                           n // ACROSS, n % ACROSS)
        grid.setRowStretch(grid.rowCount(), 1)
        grid.setColumnStretch(ACROSS, 1)
        area = QScrollArea(widgetResizable=True)
        area.setWidget(body)
        column.addWidget(area, 1)

        row = QHBoxLayout()

        def button(key, call):
            b = QPushButton(tr(key))
            b.clicked.connect(lambda *_: call())
            window.editors[key] = b
            row.addWidget(b)
        if kind == 'song':
            button('media_listen', lambda: QDesktopServices.openUrl(
                QUrl.fromLocalFile(self.workspace.find(i))))
        if self.is_new(i):
            button('map_folder', lambda: QDesktopServices.openUrl(
                QUrl.fromLocalFile(self.workspace.at(i))))
        else:
            button('export_files', lambda: window.export_files(files[0]))
        row.addStretch()
        column.addLayout(row)
        return page
