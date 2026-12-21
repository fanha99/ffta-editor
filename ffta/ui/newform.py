"""The form the "New…" button asks with, when there is more than one way to
make a record."""
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QRadioButton,
                               QVBoxLayout)

from ffta.ui.pages import _note


class NewForm(QDialog):
    """`choices` is [(key, label, hint, widget or None, call)]; OK runs the
    call of the chosen one."""

    def __init__(self, window, choices):
        super().__init__(window)
        self.setWindowTitle(window.tr_('new_record'))
        self.setMinimumWidth(460)
        self.choices = {}
        column = QVBoxLayout(self)
        for key, label, hint, widget, call in choices:
            radio = QRadioButton(label)
            column.addWidget(radio)
            if hint:
                column.addWidget(_note(hint))
            if widget is not None:
                widget.setEnabled(False)
                radio.toggled.connect(widget.setEnabled)
                column.addWidget(widget)
            self.choices[key] = radio, call
        self.pick(choices[0][0])
        buttons = QDialogButtonBox(QDialogButtonBox.Ok
                                   | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Cancel).setText(window.tr_('cancel'))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        column.addWidget(buttons)
        self.accepted.connect(self.run)

    def pick(self, key):
        self.choices[key][0].setChecked(True)

    def run(self):
        for radio, call in self.choices.values():
            if radio.isChecked():
                call()
                return
