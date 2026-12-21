"""What FFTA Editor.exe runs.

`--self-check ROM REPORT` is for make_exe.py: without a window, make a
workspace, show every page and export it, then write "ok" or the traceback to
REPORT.
"""
import os
import sys
import tempfile
import traceback


def self_check(rom):
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    from PySide6.QtWidgets import QApplication
    from ffta import workspace
    from ffta.ui.app import PAGES, Window

    app = QApplication([])

    class Checked(Window):
        def fail(self, text):           # a message box would wait for ever
            raise RuntimeError(text)

    with tempfile.TemporaryDirectory() as temp:
        folder = os.path.join(temp, 'ws')
        workspace.create(rom, folder)
        window = Checked(settings=False)
        window.load(folder)
        for page in PAGES:
            window.show_table(page)
        app.processEvents()
        window.checked()
        workspace.write_build(window.ws)
        window.close()


def main(argv):
    if argv[:1] == ['--play-scene']:
        from ffta.ui.player import main as player
        return player(argv[1:])
    if argv[:1] != ['--self-check']:
        from ffta.ui.app import main as window
        return window(argv)
    rom, report = argv[1:]
    try:
        self_check(rom)
        result, code = 'ok', 0
    except BaseException:
        result, code = traceback.format_exc(), 1
    with open(report, 'w', encoding='utf-8') as f:
        f.write(result)
    return code


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
