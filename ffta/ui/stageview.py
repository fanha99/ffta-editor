#!/usr/bin/env python3
"""The picture of a Stage (ffta/scene/stage.py): the map and who stands on it,
as the 240x160 screen shows them.

    python -m ffta.ui.stageview EVENT FRAME out.png

The screen is the map picture from the camera's position on.  A unit's
position is 4 pixels under the middle of its tile; its frames place their
pieces from there.  Standing, it holds the second frame of its action.
`animate` n shows action 2n, or 2n + 1 from behind, once or in a loop;
`set_animation` holds one picture of it.  A walk is animation 1; following a
path the legs move in the standing action.  The pictures of animations 0, 3, 4
and 32 hold the shadow; under any other it is an object of its own, on the
ground.  A piece of a unit (one OAM object)
is drawn behind the map's props where a clipping cell it covers belongs to a
higher tile that is not behind the unit (docs/formats/maps.md).

Of the battle animations (`clip*`) only 45 and 46 are drawn; `picture` is not.
"""
import os
import struct
import sys
from array import array

from PySide6.QtGui import QColor, QImage, QPainter

from ffta.core.rompath import take_rom
from ffta.field import mapdata
from ffta.gfx import sheets as sheetfile
from ffta.gfx import sprites
from ffta.scene import stage as scene
from ffta.ui import mapview, stageclip, stagebox, stagefx

WIDTH, HEIGHT = 240, 160
SIZE = mapview.SIZE             # the map picture, which wraps
# half widths of the rows of the shadow under a unit (tile 296) and of the
# wider one (297, 298), from 4 above its position down, in the second colour of
# its palette
SHADOW = (4, 7, 8, 8, 8, 7, 4)
LARGE_SHADOW = (3, 6, 8, 9, 9, 8, 6, 3)


class View:
    """Draws stages of one image; keeps what it has decoded.  A set whose
    sheet under `sheets` (ffta/gfx/sheets.py) was edited is drawn from it."""

    def __init__(self, rom, sheets=None):
        self.rom = rom
        self.folder, self.edited = sheets, {}
        self.problems = []              # sheets that cannot be used, and why
        self.bases = sprites.bases(rom)
        self.sets = sprites.sprite_sets(rom, self.bases)
        self.maps, self.poses, self.shadows = {}, {}, {}

    # ---- what to draw -------------------------------------------------------
    def _map(self, number):
        if number not in self.maps:
            data = mapdata.read_map(self.rom, number)
            clear = array('I', [0]) * 8
            layers = []                 # [Motion] of the ground and the props
            for layer in (1, 0):
                cells = mapview._Cells(data, (layer,), blank=clear)
                pixels = array('I', [0]) * (SIZE * SIZE)
                cells.draw(pixels, range(4096), cells.frames(0))
                layers.append(mapview.Motion(cells, pixels))
            sky = mapdata.sky_colours(self.rom, data['sky'][0])
            self.maps[number] = (layers[0], layers[1], sky,
                                 struct.unpack_from('<2048H', data['clip']))
        return self.maps[number]

    def look(self, stage, actor):
        """(sprite set, colours) of an actor, or None."""
        found = stage.sprite_set(actor)
        if found is None:
            return None
        number, bank, own = found
        if number >= len(self.sets):
            return None
        if own:
            table, index = self.bases['special_palettes'], own - 1
        elif bank <= 2:
            table, index = self.bases['palettes'], bank
        else:
            return None
        return number, (table, index)

    def pose(self, stage, actor, number, palette):
        """[(QImage, x, y)], one for each OAM object of the picture an actor
        shows now, x and y from its position."""
        move, pose = actor.motion, actor.pose
        if move is None and pose is None and (
                actor.id in scene.LIVELY_ACTORS
                or actor.job in scene.LIVELY_JOBS):
            pose = scene.Pose(0, actor.since, 0, 'loop')
        n = 1 if move is not None and move.walk else pose.n if pose else 0
        frames = self.frames(number, palette, n, actor.facing)
        if not frames:                  # the set has no such animation
            move = pose = None
            frames = self.frames(number, palette, 0, actor.facing)
        if not frames:
            return []
        if move is not None and move.walk and move.picture is not None:
            return frames[move.picture % len(frames)][1]
        if move is not None and (move.walk or move.paced and not pose):
            ticks = stage.frame - move.begin
            if move.hold:
                frames = [(move.hold, pieces) for _, pieces in frames]
            loop = True
        elif pose is None:              # standing: its second picture
            return frames[1 % len(frames)][1]
        elif pose.kind == 'still':
            return frames[pose.start % len(frames)][1]
        else:                           # it begins the frame after
            ticks = max(0, stage.frame - pose.begin - 1)
            loop = pose.kind == 'loop'
        if loop:
            ticks %= sum(duration for duration, _ in frames) or 1
        for duration, pieces in frames:
            if ticks < duration:
                break
            ticks -= duration
        return pieces

    def prop(self, stage, pose, facing):
        """The pieces of what some actors hold (func_0809836C, action 13)."""
        frames = self.frames(scene.PROP_SET,
                             (self.bases['palettes'], scene.PROP_PALETTE),
                             1, facing)
        ticks = max(0, stage.frame - pose.begin - 1)
        if frames and pose.kind == 'loop':
            ticks %= sum(duration for duration, _ in frames) or 1
        for duration, pieces in frames:
            if ticks < duration:
                return pieces
            ticks -= duration
        return frames[-1][1] if frames else []

    def frames(self, number, palette, n, facing):
        """[(duration, pieces)] of animation `n` of a sprite set."""
        key = number, palette, n, facing
        if key not in self.poses:
            self.poses[key] = self._frames(number, palette,
                                           scene.action_of(n, facing), facing)
        return self.poses[key]

    def _frames(self, number, palette, action, facing):
        rom, base = self.rom, sprites.BASE
        actions = self.sets[number]['actions']
        if action >= len(actions) or not actions[action]:
            action &= ~1                # no back view
        if action >= len(actions) or not actions[action]:
            return []
        sheet = self.sheet(number)
        if sheet:
            found = self._from_sheet(sheet, palette, action, facing)
            if found is not None:
                return found
        anim = actions[action]
        colours = [0] + [0xFF000000 | r << 16 | g << 8 | b for r, g, b in
                         sprites.palette(rom, *palette)[1:]]
        frames = []
        for f in range(sprites.u16(rom, anim)):
            record = anim + 4 + sprites.FRAME_REC * f - base
            command = rom[record + 9]
            if command == sprites.BLANK:
                frames.append((rom[record + 8], []))
                continue
            if command == sprites.EVENT:
                if frames:              # the picture before stays
                    frames[-1] = (frames[-1][0] + rom[record + 8],
                                  frames[-1][1])
                continue
            tiles, oam = struct.unpack_from('<2I', rom, record)
            tiles += self.bases['tiles']
            dx, dy = struct.unpack_from('<2h', rom, record + 0x0C)
            mirror = bool(rom[record + 0x11]) != bool(facing & 2)
            flip_y = bool(rom[record + 0x12])
            out = []
            for x, y, w, h, tile in sprites.frame_sprites(
                    rom, self.bases['oam'] + oam):
                y = y - 256 if y >= 128 else y
                pixels = array('I', [0]) * (w * h)
                for k in range(w // 8 * (h // 8)):
                    at = tiles - base + (tile + k) * 32
                    left, top = k % (w // 8) * 8, k // (w // 8) * 8
                    for n in range(64):
                        v = rom[at + n // 2] >> 4 * (n & 1) & 15
                        pixels[(top + n // 8) * w + left + n % 8] = colours[v]
                image = QImage(pixels.tobytes(), w, h,
                               QImage.Format_ARGB32).copy()
                x, y = x + dx, y + dy
                if mirror:
                    x = -x - w
                if rom[record + 0x11] or facing & 2 or flip_y:
                    image = image.mirrored(mirror, flip_y)
                out.append((image, x, y))
            frames.append((rom[record + 8], out))
        return frames

    def sheet(self, number):
        if self.folder and number not in self.edited:
            try:
                self.edited[number] = sheetfile.edited(
                    os.path.join(self.folder, '%03d' % number))
            except (ValueError, KeyError) as e:     # drawn from the ROM then
                self.edited[number] = None
                self.problems.append(str(e))
        return self.edited.get(number)

    def _from_sheet(self, sheet, palette, action, facing):
        """[(duration, pieces)] as `_frames` gives, a cell a piece.  The
        colours are the ROM's: an import keeps the numbers only."""
        meta, rows, _ = sheet
        row = next((r for r in meta['rows'] if r['action'] == action), None)
        if row is None:
            return None
        table = [0] + [0xFF000000 | r << 16 | g << 8 | b for r, g, b in
                       sprites.palette(self.rom, *palette)[1:]]
        table += [0] * (256 - len(table))
        width, height = meta['cell']
        x, y = -meta['anchor'][0], -meta['anchor'][1]
        if facing & 2:
            x = -x - width
        frames = []
        for frame in row['frames']:
            pieces = []
            if frame['cell']:
                column, line = frame['cell']
                pixels = array('I', (
                    table[v] for r in rows[line * height:(line + 1) * height]
                    for v in r[column * width:(column + 1) * width]))
                image = QImage(pixels.tobytes(), width, height,
                               QImage.Format_ARGB32).copy()
                if facing & 2:
                    image = image.mirrored(True, False)
                pieces.append((image, x, y))
            frames.append((frame['duration'], pieces))
        return frames

    def shadow(self, palette, rows):
        if (palette, rows) not in self.shadows:
            r, g, b = sprites.palette(self.rom, *palette)[1]
            middle = max(rows)
            image = QImage(2 * middle, len(rows), QImage.Format_ARGB32)
            image.fill(0)
            for row, half in enumerate(rows):
                for column in range(middle - half, middle + half):
                    image.setPixel(column, row,
                                   0xFF000000 | r << 16 | g << 8 | b)
            self.shadows[palette, rows] = image
        return self.shadows[palette, rows]

    # ---- drawing ------------------------------------------------------------
    @staticmethod
    def hidden(clip, unit, left, top, width, height):
        """Whether the props cover the object at this place on the map."""
        x, y, level = unit
        for row in range(top // 8, (top + height - 1) // 8 + 1):
            for column in range(left // 16, (left + width - 1) // 16 + 1):
                value = clip[row % 64 * 32 + column % 32]
                if value and value >> 5 & 31 > level \
                        and (value & 31) + (value >> 10 & 31) >= x + y:
                    return True
        return False

    def pieces(self, stage, clip):
        """[(hidden, QImage, left, top)] of every unit, back to front, in
        places on the map picture."""
        units = []
        for actor in [*stage.extras, *stage.actors.values()]:
            look = None if actor.hidden else self.look(stage, actor)
            if look is None:
                continue
            x, y = actor.tile
            px, py = stage.spot(actor)
            units.append((py, px, (x, y, stage.level(actor)), actor, look))
        out = []
        for py, px, unit, actor, (number, palette) in sorted(
                units, key=lambda u: u[0]):
            solid = stagefx.opacity(stage, actor)
            if solid <= 0:
                continue
            pieces = self.pose(stage, actor, number, palette)
            pose = actor.pose
            if pose and pose.prop and actor.motion is None:
                pieces = pieces + self.prop(stage, pose, actor.facing)
            shadow = stage.shadow(actor)
            if shadow:                      # an object of its own, under
                rows = LARGE_SHADOW if stage.large_shadow(actor) else SHADOW
                image = stagefx.tinted(stage, actor,
                                       self.shadow(palette, rows))
                left, top = shadow[0] - image.width() // 2, shadow[1] - 4
                out.append((self.hidden(clip, (*unit[:2], shadow[2]), left,
                                        top, image.width(), image.height()),
                            faint(image, solid), left, top))
            pieces = [(stagefx.tinted(stage, actor, image), x, y)
                      for image, x, y in pieces]
            for image, x, y in pieces:
                left, top = px + x, py + y
                out.append((self.hidden(clip, unit, left, top, image.width(),
                                        image.height()),
                            faint(image, solid), left, top))
        return out

    def draw(self, stage):
        """The screen as a QImage."""
        screen = QImage(WIDTH, HEIGHT, QImage.Format_ARGB32)
        screen.fill(0xFF000000)
        if stage.map is None:
            return screen
        ground, props, sky, clip = self._map(stage.map)
        painter = QPainter(screen)
        shade = stageclip.shade(stage)
        for y, colour in enumerate(sky[:HEIGHT]):
            rgb = [(colour >> at & 31) << 3 for at in (0, 5, 10)]
            if shade:
                rgb = [shade[c] for c in rgb]
            painter.fillRect(0, y, WIDTH, 1, QColor(*rgb))
        dx, dy = stagefx.shake(stage)
        cx = (stage.camera[0] + dx) % SIZE
        cy = (stage.camera[1] + dy) % SIZE

        def layer(motion):
            motion.at(stage.frame - stage.map_since)    # water and lava move
            image = stageclip.shaded(motion.image, shade)
            for x in (-cx, SIZE - cx):
                for y in (-cy, SIZE - cy):
                    if x < WIDTH and y < HEIGHT:
                        painter.drawImage(x, y, image)

        pieces = self.pieces(stage, clip)

        def units(hidden):
            for behind, image, left, top in pieces:
                if behind == hidden:
                    x = (left - cx + SIZE // 2) % SIZE - SIZE // 2
                    y = (top - cy + SIZE // 2) % SIZE - SIZE // 2
                    painter.drawImage(x, y, image)

        layer(ground)
        units(True)
        layer(props)
        units(False)
        painter.end()
        # the game turns the fade off for a message
        screen = stagefx.banner(stagefx.weather(screen, stage), stage)
        return stagebox.paint(faded(screen, *stage.darkness()), stage)


def faint(image, solid):
    """`image` with `solid` of its opacity."""
    if solid >= 1:
        return image
    out = QImage(image.size(), QImage.Format_ARGB32)
    out.fill(0)
    painter = QPainter(out)
    painter.setOpacity(solid)
    painter.drawImage(0, 0, image)
    painter.end()
    return out


def faded(screen, white, by):
    """The screen `by`/16 of the way to black or white, as the console's
    brightness effect does it to each 5-bit channel."""
    if not by:
        return screen
    table = bytearray(256)
    for value in range(256):
        c = value >> 3
        c = c + ((31 - c) * by >> 4) if white else c - (c * by >> 4)
        table[value] = c << 3
    data = bytearray(bytes(screen.constBits()).translate(bytes(table)))
    data[3::4] = b'\xff' * (len(data) // 4)
    return QImage(bytes(data), WIDTH, HEIGHT, QImage.Format_ARGB32).copy()


def main(argv):
    rom_path, argv = take_rom(argv)
    if len(argv) != 3:
        print(__doc__)
        return 2
    with open(rom_path, 'rb') as f:
        rom = f.read()
    stage = scene.Stage.of_event(rom, int(argv[0]), tap=40)
    for _ in range(int(argv[1])):
        stage.step()
    View(stage.rom).draw(stage).save(argv[2])
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
