"""What FFTA Editor.exe runs.

`--self-check ROM REPORT` is for make_exe.py: without a window, make a
workspace, show every page, play a scene and a spell, and export it, then write
"ok" or the traceback to REPORT.
"""
import os
import sys
import tempfile
import traceback


def check_players(ws):
    """The parts that say nothing, or little, when the program lacks a file."""
    from PySide6.QtMultimedia import QAudioSink, QMediaDevices  # noqa: F401
    from ffta.gfx import banks
    from ffta.scene import preview
    from ffta.ui import spellview, stageplayer
    from ffta.ui.i18n import words

    if not banks.known():
        raise RuntimeError('no piece banks')
    player = stageplayer.StagePlayer(*preview.workspace_scene_data(ws, 1),
                                     'en')
    player.clock.stop()
    player.auto.setChecked(True)
    for _ in range(600):
        player.advance()
    player.draw()
    if player.stage.error or player.stage.frame < 600 \
            and not player.stage.over:
        raise RuntimeError('the scene stops: %s' % player.stage.error)
    if not QMediaDevices.defaultAudioOutput().isNull() \
            and player.sound.sink is None:
        raise RuntimeError('no sound')
    player.close()
    view = spellview.SpellView(ws, 24, words('en'))
    view.load()
    if not view.frames:
        raise RuntimeError('no spell: %s' % view.status.text())
    view.close()


def self_check(rom):
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    from PySide6.QtWidgets import QApplication
    from ffta import workspace
    from ffta.ui.app import PAGES, Window

    app = QApplication([])

    class Checked(Window):
        def fail(self, text):
            raise RuntimeError(text)

    with tempfile.TemporaryDirectory() as temp:
        folder = os.path.join(temp, 'ws')
        workspace.create(rom, folder)
        window = Checked(settings=False)
        window.load(folder)
        for page in PAGES:
            window.show_table(page)
        app.processEvents()
        check_players(window.ws)
        window.ws.export('stats')
        window.checked()
        workspace.write_build(window.ws)
        window.close()


def open_outside():
    """Files and folders are opened with the system's programs, which must
    not load the libraries in this one."""
    from PySide6.QtGui import QDesktopServices
    from ffta import workspace
    real = QDesktopServices.openUrl

    def opened(url):
        with workspace.outside_environment():
            return real(url)
    QDesktopServices.openUrl = opened


def main(argv):
    if argv[:1] == ['--play-scene']:
        from ffta.ui.player import main as player
        return player(argv[1:])
    if argv[:1] != ['--self-check']:
        open_outside()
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
