#!/usr/bin/env python3
"""ffta/scene/wsdata.py: the quick view of a workspace without a build, set
against the same player on the image the build makes.

    python tests/review_test.py

Makes a workspace (about 90 s), edits most kinds of file in it and builds it.
"""
import json
import os
import shutil
import struct
import time

import testlib as t
from ffta.gfx import spritewrite
from ffta import workspace
from ffta.core.arcfmt import A7Archive
from ffta.field import bglayer, mapdata, terrain
from ffta.gamedata import specials
from ffta.gfx import portraits, sheets
from ffta.gfx.screens_gba import read_indexed, write_indexed
from ffta.gfx.spells import effect
from ffta.scene import clipfx, preview, romdata, stage
from ffta.sound import mixer

B = 0x08000000


class Built(romdata.RomData):
    """RomData of a built image, following the tables a build moves (RomData
    reads these where the shipped game has them)."""

    def _moved(self, name, value, module, call):
        old = getattr(module, name)
        setattr(module, name, value)
        try:
            return call()
        finally:
            setattr(module, name, old)

    def portrait(self, number):
        return self._moved('PORTRAITS', self._u32(0x080CB828), portraits,
                           lambda: super(Built, self).portrait(number))

    def map_data(self, number):
        table = self._u32(0x0801A058)
        call = lambda: super(Built, self).map_data(number)
        for module, name, value in ((mapdata, 'COUNT', 255),
                                    (mapdata, 'TABLE', table),
                                    (bglayer, 'TOFF', table - B),
                                    (terrain, 'TOFF', table - B)):
            call = (lambda m, n, v, c: lambda: self._moved(n, v, m, c))(
                module, name, value, call)
        return call()

    def terrain(self, number):
        return self._moved('TOFF', self._u32(0x0801A058) - B, terrain,
                           lambda: super(Built, self).terrain(number))

    def job(self, number):
        def read():
            return self._moved('JOB_COUNT', 117, portraits, lambda: super(
                Built, self).job(number))
        return self._moved('JOBS', self._u32(0x080C8598), portraits, read)


def edit(path, old, new, count=1):
    with open(path, encoding='utf-8') as f:
        text = f.read()
    assert old in text, (path, old)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text.replace(old, new, count))


def tsv(path, find, values, append=None):
    """Set `values` in the row whose first cells are `find`; `append` adds a
    row copied from it."""
    with open(path, encoding='utf-8') as f:
        lines = f.read().split('\n')
    head = lines[0].split('\t')
    for n, line in enumerate(lines[1:], 1):
        cells = line.split('\t')
        if cells[:len(find)] == [str(v) for v in find]:
            row = dict(zip(head, cells))
            row.update({k: str(v) for k, v in values.items()})
            line = '\t'.join(row[k] for k in head)
            if append is None:
                lines[n] = line
            else:
                row.update({k: str(v) for k, v in append.items()})
                lines.insert(len(lines) - 1,
                             '\t'.join(row.get(k, '') for k in head))
            break
    else:
        raise AssertionError((path, find))
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(lines))


def repaint(path, area, colour):
    """Paint the drawn pixels of `path` inside `area` (x0, y0, x1, y1)."""
    rows, pal = read_indexed(path)
    rows = [list(r) for r in rows]
    x0, y0, x1, y1 = area
    for row in rows[y0:y1]:
        row[x0:x1] = [colour if v else 0 for v in row[x0:x1]]
    write_indexed(path, rows, pal, transparent=[0])


def recolour(path):
    """The same picture in colours of its own."""
    rows, pal = read_indexed(path)
    write_indexed(path, rows, [(b, r, g) for r, g, b in pal], transparent=[0])


def apply_edits(ws):
    at = ws.at
    # dialogue, script
    edit(at('dialogue.txt'), '[story 1:0 ', '[story 1:0 ', 1)
    with open(at('dialogue.txt'), encoding='utf-8') as f:
        lines = f.read().split('\n')
    head = next(i for i, x in enumerate(lines) if x.startswith('[story 1:0 '))
    lines[head + 1] = 'Edited line, longer than it was.@n' + lines[head + 1]
    with open(at('dialogue.txt'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(lines))
    with open(at('scripts.txt'), encoding='utf-8') as f:
        text = f.read()
    start = text.index('[script 2:0 ')
    body = text.index('\n', start) + 1
    with open(at('scripts.txt'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(text[:body] + 'wait 45\n' + text[body:])
    # a map: pixels, ground, a layer; a deleted file means unchanged
    repaint(at('maps/001/tiles.png'), (0, 0, 128, 48), 3)
    with open(at('maps/001/terrain.tsv')) as f:
        rows = [line.split('\t') for line in f.read().split('\n') if line]
    for row in rows[:8]:
        row[:] = ['%d/%s' % (int(c.split('/')[0]) + 1, c.split('/')[1])
                  for c in row]
    with open(at('maps/001/terrain.tsv'), 'w', newline='\n') as f:
        f.write(''.join('\t'.join(r) + '\n' for r in rows))
    os.remove(at('maps/001/layer1.tsv'))
    # a new map, on an encounter
    shutil.copytree(at('maps/001'), at('maps/newa'))
    shutil.copy(os.path.join(ws.original, 'maps', '001', 'layer1.tsv'),
                at('maps/newa/layer1.tsv'))
    repaint(at('maps/newa/tiles.png'), (0, 48, 128, 96), 5)
    # units: one moved, one added, a battle's deployment tiles
    tsv(at('units/units.tsv'), (31, 0), {'x': 3, 'y': 3})
    with open(at('units/units.tsv'), encoding='utf-8') as f:
        own = [x for x in f.read().split('\n') if x.startswith('31\t')]
    tsv(at('units/units.tsv'), (31, 0), {},
        append={'unit': len(own), 'x': 8, 'y': 8})
    # sprites: a sheet in colours of its own, single pictures put into the
    # folder of a second set, the sheet of a third
    path = at('sprites/056/sheet.png')
    repaint(path, (0, 0, 10000, 14), 2)
    recolour(path)
    spritewrite.export(t.rom(), 57, at('pictures'))
    for name in os.listdir(at('pictures')):
        if name.endswith('.png'):
            repaint(at('pictures/' + name), (0, 0, 64, 12), 2)
            shutil.copy(at('pictures/' + name), at('sprites/057/' + name))
    shutil.rmtree(at('pictures'))
    path = at('sprites/058/sheet.png')
    repaint(path, (0, 0, 10000, 14), 3)
    # a portrait repainted, another in colours of its own
    repaint(at('portraits/portrait056.png'), (0, 0, 200, 20), 7)
    recolour(at('portraits/portrait057.png'))
    # a new set, a special unit and a job that are new, a name
    spritewrite.export(t.rom(), 46, at('hero'))
    for name in os.listdir(at('hero')):
        if name.endswith('.png'):
            repaint(at('hero/' + name), (0, 10, 64, 20), 4)
            recolour(at('hero/' + name))    # special 95 gets its own palette
    tsv(at('stats/specials.tsv'), (2,), {}, append={'id': 95, 'sprite': 248})
    tsv(at('stats/jobs.tsv'), (2,), {})
    with open(at('stats/jobs.tsv'), encoding='utf-8') as f:
        lines = f.read().rstrip('\n').split('\n')
    head = lines[0].split('\t') + ['copy']
    lines = ['\t'.join(head)] + [x + '\t' for x in lines[1:]]
    new = dict.fromkeys(head, '')
    new.update(id='116', copy='2', sprite='44')
    lines.append('\t'.join(new[k] for k in head))
    with open(at('stats/jobs.tsv'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(lines) + '\n')
    tsv(at('stats/specials.tsv'), (8,), {'job': 116, 'sprite': 45})
    tsv(at('names/characters.tsv'), (2,), {'text': 'Renamed'})
    # a song over another, and every spell colour turned
    songs = sorted(os.listdir(at('music')))
    shutil.copyfile(at('music/' + songs[1]), at('music/' + songs[0]))
    with open(at('spells/palettes.tsv'), encoding='utf-8') as f:
        lines = f.read().split('\n')
    lines = [x + ('\thue' if i == 0 else '\t90') if x else x
             for i, x in enumerate(lines)]
    with open(at('spells/palettes.tsv'), 'w', encoding='utf-8',
              newline='\n') as f:
        f.write('\n'.join(lines))
    # the sparks of `clip` 48 and 49 (their colours are greys, which no hue
    # turns)
    repaint(at('spells/tiles/088FAC64.png'), (0, 0, 8, 64), 2)
    # a page of the staff roll (`picture`)
    repaint(at('screens/ending/credits_00.png'), (0, 0, 240, 160), 129)
    # two new scenes and a battle that plays one
    os.makedirs(at('scenes'))
    with open(at('scenes/a.json'), 'w') as f:
        json.dump({'name': 'walk', 'text': ['I am new here.@nRenamed?'],
                   'script': ['set_battle 1', 'setmap 1', 'load_units',
                              'brightness 19 60 100', 'place 2 3/4 1 0/2 0',
                              'place 95 5/5 1 0/2 0',
                              'walk_to 2 5 6 3 0 1', 'wait_all',
                              'message {0} 2 128', 'end']}, f)
    with open(at('scenes/b.json'), 'w') as f:
        json.dump({'name': 'intro', 'text': ['A new battle.'], 'battle': True,
                   'script': ['setmap scene', 'load_units',
                              'brightness 19 60 100', 'message {0} 2 128']},
                  f)
    with open(at('new_battles.json'), 'w') as f:
        json.dump({'battles': [{'name': 'Test', 'event': 'intro',
                                'encounter': {
                                    'template': 31, 'map': 163,
                                    'units': [{'copy': [31, 0], 'x': 4},
                                              {'copy': [31, 1], 'y': 6},
                                              {'job': 116, 'x': 7, 'y': 7}]}}]},
                  f)
    mod = dict(ws.mod, campaign={
        'sprites': [{'set': 248, 'donor': 46, 'dir': 'hero'}],
        'encounter_maps': {'31': 163}})
    with open(at('mod.json'), 'w') as f:
        json.dump(mod, f)


def trace(s):
    return (s.frame, s.map, s.camera, s.message, s.page,
            sorted((a.id, a.x, a.y, a.facing, a.job, a.side, s.sprite_set(a) and
                    s.sprite_set(a)[0]) for a in
                   [*s.actors.values(), *s.extras]))


def compare(a, b, event_a, event_b, views, frames=2500):
    """The first way two sources differ while playing a scene, or None."""
    one = stage.Stage.of_event(a, event_a, tap=40)
    two = stage.Stage.of_event(b, event_b, tap=40)
    while not one.over and one.frame < frames:
        one.step()
        two.step()
        if trace(one) != trace(two):
            return 'frame %d: %r / %r' % (one.frame, trace(one), trace(two))
        if one.frame % 20 == 0 and views and \
                views[0].draw(one) != views[1].draw(two):
            return 'frame %d: the pictures differ' % one.frame
    return one.error or two.error


def heard(image, song, frames=240):
    player = mixer.Mixer(image)
    player.play(song)
    return b''.join(player.frame() for _ in range(frames))


def drawn(image, animation=24):
    played = effect(image, animation)
    ground = [[(32, 40, 56)] * 240] * 160
    return b''.join(played.compose(f, ground) for f in played.frames())


def has_qt():
    try:
        import PySide6                                          # noqa: F401
    except ImportError:
        print('(no PySide6: the pictures are not compared)')
        return False
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def main():
    rom = t.rom()
    root = t.work('review', 'ws')
    shutil.rmtree(root, ignore_errors=True)
    code, out = t.tool('ffta.workspace', 'create', root, '--rom', t.ROM)
    if not t.check('a workspace is made', code == 0, out[-500:]):
        t.finish()
    ws = workspace.Workspace(root)
    app = has_qt()
    if app:
        from ffta.ui import stageview

    data, event = preview.workspace_scene_data(ws, 1)
    plain = romdata.RomData(rom)
    views = [stageview.View(data), stageview.View(plain)] if app else []
    wrong = compare(data, plain, event, 1, views)
    t.check('an unedited workspace plays as the ROM', not wrong, wrong)

    apply_edits(ws)
    ws = workspace.Workspace(root)          # mod.json is read once
    b, _, _ = ws.build()
    image = b.result()
    built = Built(image)
    before = time.time()
    data, _ = preview.workspace_scene_data(ws, 1)
    took = time.time() - before
    t.check('the edited workspace is read in under 3 s', took < 3,
            '%.1f s' % took)
    new = {name: (data.scenes[name], b.scenes[name]) for name in b.scenes}
    t.check('new scenes have the events the build gives them',
            all(x == y for x, y in new.values()) and len(new) == 2, new)

    events = [(1, 1), (2, 2), (9, 9), (216, 216), *new.values()]
    for mine, theirs in events:
        views = [stageview.View(data), stageview.View(built)] if app else []
        wrong = compare(data, built, mine, theirs, views)
        t.check('event %d, edited, as the build has it' % mine, not wrong,
                wrong)
        if app:
            t.check('event %d: every sheet can be used' % mine,
                    not views[0].problems, views[0].problems)

    # what the scenes above may not show, set against the build directly
    for number in (56, 57):
        mine, theirs = data.portrait(number), built.portrait(number)
        t.check('portrait %d has the build\'s pixels' % number,
                [list(r) for r in mine[0]] == [list(r) for r in theirs[0]]
                and mine[1:] == theirs[1:])
    for number in (56, 57, 58, 248):
        pictures = [[f[6] for frames in source.actions(number) if frames
                     for f in frames if f[6] is not None]
                    for source in (data, built)]
        same = all(
            [(x, y, w, h, [bytes(r) for r in rows])
             for x, y, w, h, rows in data.pieces(number, p)] ==
            [(x, y, w, h, [bytes(r) for r in rows])
             for x, y, w, h, rows in built.pieces(number, q)]
            for p, q in zip(*pictures))
        t.check('set %d has the build\'s pixels' % number,
                same and pictures[0])
    for ident in (24, 26):              # the units that draw set 56
        mine, theirs = data.special(ident), built.special(ident)
        colours = [source.sprite_palette(True, found[2] - 1)
                   for source, found in ((data, mine), (built, theirs))]
        t.check('unit %d has the recoloured sheet\'s palette' % ident,
                mine[:2] == theirs[:2] and colours[0] == colours[1]
                and mine[2] != plain.special(ident)[2], (mine, theirs))
    mine, theirs = data.special(95), built.special(95)
    colours = [source.sprite_palette(True, found[2] - 1) for source, found in
               ((data, mine), (built, theirs))]
    t.check('a new unit in colours of its own, as the build has it',
            mine[:2] == theirs[:2] and colours[0] == colours[1], (mine, theirs))
    speaker = next(i for i in range(2, 95) if data.character(i)[0] == 57)
    moved = A7Archive(image, built._u32(0x080CB924)).colors(
        image[built._u32(specials.LITERALS[0]) - B + speaker * specials.REC
              + 0x0C])                  # the table moved for unit 95
    t.check('a portrait in colours of its own, as the build has it',
            data.portrait_colours(data.character(speaker)[1])[1:] == moved[1:])
    t.check('the edits show', data.portrait(56)[0] != plain.portrait(56)[0]
            and data.map_data(1)['terrain'] != plain.map_data(1)['terrain']
            and data.encounter(31) != plain.encounter(31)
            and data.message('story', 1, 0) != plain.message('story', 1, 0)
            and data.name(2) != plain.name(2)
            and data.script(9) != plain.script(9))
    mine, theirs = data.encounter(443), built.encounter(443)
    t.check('the new battle\'s encounter is the build\'s', mine == theirs,
            (mine, theirs))
    t.check('and its entry', data.battle_entries() == built.battle_entries())
    t.check('job 116 is read', data.job(116) == built.job(116),
            (data.job(116), built.job(116)))
    t.check('the new map is the build\'s',
            data.map_data(163)['layers'] == built.map_data(163)['layers'])

    mine, theirs = clipfx.of(data), clipfx.of(built)
    t.check('a clip has the edited spark tiles, as the build has them',
            mine.vram == theirs.vram and mine.vram != clipfx.Clip(rom).vram)

    mine, theirs = data.ending_card(0), built.ending_card(0)
    t.check('a picture card has the edited pixels, as the build has them',
            {n for r in mine[0] for n in r} == {0, 129}
            and [bytes(r) for r in mine[0]] == [bytes(r) for r in theirs[0]])

    song = int(sorted(os.listdir(ws.at('music')))[0][:-4])
    sound = heard(data.play_image(), song)
    t.check('an edited song sounds as the build has it',
            sound == heard(image, song) and sound != heard(rom, song), song)

    if app:
        from ffta.ui import spellview, stageplayer
        from ffta.ui.i18n import words
        shown = drawn(spellview.edited(ws))
        t.check('an edited spell is drawn as the build has it, without the ROM',
                shown == drawn(image) and shown != drawn(rom))
        view = spellview.SpellView(ws, 24, words('en'))
        view.load()
        end = time.time() + 20
        while view.timer.isActive() and time.time() < end:
            app.processEvents()
        t.check('the ability page plays it to the end and stores nothing',
                view.frames and view.at > len(view.frames)
                and not view.timer.isActive()
                and not os.path.exists(ws.at('build/spells')),
                view.status.text())
        view.close()
        window = stageplayer.StagePlayer(data, data.scenes['walk'], 'en')
        window.clock.stop()
        window.auto.setChecked(True)
        for _ in range(400):
            window.advance()
        window.draw()
        t.check('the window plays it, with sound, without the build\'s image',
                window.stage.frame == 400 or window.stage.over,
                window.stage.error)
        t.check('and no sheet folder of assets/', window.view.folder is None)
        window.close()
    t.finish()


if __name__ == '__main__':
    main()
