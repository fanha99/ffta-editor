#!/usr/bin/env python3
"""The picture of a Stage (ffta/scene/stage.py): the map and who stands on it,
as the 240x160 screen shows them.

    python -m ffta.ui.stageview EVENT FRAME out.png [--assets FOLDER]

With --assets everything drawn is read from that folder (extract_all writes
one), not from the ROM.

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

import numpy as np
from PySide6.QtGui import QColor, QImage, QPainter

from ffta.gfx import sprites
from ffta.gfx import sheets as sheetfile
from ffta.pic.bgr import rgb
from ffta.scene import assetdata, romdata
from ffta.scene import castfx
from ffta.scene import clipfx
from ffta.scene import flyfx
from ffta.scene import gleamfx
from ffta.scene import beamfx
from ffta.scene import greyfx
from ffta.scene import portalfx
from ffta.scene import swipefx
from ffta.scene import changefx
from ffta.scene import unitfx
from ffta.scene import usefx
from ffta.gfx.spells import scene as unit_effects
from ffta.gfx.spells.casting import Casting
from ffta.scene import stage as scene
from ffta.ui import mapview, qpic, stageclip, stagebox, stagefx

WIDTH, HEIGHT = 240, 160
SIZE = mapview.SIZE             # the map picture, which wraps


def _layers(data):
    """[Motion] of the ground and the props of a map."""
    clear = array('I', [0]) * 8
    layers = []
    for layer in (1, 0):
        cells = mapview._Cells(data, (layer,), blank=clear)
        pixels = array('I', [0]) * (SIZE * SIZE)
        cells.draw(pixels, range(4096), cells.frames(0))
        layers.append(mapview.Motion(cells, pixels))
    return layers


class View:
    """Draws stages of one image; keeps what it has decoded.  A set whose
    sheet under `sheets` (ffta/gfx/sheets.py) was edited is drawn from it."""

    def __init__(self, source, sheets=None):
        """`source` is a ROM image or an assetdata.AssetData."""
        self.data = romdata.of(source)
        self.folder, self.edited = sheets, {}
        self.problems = []              # sheets that cannot be used, and why
        self.maps, self.poses, self.shadows = {}, {}, {}
        self.recoloured = {}            # map: its layers in a hole's colours
        self.cast = None, None, None    # `clip 47`: its frames, made once
        self.painted = {}               # map: its layers as `clip 5` has them

    # ---- what to draw -------------------------------------------------------
    def _data(self, number, cleared, filled=()):
        """A map's data with the rectangles `cleared` of its props layer
        (left, top, right, bottom in cells) empty, and `filled` of its ground
        (the same and an entry) set to the entry, whose tile is made solid:
        every pixel 15, as `clip 5` does."""
        data = self.data.map_data(number)
        if not cleared and not filled:
            return data
        data = dict(data)
        cells = bytearray(data['layers'])
        tiles = bytearray(data['tiles'])
        for left, top, right, bottom, entry in filled:
            at = 32 * ((entry & 0x3FF) - data['tile_base'])
            tiles.extend(bytes(max(0, at + 32 - len(tiles))))
            tiles[at:at + 32] = b'\xff' * 32
            for y in range(top, bottom):
                for x in range(left, right):
                    struct.pack_into('<H', cells, (4096 + y * 64 + x) * 2,
                                     entry)
        data['tiles'] = bytes(tiles)
        for left, top, right, bottom in cleared:
            for y in range(top, min(bottom, 64)):
                for x in range(left, min(right, 64)):
                    cells[(y * 64 + x) * 2:(y * 64 + x) * 2 + 2] = bytes(2)
        data['layers'] = bytes(cells)
        return data

    def _map(self, number, cleared=()):
        if (number, cleared) not in self.maps:
            data = self._data(number, cleared)
            layers = _layers(data)
            sky = self.data.sky(data['sky'][0])
            self.maps[number, cleared] = (
                layers[0], layers[1], sky,
                struct.unpack_from('<2048H', data['clip']))
        return self.maps[number, cleared]

    def _recoloured(self, number, colours, cleared=(), filled=(),
                    own=False):
        """[Motion] of the ground and the props with every palette bank
        `colours` (entries 1..15).  `own`: the map itself after `clip 6`, not
        the window's copy: a bank the map has no colours in stays black, which
        shows in the cells `clip 5` filled."""
        key = number, cleared, filled, own and bool(filled)
        if key not in self.recoloured:
            data = dict(self._data(*key[:3]))
            banks = len(self.data.map_data(number)['palette']) // 32 \
                if key[3] else 16
            data['palette'] = struct.pack('<16H', 0, *colours) * banks \
                + bytes(32 * (16 - banks))
            self.recoloured[key] = _layers(data)
        return self.recoloured[key]

    def _painted(self, stage):
        """The ground and the props with the colours and cells `clip 5` set:
        drawn whole once, then the cells of the colour rows that changed."""
        filled = () if stage.filled_at else stage.filled
        key = stage.map, stage.cleared, filled
        palette = struct.pack('<256H', *stage.map_palette())
        if key not in self.painted:
            self.painted[key] = _layers(dict(self._data(*key),
                                             palette=palette))
        colours = mapview._colours(palette)
        for layer, motion in zip((1, 0), self.painted[key]):
            drawn = motion.cells
            rows = {i >> 4 for i, (a, b) in enumerate(zip(drawn.colours,
                                                          colours)) if a != b}
            if not rows:
                continue
            drawn.colours = colours
            again = [k for k, e in enumerate(
                drawn.entries[layer * 4096:(layer + 1) * 4096])
                if e and e >> 12 in rows]
            drawn.draw(motion.pixels, again, motion.shown)
            motion.image = mapview._image(motion.pixels)
        return self.painted[key]

    def look(self, stage, actor):
        """(sprite set, colours) of an actor, or None."""
        found = stage.sprite_set(actor)
        if found is None:
            return None
        number, bank, own = found
        if number >= self.data.set_count():
            return None
        if own:
            return number, (True, own - 1)
        return (number, (False, bank)) if bank <= 2 else None

    def pose(self, stage, actor, number, palette):
        """[(QImage, x, y)], one for each OAM object of the picture an actor
        shows now, x and y from its position."""
        move, pose = actor.motion, actor.pose
        if move is None and pose is None and (
                actor.id in scene.LIVELY_ACTORS
                or actor.job in scene.LIVELY_JOBS):
            pose = scene.Pose(0, actor.since, 0, 'loop')
        n = 1 if move is not None and move.walk else pose.n if pose else 0
        layers = self.frame_layers(number, palette, n, actor.facing)
        if not layers[0]:               # the set has no such animation
            move = pose = None
            layers = self.frame_layers(number, palette, 0, actor.facing)
        if not layers[0]:
            return []
        if move is None and pose and pose.weapon:
            number, bank, n = pose.weapon
            layers = self.frame_layers(number, (False, bank), n,
                                       actor.facing) + layers  # under it
        return [piece for frames in layers
                for piece in self.shown(stage, move, pose, frames)]

    def shown(self, stage, move, pose, frames):
        """The pieces of the frame of `frames` an actor shows now."""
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
            if pose.held:
                at, held = pose.held
                if ticks >= at:
                    ticks = max(at, ticks - held)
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
        frames = self.frames(scene.PROP_SET, (False, scene.PROP_PALETTE),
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
        return self.frame_layers(number, palette, n, facing)[0]

    def frame_layers(self, number, palette, n, facing):
        """The frames of animation `n` and of each layer drawn over it
        (func_08097704)."""
        key = number, palette, n, facing
        if key not in self.poses:
            action = scene.action_of(n, facing)
            actions = self.data.actions(number)
            if action >= len(actions) or not actions[action]:
                action &= ~1            # no back view
            self.poses[key] = [self._frames(number, palette, action, facing)]
            if self.poses[key][0]:
                self.poses[key] += [
                    self._frames(number, palette,
                                 action + sprites.LAYER * (k + 1), facing,
                                 records)
                    for k, records
                    in enumerate(self.data.layers(number, action))]
        return self.poses[key]

    def _colours(self, palette):
        """The 16 colours of a sprite palette as ARGB, the first clear."""
        return [0] + self._argb(self.data.sprite_palette(*palette)[1:])

    @staticmethod
    def _argb(colours):
        return [0xFF000000 | r << 16 | g << 8 | b
                for r, g, b in map(rgb, colours)]

    def _frames(self, number, palette, action, facing, records=None):
        if records is None:
            actions = self.data.actions(number)
            if action >= len(actions) or not actions[action]:
                return []
            records = actions[action]
        sheet = self.sheet(number)
        cells = sheet and self._cells(sheet, palette, action)
        colours = self._colours(palette)
        frames, shown = [], 0
        for command, duration, dx, dy, flip_x, flip_y, picture \
                in records:
            if command == sprites.EVENT:
                if frames:              # the picture before stays
                    frames[-1] = (frames[-1][0] + duration, frames[-1][1])
                continue
            cell = cells[0][shown] if cells and shown < len(cells[0]) \
                else None
            shown += 1
            if command == sprites.BLANK or picture is None \
                    or cells and cell is None:
                frames.append((duration, []))
                continue
            out = []
            for x, y, w, h, rows in self.data.pieces(number, picture):
                # a frame's flips turn each object about the unit's place,
                # its offset is added after; facing 2 and 3 mirror the whole
                if flip_x:
                    x = -x - w
                if flip_y:
                    y = -y - h
                x, y = x + dx, y + dy
                if cell is None:
                    image = qpic.image(np.frombuffer(b''.join(map(
                        bytes, rows)), np.uint8).reshape(h, w), colours)
                    if flip_x or flip_y:
                        image = image.mirrored(flip_x, flip_y)
                else:           # the cell has the flips and the offset
                    ax, ay = cells[1]
                    image = cell.copy(x + ax, y + ay, w, h)
                if facing & 2:
                    x = -x - w
                    image = image.mirrored(True, False)
                out.append((image, x, y))
            frames.append((duration, out))
        return frames

    def sheet(self, number):
        if self.folder and number not in self.edited:
            try:
                self.edited[number] = sheetfile.edited(
                    os.path.join(self.folder, '%03d' % number))
            except (ValueError, KeyError) as e:     # drawn as the game has it then
                self.edited[number] = None
                self.problems.append(str(e))
        return self.edited.get(number)

    def _cells(self, sheet, palette, action):
        """([QImage or None of each frame of an action in an edited sheet],
        anchor); None when the sheet has no such action.  The colours are the
        game's, unless the sheet has its own."""
        meta, rows, own = sheet
        row = next((r for r in meta['rows'] if r['action'] == action), None)
        if row is None:
            return None
        table = self._colours(palette) if own is None \
            else [0] + self._argb(own)
        table += [0] * (256 - len(table))
        width, height = meta['cell']
        cells = []
        for frame in row['frames']:
            image = None
            if frame['cell']:
                column, line = frame['cell']
                image = qpic.image(np.frombuffer(b''.join(
                    bytes(r[column * width:(column + 1) * width]) for r in
                    rows[line * height:(line + 1) * height]),
                    np.uint8).reshape(height, width), table)
            cells.append(image)
        return cells, meta['anchor']

    def shadow(self, palette, rows):
        if (palette, rows) not in self.shadows:
            middle = max(rows)
            numbers = np.zeros((len(rows), 2 * middle), np.uint8)
            for row, half in enumerate(rows):
                numbers[row, middle - half:middle + half] = 1
            self.shadows[palette, rows] = qpic.image(
                numbers, self._colours(palette))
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

    def pieces(self, stage, clip, without=()):
        """[(hidden, QImage, left, top)] of every unit, back to front, in
        places on the map picture."""
        units = []
        for actor in [*stage.extras, *stage.actors.values()]:
            look = None if actor.hidden or actor in without \
                else self.look(stage, actor)
            if look is None:
                continue
            x, y = actor.tile
            px, py = stage.spot(actor)
            units.append((py, px, (x, y, stage.level(actor)), actor, look))
        if stage.slid == stage.map_since:   # `clip 35..39`: nothing hides
            clip = bytes(len(clip)) if isinstance(clip, bytes) \
                else [0] * len(clip)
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
                rows = stage.n.shadow_large if stage.large_shadow(actor) \
                    else stage.n.shadow_rows
                image = stagefx.tinted(stage, actor,
                                       self.shadow(palette, rows))
                left, top = shadow[0] - image.width() // 2, shadow[1] - 4
                image = self.greyed(stage, actor, image)
                out.append((self.hidden(clip, (*unit[:2], shadow[2]), left,
                                        top, image.width(), image.height()),
                            faint(image, solid), left, top))
            pieces = [(self.greyed(stage, actor,
                                   stagefx.tinted(stage, actor, image)), x, y)
                      for image, x, y in pieces]
            add = self.flash(stage, actor)
            table = self.mixed(stage, actor)
            if add:
                table = bytes(min(31, (v >> 3) + add) << 3
                              for v in range(256))
            if table:
                pieces = [(stageclip.shaded(image, table), x, y)
                          for image, x, y in pieces]
            for image, x, y in pieces:
                left, top = px + x, py + y
                image = faint(image, solid)
                if actor.glow:
                    image = Blended(image, *actor.glow)
                out.append((self.hidden(clip, unit, left, top, image.width(),
                                        image.height()),
                            image, left, top))
        return out

    def greyed(self, stage, actor, image):
        """`image` of a unit that `clip 24..28` has grey."""
        if not stage.seal or actor not in stage.seal[2]:
            return image
        level = stage.seal[4].grey(stage.seal[2].index(actor),
                                   stage.frame - stage.seal[0])
        if not level:
            return image

        def change(data):                       # blue, green, red, alpha
            for i in range(0, len(data), 4):
                r, g, b = greyfx.greyed((data[i + 2] >> 3, data[i + 1] >> 3,
                                         data[i] >> 3), level,
                                        stage.n.grey_fade)
                data[i:i + 3] = b << 3, g << 3, r << 3
            return data

        return qpic.recoloured(image, change)

    def hole(self, stage):
        """(Portal, frames since it shows) on this frame, or None
        (ffta.scene.portalfx)."""
        if not stage.portal or stage.blank:
            return None
        n, begin = stage.portal
        made, k = portalfx.of(self.data), stage.frame - begin
        if not made or not 0 <= k < len(made.radii[n]):
            return None
        return made, k

    def opened(self, stage):
        """Where the map shows its other colours than the rest of it on
        this frame (ffta.scene.recolourfx), or None."""
        if not stage.show or stage.blank:
            return None
        begin, show, _ = stage.show
        if not hasattr(show, 'opened'):
            return None
        return show.opened(stage.frame - begin)

    def circle(self, stage):
        """(Portal for its colours, radius, whether they are inside) of
        `clip 24..28` on this frame, or None (ffta.scene.greyfx)."""
        if not stage.seal or stage.blank:
            return None
        found = stage.seal[4].circle(stage.frame - stage.seal[0])
        made = found and portalfx.of(self.data)
        return made and (made, *found)

    def effect(self, painter, stage, cx, cy):
        """The sparks of `clip 48` and `49` and the light they put on their
        unit (ffta.scene.clipfx)."""
        made = stage.effect and clipfx.of(self.data)
        if not made:
            return
        actor, begin, appear = stage.effect
        k = stage.frame - begin
        eva = made.eva(appear, k)
        look = self.look(stage, actor)
        if eva is None or look is None:
            return
        px, py = stage.spot(actor)
        x = (px - cx + SIZE // 2) % SIZE - SIZE // 2
        y = (py - cy + SIZE // 2) % SIZE - SIZE // 2
        for left, top, dots in made.sparks(appear, k, x, y):
            for i, j, rgb in dots:
                painter.fillRect(left + i, top + j, 1, 1, QColor(*rgb))
        # (top * eva + under * 16) >> 4, so what is added is cut to 5 bits
        table = bytes((v >> 3) * eva >> 4 << 3 for v in range(256))
        painter.setCompositionMode(QPainter.CompositionMode_Plus)
        for image, dx, dy in self.pose(stage, actor, *look):
            painter.drawImage(x + dx, y + dy, stageclip.shaded(image, table))
        painter.setCompositionMode(QPainter.CompositionMode_SourceOver)

    def flash(self, stage, actor):
        """What `clip 41` adds to the 5-bit colours of `actor` now."""
        if not stage.change or stage.change[0] != 41 \
                or stage.change[2][0] is not actor:
            return 0
        made = changefx.of(self.data)
        return made.added(stage.frame - stage.change[1])[0]

    def mixed(self, stage, actor):
        """The colour table an effect's file has on `actor` now, or None."""
        if not stage.show:
            return None
        begin, show, units = stage.show
        if not hasattr(show, 'tint') or not units or units[0] is not actor:
            return None
        mix = show.tint(stage.frame - begin)
        if not mix:
            return None
        level, steps, much, own, other = mix
        out = []
        for v in range(256):
            c = v >> 3
            peak = min(31, (c * own + other * much) // 16)
            out.append(c + int((peak - c) * level / steps) << 3)
        return bytes(out)

    def bursts(self, painter, stage, cx, cy):
        """The light over the units of `clip 40` (ffta.scene.changefx)."""
        if not stage.change or stage.change[0] != 40:
            return
        made = changefx.of(self.data)
        _, begin, actors = stage.change
        for actor, start in zip(actors, made.begins):
            k = stage.frame - begin - start
            if actor is None or not 0 <= k < made.length:
                continue
            px, py = stage.spot(actor)
            x = (px - cx + SIZE // 2) % SIZE - SIZE // 2
            y = (py - cy + SIZE // 2) % SIZE - SIZE // 2
            for left, top, dots in made.bursts(k, x, y):
                for i, j, rgb in dots:
                    painter.fillRect(left + i, top + j, 1, 1, QColor(*rgb))

    def flight(self, painter, stage):
        """The picture of the unit that `clip 14`, `15` and `18` fly to its
        place (ffta.scene.flyfx): the picture * eva + what is under it * evb,
        in sixteenths."""
        made = stage.flight and flyfx.of(self.data)
        if not made:
            return
        actor, begin, start, end = stage.flight
        k = stage.frame - begin
        look = self.look(stage, actor)
        if k < 0 or look is None:
            return
        x, y = made.place(start, end, k)
        eva, evb = made.weights(k)
        copy = {}
        for image, dx, dy in self.pose(stage, actor, *look):
            for j in range(image.height()):
                for i in range(image.width()):
                    colour = image.pixel(i, j)
                    at = x + dx + i, y + dy + j
                    if colour >> 24 and 0 <= at[0] < WIDTH \
                            and 0 <= at[1] < HEIGHT:
                        copy[at] = colour
        screen = painter.device()
        for (i, j), colour in copy.items():
            under = screen.pixel(i, j)
            painter.fillRect(i, j, 1, 1, QColor(*(
                min(31, ((under >> at + 3 & 31) * evb
                         + (colour >> at + 3 & 31) * eva) >> 4) << 3
                for at in (16, 8, 0))))

    def gleaming(self, stage):
        """(Gleam, actor, frames since its layer shows) on this frame, or
        None (ffta.scene.gleamfx)."""
        made = stage.gleam and gleamfx.of(self.data)
        if not made:
            return None
        actor, begin = stage.gleam
        k = stage.frame - begin - made.shown
        return (made, actor, k) if k >= 0 else None

    def gleam(self, screen, stage, cx, cy):
        """The turning light of `clip 22`: an affine layer, the picture * eva
        + what is under it * evb, in sixteenths."""
        found = self.gleaming(stage)
        if not found:
            return
        made, actor, k = found
        px, py = stage.spot(actor)
        x = (px - cx + SIZE // 2) % SIZE - SIZE // 2
        y = (py - cy + SIZE // 2) % SIZE - SIZE // 2
        matrix = made.matrix(k, x + made.offsets[actor.facing & 3],
                             y - stage.n.gleam_rise)
        if not matrix:
            return
        pa, pb, pc, pd, left, top = matrix
        cell, (eva, evb) = made.picture(k), made.weights(k)
        for j in range(HEIGHT):
            u, v = left + pb * j, top + pd * j
            for i in range(WIDTH):
                colour = made.pixel(cell, u >> 8, v >> 8)
                u, v = u + pa, v + pc
                if colour is not None:
                    under = screen.pixel(i, j)
                    screen.setPixel(i, j, 0xFF000000 | sum(
                        min(31, ((under >> at + 3 & 31) * evb
                                 + (colour >> bit & 31) * eva) >> 4) << at + 3
                        for at, bit in ((16, 0), (8, 5), (0, 10))))

    def beam(self, screen, stage, cx, cy, shade):
        """`screen` under the rays and the dissolve of `clip 19`
        (ffta.scene.beamfx)."""
        if not stage.beam:
            return screen
        begin, actor = stage.beam
        k = stage.frame - begin
        if not 0 <= k < stage.n.beam_length:
            return screen
        if self.cast[0] != stage.beam or self.cast[1] != shade:
            px, py = stage.spot(actor)
            made = beamfx.Beam(beamfx.image(self.data),
                               (px - cx + SIZE // 2) % SIZE - SIZE // 2,
                               (py - cy + SIZE // 2) % SIZE - SIZE // 2,
                               self.map_colours(stage, shade), stage.n)
            self.cast = stage.beam, shade, made, made.frames()
        made = self.cast[2]
        eva = made.weight(k)
        if eva:
            self.white_copy(screen, stage, actor, made.x, made.y, eva,
                            stage.n.beam_light, made.cut(k))
        return self.composed(screen, made.compose(self.cast[3][k],
                                                  pixels(screen)))

    def white_copy(self, screen, stage, actor, x, y, eva, light, cut):
        """Add onto `screen` the picture of `actor` at (x, y), `light`
        sixteenths towards white, `eva` sixteenths of it, but for the pixels
        `cut`."""
        look = self.look(stage, actor)
        if not look:
            return
        copy = {}
        for image, dx, dy in self.pose(stage, actor, *look):
            for j in range(image.height()):
                for i in range(image.width()):
                    colour = image.pixel(i, j)
                    at = x + dx + i, y + dy + j
                    if colour >> 24 and 0 <= at[0] < WIDTH \
                            and 0 <= at[1] < HEIGHT and at not in cut:
                        copy[at] = colour
        for (i, j), colour in copy.items():
            under, rgb = screen.pixel(i, j), 0xFF000000
            for at in (16, 8, 0):
                c = colour >> at + 3 & 31
                c += (31 - c) * light >> 4
                rgb |= min(31, (under >> at + 3 & 31)
                           + (c * eva >> 4)) << at + 3
            screen.setPixel(i, j, rgb)

    def risen(self, screen, stage, actor, x, y, dy, light, cut, rows):
        """The picture of `actor` at (x, y) as `clip 31` shows it: `dy` pixels
        up, its channels `light` of the way to white, but for the pixels
        `cut`; under it the shadow of half widths `rows`."""
        look = self.look(stage, actor)
        if not look:
            return
        shadow = rows and stage.shadow(actor)
        if shadow:
            image = self.shadow(look[1], rows)
            spot = stage.spot(actor)
            painter = QPainter(screen)
            painter.drawImage(x + shadow[0] - spot[0] - image.width() // 2,
                              y + shadow[1] - spot[1] - 4, image)
            painter.end()
        for image, dx, up in self.pose(stage, actor, *look):
            for j in range(image.height()):
                for i in range(image.width()):
                    colour = image.pixel(i, j)
                    at = x + dx + i, y + up + j - dy
                    if colour >> 24 and 0 <= at[0] < WIDTH \
                            and 0 <= at[1] < HEIGHT and at not in cut:
                        rgb = 0xFF000000
                        for shift in (16, 8, 0):
                            c = colour >> shift + 3 & 31
                            c += int((31 - c) * light)
                            rgb |= (c << 3 | c >> 2) << shift
                        screen.setPixel(*at, rgb)

    def show(self, screen, stage, cx, cy, shade):
        """`screen` under an effect played from its files
        (ffta.scene.shows)."""
        if not stage.show:
            return screen
        begin, show, units = stage.show
        k = stage.frame - begin
        if not 0 <= k < show.length:
            return screen
        if self.cast[0] != stage.show or self.cast[1] != shade:
            px, py = stage.spot(units[0]) if units else \
                getattr(show, 'place', (cx, cy))
            made = show.player((px - cx + SIZE // 2) % SIZE - SIZE // 2,
                               (py - cy + SIZE // 2) % SIZE - SIZE // 2,
                               self.map_colours(stage, shade))
            self.cast = stage.show, shade, *made
        if k >= len(self.cast[3]):
            return screen
        made = self.cast[2]
        risen = hasattr(made, 'risen') and made.risen(k)
        if risen:
            self.risen(screen, stage, units[0], made.x, made.y, *risen)
        copy = hasattr(made, 'copy') and made.copy(k)
        if copy:
            self.white_copy(screen, stage, units[0], made.x, made.y, *copy)
        return self.composed(screen, self.cast[2].compose(self.cast[3][k],
                                                          pixels(screen)))

    def casting(self, screen, stage, cx, cy, shade):
        """`screen` under the casting effect and Stop of `clip 47`
        (ffta.scene.castfx), or the casting of `clip 24..28`."""
        if stage.spell:
            return self.spelling(screen, stage, cx, cy, shade)
        if stage.seal:
            return self.sealing(screen, stage, cx, cy, shade)
        if stage.use:
            return self.using(screen, stage, cx, cy, shade)
        rom = stage.cast and castfx.of(self.data)
        if not rom:
            return screen
        begin, caster, targets, ready = stage.cast

        def place(actor):
            px, py = stage.spot(actor)
            return ((px - cx + SIZE // 2) % SIZE - SIZE // 2,
                    (py - cy + SIZE // 2) % SIZE - SIZE // 2)

        if self.cast[0] != stage.cast or self.cast[1] != shade:
            self.cast = stage.cast, shade, castfx.Cast(
                rom, place(caster), [place(a) for a in targets], ready,
                self.map_colours(stage, shade), stage.n)
        out = self.cast[2].compose(stage.frame - begin, pixels(screen))
        return self.composed(screen, out)

    def spelling(self, screen, stage, cx, cy, shade):
        """`screen` under the effect of `clip 29`, `33` or `34`
        (ffta.scene.unitfx)."""
        begin, unit, n, length = stage.spell[:4]
        k = stage.frame - begin
        if not 0 <= k < length:
            return screen
        if self.cast[0] != stage.spell or self.cast[1] != shade:
            px, py = stage.spot(unit)
            made = unit_effects.effect(
                unitfx.image(self.data), n,
                (px - cx + SIZE // 2) % SIZE - SIZE // 2,
                (py - cy + SIZE // 2) % SIZE - SIZE // 2,
                self.map_colours(stage, shade))
            self.cast = stage.spell, shade, made, made.frames()
        return self.composed(screen, self.cast[2].compose(self.cast[3][k],
                                                          pixels(screen)))

    def sealing(self, screen, stage, cx, cy, shade):
        begin, caster, _, ready, _ = stage.seal
        if self.cast[0] != stage.seal or self.cast[1] != shade:
            px, py = stage.spot(caster)
            made = Casting(self.data.effect_image(), greyfx.CASTING,
                           (px - cx + SIZE // 2) % SIZE - SIZE // 2,
                           (py - cy + SIZE // 2) % SIZE - SIZE // 2,
                           self.map_colours(stage, shade), (0, 0), ready)
            self.cast = stage.seal, shade, made, made.frames()
        k = stage.frame - begin - stage.n.grey_lead
        if not 0 <= k < len(self.cast[3]):
            return screen
        return self.composed(screen, self.cast[2].compose(self.cast[3][k],
                                                          pixels(screen)))

    def using(self, screen, stage, cx, cy, shade):
        """`screen` under the item, the particles and the Potion of `clip 50`
        (ffta.scene.usefx)."""
        begin, unit, times = stage.use
        made, k = usefx.of(self.data), stage.frame - begin
        px, py = stage.spot(unit)
        x = (px - cx + SIZE // 2) % SIZE - SIZE // 2
        y = (py - cy + SIZE // 2) % SIZE - SIZE // 2
        if times.burst <= k < times.burst + made.burst_frames:
            found = made.particles.burst(x, y).get(k - times.burst)
            if found:
                screen = self.composed(screen, made.particles.compose(
                    made.particles.frame(found), pixels(screen)))
        if usefx.item_shown(times, k):
            top = y - stage.n.item_lift - 8
            for i, j, colour in made.icon:
                at = x - 8 + i, top + j
                if 0 <= at[0] < WIDTH and 0 <= at[1] < HEIGHT:
                    screen.setPixel(*at, 0xFF000000 | sum(
                        (c & 0xF8) << s for c, s in zip(colour, (16, 8, 0))))
        if k >= times.potion:
            if self.cast[0] != stage.use or self.cast[1] != shade:
                potion = made.potion(x, y, self.map_colours(stage, shade))
                self.cast = stage.use, shade, potion, potion.frames()
            if k - times.potion < len(self.cast[3]):
                screen = self.composed(screen, self.cast[2].compose(
                    self.cast[3][k - times.potion], pixels(screen)))
        return screen

    def map_colours(self, stage, shade):
        """The map's 256 colours, as `clip 45` and `clip 5` left them."""
        colours = stage.map_palette()
        if stage.recoloured:
            colours = [0, *portalfx.of(self.data).colours] * 16
        if shade:
            colours = [sum((shade[(c >> at & 31) << 3] >> 3) << at
                           for at in (0, 5, 10)) for c in colours]
        return colours

    @staticmethod
    def composed(screen, out):
        if out is None:
            return screen
        return QImage(out, WIDTH, HEIGHT, WIDTH * 3,
                      QImage.Format_RGB888).convertToFormat(
                          QImage.Format_ARGB32)

    def draw(self, stage):
        """The screen as a QImage."""
        screen = QImage(WIDTH, HEIGHT, QImage.Format_ARGB32)
        screen.fill(0xFF000000)
        if stage.map is None:
            return screen
        ground, props, sky, clip = self._map(stage.map, stage.cleared)
        if stage.painted:
            ground, props = self._painted(stage)
        painter = QPainter(screen)
        shade = stageclip.shade(stage)
        black = stage.curtain()         # `clip 35..44`
        if black:
            table = bytes((v >> 3) - ((v >> 3) * black >> 4) << 3
                          for v in range(256))
            shade = shade.translate(table) if shade else table
        if stage.flat_sky is not None and stage.frame >= stage.flat_sky:
            sky = sky[:1] * HEIGHT          # the backdrop alone

        def backdrop(painter):
            for y, colour in enumerate(() if stage.blank else sky[:HEIGHT]):
                rgb = [(colour >> at & 31) << 3 for at in (0, 5, 10)]
                if shade:
                    rgb = [shade[c] for c in rgb]
                painter.fillRect(0, y, WIDTH, 1, QColor(*rgb))

        backdrop(painter)
        dx, dy = stagefx.shake(stage)
        cx = (stage.camera[0] + dx) % SIZE
        cy = (stage.camera[1] + dy) % SIZE

        gleam = self.gleaming(stage)    # `clip 22` whitens the map
        lit = shade
        if gleam:
            add = gleam[0].added(gleam[2])
            if any(add):        # one amount on the three channels, added to
                lit = bytes(min(31, (v >> 3) + add[0]) << 3     # the colours
                            for v in range(256))    # as `clip 45` left them
                if shade:
                    lit = shade.translate(lit)

        def layer(painter, motion):
            motion.at(stage.frame - stage.map_since)    # water and lava move
            image = stageclip.shaded(motion.image, lit)
            if swipe:
                return swiped(painter, image, swipe, cy)
            for x in (-cx, SIZE - cx):
                for y in (-cy, SIZE - cy):
                    if x < WIDTH and y < HEIGHT:
                        painter.drawImage(x, y, image)

        pieces = self.pieces(stage, clip)
        swipe = None
        if stage.swipe and stage.frame >= stage.swipe[1] - 1:
            n, begin, x = stage.swipe
            swipe = swipefx.lines(n in swipefx.IN, x, stage.frame - begin,
                                  stage.n)

        fade = 16                   # `clip 9` takes the units away
        if stage.show and hasattr(stage.show[1], 'fade'):
            fade = stage.show[1].fade(stage.frame - stage.show[0])

        def units(painter, hidden, pieces):
            for behind, image, left, top in pieces:
                if behind == hidden:
                    x = (left - cx + SIZE // 2) % SIZE - SIZE // 2
                    y = (top - cy + SIZE // 2) % SIZE - SIZE // 2
                    painter.setOpacity(fade / 16)
                    if isinstance(image, Blended):
                        image.paint(painter, x, y)
                    else:
                        painter.drawImage(x, y, image)
                    painter.setOpacity(1)

        shown = stage.layers and not stage.blank

        def view(painter, ground, props, pieces=pieces):
            if shown:
                layer(painter, ground)
            units(painter, True, pieces)
            if shown:
                layer(painter, props)
            units(painter, False, pieces)

        opened = self.opened(stage)     # `clip 6` and `7`
        usual = ground, props
        if stage.recoloured:
            ground, props = self._recoloured(
                stage.map, portalfx.of(self.data).colours, stage.cleared,
                stage.filled, own=True)
        circle = self.circle(stage)     # `clip 24..28`
        if opened:
            rows, dots = opened
            view(painter, ground, props)
            image = QImage(screen.size(), QImage.Format_ARGB32)
            painter.end()
            painter = QPainter(image)
            backdrop(painter)
            view(painter, *(usual if stage.recoloured else self._recoloured(
                stage.map, portalfx.of(self.data).colours, stage.cleared,
                stage.filled)))
            painter.end()
            painter = QPainter(screen)
            for y, (left, right) in rows.items():
                painter.drawImage(left, y, image, left, y, right - left, 1)
            for x, y in dots:
                if 0 <= x < WIDTH and 0 <= y < HEIGHT:
                    painter.drawImage(x, y, image, x, y, 1, 1)
        elif circle:
            made, radius, inside = circle
            base, other = (ground, props), self._recoloured(
                stage.map, made.colours, stage.cleared, stage.filled)
            if not inside:
                base, other = other, base
            # while the circle grows, the map is over the units it greys
            view(painter, *base, self.pieces(stage, clip, stage.seal[2])
                 if inside else pieces)
            rows = portalfx.circle(stage.n.grey_x, stage.n.grey_y,
                                        radius) if radius else {}
            if rows:
                image = QImage(screen.size(), QImage.Format_ARGB32)
                painter.end()
                painter = QPainter(image)
                backdrop(painter)
                view(painter, *other)
                painter.end()
                painter = QPainter(screen)
                for y, (left, right) in rows.items():
                    painter.drawImage(left, y, image, left, y, right - left, 1)
        else:
            view(painter, ground, props)
        hole = self.hole(stage)
        if hole:                        # `clip 12` and `13`
            made, k = hole
            lines = made.wave(k, self.data.sines())
            waved = [waving(m, stage.frame - stage.map_since, shade,
                            cx, cy, lines)
                     for m in self._recoloured(stage.map, made.colours,
                                                stage.cleared, stage.filled)]
            inside = QImage(screen.size(), QImage.Format_ARGB32)
            painter.end()
            painter = QPainter(inside)
            backdrop(painter)
            for behind, image in zip((True, False), waved):
                if shown:
                    painter.drawImage(0, 0, image)
                units(painter, behind, pieces)
            painter.end()
            painter = QPainter(screen)
            for y, (left, right) in made.window(stage.portal[0], k).items():
                painter.drawImage(left, y, inside, left, y, right - left, 1)
        self.effect(painter, stage, cx, cy)
        self.flight(painter, stage)
        self.bursts(painter, stage, cx, cy)
        painter.end()
        self.gleam(screen, stage, cx, cy)
        screen = self.casting(screen, stage, cx, cy, shade)
        screen = self.beam(screen, stage, cx, cy, shade)
        screen = self.show(screen, stage, cx, cy, shade)
        # the game turns the fade off for a message
        screen = stagefx.banner(stagefx.weather(screen, stage), stage)
        eva = stagefx.card_shown(stage)
        if eva is None:
            if not (stage.show and getattr(stage.show[1], 'own_light',
                                           False)):
                screen = faded(screen, *stage.darkness())
        else:
            stagefx.card(screen, stage, eva)
        return finished(stagebox.paint(screen, stage))


def finished(screen):
    """`screen` with every colour byte as the console shows its 5 bits, v ->
    (v >> 3) << 3 | v >> 5, in place: the effects work on v >> 3 and leave the
    low bits as they fall."""
    words = np.frombuffer(screen.bits(), np.uint32)
    top = words & 0x00F8F8F8
    words[:] = words & 0xFF000000 | top | top >> 5 & 0x00070707
    return screen


def pixels(screen):
    """Rows of (r, g, b) of a screen."""
    bits = bytes(screen.constBits())            # blue, green, red, alpha
    return [[(bits[i + 2], bits[i + 1], bits[i])
             for i in range(y * WIDTH * 4, (y + 1) * WIDTH * 4, 4)]
            for y in range(HEIGHT)]


def swiped(painter, image, lines, cy):
    """The screen's part of a map layer whose line y is scrolled to
    `lines[y][0]` and shows nothing from `lines[y][1]` to `lines[y][2]`."""
    for y, (x, left, right) in enumerate(lines):
        row = (cy + y) % SIZE
        for start, end in ((0, left), (right, WIDTH)):
            while start < end:
                column = (x + start) % SIZE
                width = min(end - start, SIZE - column)
                painter.drawImage(start, y, image, column, row, width, 1)
                start += width


def waving(motion, ticks, shade, cx, cy, lines):
    """The screen's part of a map layer at (cx, cy), screen line y read
    `lines[y]` lines lower."""
    motion.at(ticks)
    image = stageclip.shaded(motion.image, shade)
    out = QImage(WIDTH, HEIGHT, QImage.Format_ARGB32)
    out.fill(0)
    painter = QPainter(out)
    for y, more in enumerate(lines):
        row = (cy + y + more) % SIZE
        for x in (-cx, SIZE - cx):
            if x < WIDTH:
                painter.drawImage(x, y, image, 0, row, SIZE, 1)
    painter.end()
    return out


class Blended:
    """An object drawn with the console's alpha blend: `eva` sixteenths of it
    over `evb` sixteenths of what is under it, the two added."""

    def __init__(self, image, eva, evb):
        self.image, self.eva, self.evb = image, eva, evb

    def width(self):
        return self.image.width()

    def height(self):
        return self.image.height()

    def paint(self, painter, left, top):
        def black(opacity):             # the object's shape, that solid
            out = self.image.convertToFormat(QImage.Format_ARGB32)
            over = QPainter(out)
            over.setCompositionMode(QPainter.CompositionMode_SourceIn)
            over.fillRect(out.rect(), QColor(0, 0, 0, opacity))
            over.end()
            return out

        painter.drawImage(left, top, black(255 * (16 - self.evb) // 16))
        light = self.image.convertToFormat(QImage.Format_ARGB32)
        over = QPainter(light)
        over.drawImage(0, 0, black(255 * (16 - self.eva) // 16))
        over.end()
        painter.setCompositionMode(QPainter.CompositionMode_Plus)
        painter.drawImage(left, top, light)
        painter.setCompositionMode(QPainter.CompositionMode_SourceOver)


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
    source, argv = assetdata.take_source(argv)
    if len(argv) != 3:
        print(__doc__)
        return 2
    stage = scene.Stage.of_event(source, int(argv[0]), tap=40)
    for _ in range(int(argv[1])):
        stage.step()
    View(stage.data).draw(stage).save(argv[2])
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
