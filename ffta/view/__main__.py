"""The picture viewer (docs/design/picture-viewer.md):

    python -m ffta.view [ROM | WORKSPACE] [--language en|vi]

Without a path it opens the ROM in rom/ (or FFTA_ROM).  Nothing is written."""
import os
import sys

try:
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    from ffta.view.window import Window
except ModuleNotFoundError as e:
    if e.name not in ('PySide6', 'numpy'):
        raise
    sys.exit('the viewer needs PySide6 and numpy: '
             'pip install -r requirements-ui.txt')

from ffta.core.rompath import default_rom


def main(argv):
    argv = list(argv)
    language = None
    if '--language' in argv:
        i = argv.index('--language')
        language = argv[i + 1]
        del argv[i:i + 2]
    if len(argv) > 1 or argv and argv[0].startswith('-'):
        print(__doc__)
        return 2
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if language not in ('en', 'vi'):        # the editor's choice
        language = QSettings('FFTA Editor', 'FFTA Editor').value('language',
                                                                 'vi')
    window = Window(language)
    window.show()
    path = argv[0] if argv else default_rom()
    if os.path.exists(path):
        window.open(path)
    elif argv:
        print('there is no %s' % path)
        return 2
    return app.exec()


sys.exit(main(sys.argv[1:]))
