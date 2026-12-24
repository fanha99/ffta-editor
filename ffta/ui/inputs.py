"""The drop-downs and number boxes of the editor.  The wheel over one changes
nothing, focused or not: it scrolls the page around it, so that looking at a
page never edits it.  Every page makes these and no plain QComboBox or
QSpinBox.  The opened list of a drop-down is a widget of its own and scrolls."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QSpinBox


class _NoWheel:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setFocusPolicy(Qt.StrongFocus)     # not WheelFocus

    def wheelEvent(self, event):
        event.ignore()                          # on to the scroll area


class ComboBox(_NoWheel, QComboBox):
    pass


class SpinBox(_NoWheel, QSpinBox):
    pass
