"""Colour numbers as a QImage, and its colours changed."""
import numpy as np
from PySide6.QtGui import QImage


def image(numbers, colours):
    """An Indexed8 QImage of uint8 (h, w) `numbers`, `colours` their ARGB
    values (number 0 clear).  It owns its bytes."""
    numbers = np.ascontiguousarray(numbers, np.uint8)
    height, width = numbers.shape
    out = QImage(numbers.tobytes(), width, height, width,
                 QImage.Format_Indexed8).copy()
    out.setColorTable(list(colours))
    return out


def repainted(picture, colours):
    """A copy of an Indexed8 `picture` with other ARGB `colours`."""
    out = picture.copy()
    out.setColorTable(list(colours))
    return out


def recoloured(picture, change):
    """A copy of `picture` in other colours.  `change` takes a bytearray of
    blue, green, red, alpha and returns as many bytes: the colour table of an
    Indexed8 image, else the pixels, 32 bits each."""
    if picture.format() == QImage.Format_Indexed8:
        table = picture.colorTable()
        data = bytearray(np.array(table, '<u4').tobytes())
        out = picture.copy()
        out.setColorTable(np.frombuffer(bytes(change(data)), '<u4').tolist())
        return out
    if picture.depth() != 32:
        picture = picture.convertToFormat(QImage.Format_ARGB32)
    data = bytearray(bytes(picture.constBits()))
    return QImage(bytes(change(data)), picture.width(), picture.height(),
                  picture.bytesPerLine(), picture.format()).copy()
