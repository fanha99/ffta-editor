"""The picture of the pub (ffta.gamedata.worldpub): the room as the scene
player draws the event that sets it up, the windows over it, and the scene
player's box for what the keeper says or asks."""
from types import SimpleNamespace

from PySide6.QtGui import QImage, QPainter

from ffta.gamedata import worldpub, worldview
from ffta.pic import bgr
from ffta.scene import assetdata, boxtext, stage as scene
from ffta.ui import stagebox, stageview

STEPS = 600                 # frames a room's event gets to finish
BOX_CORNER = 0x82           # right of the top: the keeper's portrait there


class _Data(assetdata.AssetData):
    def __init__(self, files):
        super().__init__(files.folder)
        self.files = files

    def map_data(self, number):
        self.files.complete('maps/%03d' % number)
        return super().map_data(number)


class Room:
    def __init__(self, world):
        self.world = world
        self.data = _Data(world.files)
        self.event, = world.screen['pub_event']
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
        """The pub of `state` as a 240 x 160 QImage."""
        over = worldpub.layers(self.world, state, members)
        rows = worldpub.compose(self.world, over, self.backdrop)
        data = bytearray()
        for row in rows:
            for colour in row:
                data += bytes(bgr.rgb(colour))
        image = QImage(bytes(data), worldview.W, worldview.H,
                       3 * worldview.W, QImage.Format_RGB888) \
            .convertToFormat(QImage.Format_ARGB32)
        if over.say is not None:
            self._speech(image, over.say)
        return image

    def _speech(self, image, text):
        """The keeper's box: stagebox's pieces, at the pub's size."""
        keeper, = self.world.screen['pub_keeper']
        column, row, cells, rows, text_column = self.world.screen['pub_box']
        stage = SimpleNamespace(
            message=(1, keeper, BOX_CORNER), find=self.stage.find,
            unit_job=self.stage.unit_job, data=self.data)
        box = QImage(worldview.W, worldview.H, QImage.Format_ARGB32)
        box.fill(0)
        stagebox._box(box, self.data, column, row, cells, rows,
                      left_round=True, right_round=False)
        stagebox._text(box, self.data, boxtext.layout(self.data, text)[0],
                       text_column * 8, (row + 1) * 8 + 1,
                       stagebox._palette(self.data, 'box')[4:7], stagebox.LINE)
        stagebox._portrait(box, self.data, stagebox.face_of(stage),
                           row * 8 + 56, True)
        painter = QPainter(image)
        painter.drawImage(0, 0, box)
        painter.end()
