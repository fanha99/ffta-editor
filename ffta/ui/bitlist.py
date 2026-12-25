"""A field of bits as checkboxes, and the names of an item's property codes."""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QFrame, QVBoxLayout

from ffta.gamedata import abilities, items

BITS = {
    'abilities': tuple(
        (bit, 'abf_%d' % bit, 'abf_20_tip' if bit == 20 else None)
        for bit in sorted(abilities.FLAGS)),
    'items': tuple(
        (bit, 'itf_unread' if 'no reader' in name else 'itf_%d' % bit, None)
        for bit, name in sorted(items.FLAGS.items())),
}
PROPERTY_CODES = range(max(items.SPECIALS) + 1)


def property_label(code, tr):
    """What property `code` of an item does; the number if it has no name."""
    element_codes = len(items.AFFINITY) * (len(items.ELEMENTS) - 1)
    first_status = element_codes + 1
    if code == 0:
        text = tr('none')
    elif 1 <= code <= element_codes:
        element, kind = divmod(code - 1, len(items.AFFINITY))
        text = tr('prop_' + items.AFFINITY[kind],
                  tr('resist_' + items.ELEMENTS[element + 1]))
    elif first_status <= code < first_status + len(items.STATUS):
        text = tr('prop_null', tr('efr_' + items.STATUS[code - first_status]))
    elif code in items.GROUPS:
        names = items.GROUPS[code]
        text = tr('prop_null', tr('prop_every_status') if names == ['all']
                  else ', '.join(tr('efr_' + n) for n in names))
    elif code in items.SPECIALS:
        text = tr('prop_' + items.SPECIALS[code])
    else:
        return str(code)
    return '%d · %s' % (code, text)


class BitList(QFrame):
    """One checkbox per named bit; `picked` gives the whole new value."""

    picked = Signal(object)

    def __init__(self, value, bits, tr):
        super().__init__()
        self.value = value
        self.checks = {}
        column = QVBoxLayout(self)
        column.setContentsMargins(4, 2, 4, 2)
        column.setSpacing(2)
        for bit, label, tip in bits:
            check = QCheckBox(tr(label, bit) if label == 'itf_unread'
                              else tr(label))
            check.setChecked(bool(value >> bit & 1))
            check.setToolTip(tr(tip) if tip else tr('bit_tip', bit))
            check.clicked.connect(
                lambda on, bit=bit: self.picked.emit(
                    self.value | 1 << bit if on
                    else self.value & ~(1 << bit)))
            column.addWidget(check)
            self.checks[bit] = check
