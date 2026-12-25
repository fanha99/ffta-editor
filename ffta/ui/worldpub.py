"""The picture of a keeper's room in a town, the pub
(ffta.gamedata.worldpub) or the card keeper (worldcards): the room as the
scene player draws the event that sets it up, the windows over it, and the
scene player's box for what the keeper says or asks."""
from types import SimpleNamespace

from PySide6.QtGui import QImage, QPainter

from ffta.gamedata import worldpub, worldview
from ffta.pic import bgr
from ffta.scene import boxtext, clan, stage as scene
from ffta.ui import stagebox, stageview

STEPS = 600
PREVIEW_ANCHOR = 184, 100
BOX_CORNER = 0x82


class Room:
    def __init__(self, world, data, rules=worldpub):
        """`data` is what the scene player reads of the same workspace
        (ffta.scene.built); `rules` the module of the place (worldpub or
        worldcards)."""
        self.world, self.data, self.rules = world, data, rules
        self.event, = world.screen[rules.EVENT]
        self.stage = scene.Stage(self.data, self.data.script(self.event))
        self.stage.event = self.event
        for _ in range(STEPS):
            if self.stage.over:
                break
            self.stage.step()
        if self.stage.error:
            raise ValueError(self.stage.error)
        picture = stageview.View(self.data).draw(self.stage).convertToFormat(
            QImage.Format_RGB888)
        self.backdrop = []
        for y in range(worldview.H):
            line = bytes(picture.constScanLine(y))
            self.backdrop.append([
                line[x] >> 3 | line[x + 1] >> 3 << 5 | line[x + 2] >> 3 << 10
                for x in range(0, 3 * worldview.W, 3)])

    def draw(self, state, members=()):
        """The room of `state` as a 240 x 160 QImage."""
        over = self.rules.layers(self.world, state, members)
        rows = worldpub.compose(self.world, over, self.backdrop)
        data = bytearray()
        for row in rows:
            for colour in row:
                data += bytes(bgr.rgb(colour))
        image = QImage(bytes(data), worldview.W, worldview.H,
                       3 * worldview.W, QImage.Format_RGB888) \
            .convertToFormat(QImage.Format_ARGB32)
        if over.preview is not None:
            self._preview(image, *over.preview)
        if over.say is not None:
            self._speech(image, over.say, over.say_page,
                         getattr(over, 'answer', None))
        return image

    def _preview(self, image, member, animation):
        found = clan.sprite(self.data, member)
        if found is None:
            return
        number, bank, own = found
        palette = (True, own - 1) if own else (False, bank)
        layers = stageview.View(self.data).frame_layers(number, palette,
                                                        animation, 0)
        x, y = PREVIEW_ANCHOR
        painter = QPainter(image)
        for frames in layers:
            if frames:
                for piece, left, top in frames[1 % len(frames)][1]:
                    painter.drawImage(x + left, y + top, piece)
        painter.end()

    def _speech(self, image, text, page, answer=None):
        """The keeper's box: stagebox's pieces, at the pub's size."""
        keeper, = self.world.screen[self.rules.KEEPER]
        column, row, cells, rows, text_column = self.world.screen['pub_box']
        stage = SimpleNamespace(
            message=(1, keeper, BOX_CORNER), find=self.stage.find,
            unit_job=self.stage.unit_job, data=self.data)
        box = QImage(worldview.W, worldview.H, QImage.Format_ARGB32)
        box.fill(0)
        stagebox._box(box, self.data, column, row, cells, rows,
                      left_round=True, right_round=False)
        pages = boxtext.layout(self.data, text)
        stagebox._text(box, self.data, pages[page],
                       text_column * 8, (row + 1) * 8 + 1,
                       stagebox._palette(self.data, 'box')[4:7], stagebox.LINE)
        if answer is not None and pages[page].dots:
            stagebox._cursor(
                box, self.data,
                SimpleNamespace(dots=[pages[page].dots[answer]]),
                text_column * 8, (row + 1) * 8 + 1, stagebox.LINE)
        if page + 1 < len(pages):
            stagebox._arrow(box, self.data, column * 8 + (cells + 2) * 4 - 4,
                            (row + rows - 1) * 8 + 10)
        stagebox._portrait(box, self.data, stagebox.face_of(stage),
                           row * 8 + 56, True)
        painter = QPainter(image)
        painter.drawImage(0, 0, box)
        painter.end()
