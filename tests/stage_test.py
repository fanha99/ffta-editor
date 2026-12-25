#!/usr/bin/env python3
"""ffta/scene/stage.py: a scene run without drawing.  With --boot, three
scenes are set against the game's own script positions on the mGBA core, and
still frames of ffta/ui/stageview.py against its screen.

    python tests/stage_test.py [--boot]
"""
import array
import json
import os
import shutil
import sys
import tempfile

import testlib as t
from ffta.core import build
from ffta.core import files
from ffta.scene import built
from ffta.sound import mixer
from ffta import playdata, workspace
from ffta.scene import cards
from ffta.gfx.spells import scene as unit_effects
from ffta.scene import castfx
from ffta.scene import changefx
from ffta.scene import boxtext
from ffta.scene import clipfx
from ffta.scene import beamfx
from ffta.scene import greyfx
from ffta.strings import textcodec
from ffta.scene import gleamfx
from ffta.scene import numbers
from ffta.scene import portalfx
from ffta.scene import swipefx
from ffta.scene import romdata
from ffta.scene import scriptasm
from ffta.scene import stage

# event -> the least share of its waits that must take the game's frames
EVENTS = {1: 0.9, 9: 0.85, 216: 0.9}
# (event, frame) where nothing is on its way, faded or boxed -> the least share
# of the screen's pixels that must be the game's
STILLS = {(1, 100): 0.999, (1, 660): 0.97, (9, 200): 0.98, (73, 200): 0.99,
          (137, 200): 0.98,
          (23, 120): 0.99,      # `units_pose`: the enemies march
          (106, 200): 0.99,     # `actor_to_spot`, both sides marching
          (101, 1000): 0.99,    # after boxes that `auto_advance` turned
          (80, 204): 0.999}     # `clip 48`: a unit coming out of the light
# loops by design (the last group), so never ends
LOOPING = range(227, 234)


def has_qt():
    try:
        import PySide6                                          # noqa: F401
    except ImportError:
        print('(no PySide6: the pictures are not compared)')
        return False
    return True


def sound_checks(rom):
    """The mixer: a scene's music sounds, a second player adds to it, and
    `volume` takes it away."""
    def loud(sound, frames):
        data = array.array('h', b''.join(sound.frame()
                                         for _ in range(frames)))
        return max(map(abs, data))

    sound = mixer.Mixer(rom)
    t.check('an empty mixer is silent', loud(sound, 2) == 0)
    t.check('a song starts', sound.play(24) and loud(sound, 300) > 1000)
    sound.play(601)
    t.check('an effect has a player of its own', len(sound.players) == 2)
    sound.fade(0, 8, 15)
    loud(sound, 8)
    t.check('volume 0 silences it', loud(sound, 60) == 0)


def window_checks(rom):
    """The player window, off screen: a press and going back to a frame."""
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtWidgets import QApplication
    from ffta.ui import stageplayer
    app = QApplication.instance() or QApplication([])
    window = stageplayer.StagePlayer(rom, 9, 'en')
    window.clock.stop()
    window.auto.setChecked(True)

    def shot():
        picture = window.view.draw(window.stage)    # kept while read
        return window.stage.frame, bytes(picture.constBits())

    for _ in range(600):
        window.advance()
    window.draw()
    before = shot()
    t.check('the window answers a box by itself', window.presses
            and window.lines.count() > 10, window.presses)
    window.seek(100)
    t.check('it goes back to an earlier frame', window.stage.frame == 100
            and window.pause.isChecked(), window.stage.frame)
    paused = window.pause.text()
    window.pause.click()
    t.check('the pause button says Play while paused, then Pause again',
            (paused, window.pause.text()) == ('Play', 'Pause')
            and not window.pause.isChecked(), paused)
    window.again()
    for _ in range(600):
        window.advance()
    t.check('and shows a frame the same a second time', shot() == before)
    window.seek(before[0])
    t.check('also when sought', shot() == before)
    window.close()


def workspace_checks(rom):
    """The game's scenes in a workspace are the ROM's, also where its edits
    move the tables they are read by."""
    from ffta.ui import stageview
    folder = os.path.dirname(t.work('stage', 'ws', 'x'))
    shutil.rmtree(folder, ignore_errors=True)
    workspace.create(t.ROM, folder)
    os.makedirs(os.path.join(folder, 'stats'))
    with open(os.path.join(folder, 'stats', 'jobs.tsv'), 'w') as f:
        f.write('id\tcopy\n116\t2\n')
    os.makedirs(os.path.join(folder, 'scenes'))
    with open(os.path.join(folder, 'scenes', 'a.json'), 'w') as f:
        json.dump({'name': 'added', 'text': ['Added.'],
                   'script': ['setmap 1', 'end']}, f)
    ws = workspace.Workspace(folder)
    sources = rom, built.of(ws)
    t.check('the added job and scene are in the image',
            sources[1].job_count > romdata.RomData(rom).job_count
            and 'added' in sources[1].scenes and sources[1].rom != rom)
    views = [stageview.View(s) for s in sources]
    wrong = []
    # walks, a banner, shared scripts, bank 61 text, the props' order
    for event in (1, 2, 9, 54, 122, 216):
        a, b = (stage.Stage.of_event(s, event, tap=40) for s in sources)
        # event 9's judge comes down after frame 3200
        while not a.over and a.frame < (3400 if event == 9 else 3000):
            a.step()
            b.step()
            if a.frame % 100 == 0 and views[0].draw(a) != views[1].draw(b):
                wrong.append((event, a.frame))
                break
    t.check('scenes drawn from a workspace are those drawn from the ROM',
            not wrong, wrong)


def number_checks(rom):
    """scene/numbers.tsv: what an export holds, what a build writes, and that
    the player follows it."""
    with tempfile.TemporaryDirectory() as temp:
        folder = os.path.join(temp, 'scene')
        numbers.export(rom, folder)
        path = os.path.join(folder, numbers.FILE)
        with open(path, encoding='utf-8') as f:
            text = f.read()

        def built(*edits):
            out = text
            for name, was, value, where in edits:
                old = '\n%s\t%s\t%s\t' % (name, was, where)
                assert old in out, old
                out = out.replace(old, '\n%s\t%s\t%s\t' % (name, value, where))
            with open(path, 'w', encoding='utf-8') as f:
                f.write(out)
            b = build.RomBuilder(rom)
            numbers.apply(b, folder)
            return bytes(b.result())

        t.check('every number of the ROM is found, and unedited numbers build '
                'nothing', text.count('\trom\t') == len(numbers.ROM)
                and built() == bytes(build.RomBuilder(rom).result()))
        image = built(*((name, numbers._read(rom, name), most, 'rom')
                        for name, (_, _, _, most, _) in numbers.ROM.items()
                        if numbers._read(rom, name) != most))
        t.check('a number of the ROM is written over its instruction and read '
                'back', all(numbers._read(image, name) == most for name,
                            (_, _, _, most, _) in numbers.ROM.items()))
        try:
            built(('grey.grow', 90, 256, 'rom'))
            refused = False
        except SystemExit:
            refused = True
        t.check('a number its instruction cannot hold is refused', refused)
        t.check('a player\'s number changes no byte of a build', built(
            ('path.lag', 3, 9, 'player'))
            == bytes(build.RomBuilder(rom).result()))
        built(('judge.drop', 80, 40, 'rom'), ('estimate', 30, 7, 'player'))
        found = numbers.load(files.Files(temp))
        t.check('the player reads the numbers of an exported folder',
                (found.judge_drop, found.estimate, found.judge_sfx)
                == (40, 7, 200))
        # a number with no shipped value is dropped on the way in
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text)
        found, ours = numbers.load(files.Files(temp)), numbers.from_rom(rom)
        missing = [name for name in numbers.ROM
                   if getattr(found, name.replace('.', '_'), None)
                   != getattr(ours, name.replace('.', '_'))
                   or name not in numbers._shipped()]
        t.check('every number of the ROM has a shipped value and is read from '
                'a folder', not missing, missing)


def scene(rom, *lines, **how):
    s = stage.Stage(rom, scriptasm.loads('\n'.join(lines),
                                         scriptasm.lengths(rom)), **how)
    s.run(1000)
    return s


def ran(s, name):
    """The frames on which `name` ran."""
    return [line[0] for line in s.seen if line[2] == name]


def main():
    rom = t.rom()
    N = numbers.from_rom(rom)
    number_checks(rom)

    s = scene(rom, 'wait 5', 'set_flag 9 1', 'end')
    t.check('wait n takes n + 1 frames', ran(s, 'set_flag') == [7],
            ran(s, 'set_flag'))
    s = scene(rom, 'call_51', 'restore_screen 1', 'set_flag 9 1', 'end')
    t.check('call_51 and restore_screen do not wait',
            ran(s, 'set_flag') == [1] and not s.skipped, s.skipped)
    s = scene(rom, 'setmap 1', 'leave_scene', 'clip_actor 2', 'end')
    t.check('leave_scene ends the sky gradient; clip_actor draws nothing',
            s.flat_sky == ran(s, 'leave_scene')[0] + N.sky_off
            and not s.skipped, str((s.flat_sky, s.skipped)))
    s = scene(rom, 'spawn @child', 'wait_all', 'set_flag 9 1', 'end',
              '@child:', 'wait 3', 'end')
    t.check('a child starts on the next frame', ran(s, 'wait') == [2])
    t.check('wait_all waits for it', ran(s, 'set_flag') == [8],
            ran(s, 'set_flag'))
    s = scene(rom, 'set_flag 9 1', 'if_flag 9 @yes', 'set_var 1 1',
              '@yes:', 'end')
    t.check('a branch follows the flag',
            not ran(s, 'set_var') and s.over and not s.error)
    s = scene(rom, 'message 1 2 128', 'end')
    t.check('a message waits for a button', not s.over and s.message)
    s.press()
    s.run(5)
    t.check('and a press closes it', s.over and not s.message)
    s = scene(rom, 'place 2 3/4 1 0/2 0', 'walk_to 2 5 4 3 0 1', 'end')
    t.check('a walk moves the actor and takes 32 frames a tile',
            s.actors[2].tile == (5, 4) and s.frame == 1 + 65, s.frame)

    def walked(*before):
        s = scene(rom, 'place 2 3/4 1 0/2 0', *before, 'path_line 3/4 5/4 0',
                  'path_walk 2 16 0', 'set_flag 9 1', 'end')
        return ran(s, 'set_flag')[0] - ran(s, 'path_walk')[0]

    on, off = walked(), walked('move_by 2 -16 0 0')
    t.check('a path sets off from where the unit stands',
            off - on == 16, (on, off))
    t.check('its climb is the game\'s spline',
            [stage.arc(16, 32, p) for p in (0, 8, 16, 24, 31)]
            == [16, 24, 32, 36, 39])

    s = scene(rom, 'place 76 3/4 1 0/2 0', 'place 77 5/4 1 0/2 0',
              'place 80 7/4 1 0/2 0', 'place5 78 9/4 1 1', 'end')
    t.check('`place` gives actors 77 to 80 no shadow apart, `place5` does not',
            [s.actors[i].bare for i in (76, 77, 80, 78)]
            == [False, True, True, False],
            [(i, a.bare) for i, a in s.actors.items()])

    def marching(s):
        return sorted(a.side >> 12 for a in [*s.actors.values(), *s.extras]
                      if a.pose and a.pose.kind == 'loop')

    s = scene(rom, 'set_battle 23', 'load_units', 'units_pose 1 1', 'end')
    units = [*s.actors.values(), *s.extras]
    enemies = [8] * sum(1 for a in units if a.side & 0x8000)
    t.check('units_pose sets the enemies marching',
            enemies and marching(s) == enemies and not s.skipped,
            (marching(s), len(units)))
    s = scene(rom, 'set_battle 23', 'load_units', 'units_pose 3 1',
              'units_pose 1 0', 'end')
    t.check('and stops them, the others march on',
            marching(s) == [0] * (len(units) - len(enemies)), marching(s))
    s = scene(rom, 'set_battle 47', 'load_units', 'actor_to_spot 2 1', 'end')
    tile = s.data.encounter(s.encounter)['deploy'][0]
    t.check('actor_to_spot puts an absent unit on a deploy tile',
            s.actors[2].tile == tile, (s.actors[2].tile, tile))
    s = scene(rom, 'place 2 3/4 1 0/2 0', 'actor_to_spot 2 1', 'end')
    t.check('and leaves one that is there', s.actors[2].tile == (3, 4))

    def judged(*before):
        s = scene(rom, 'set_battle 23', 'load_units', *before,
                  'judge_entrance', 'set_flag 9 1', 'end')
        took = ran(s, 'set_flag')[0] - ran(s, 'judge_entrance')[0]
        return s.actors[20], took, s

    judge, took, s = judged('entrance_tile 2 3')
    t.check('judge_entrance brings the judge to the judge spot, 102 frames',
            judge.tile == s.data.encounter(s.encounter)['judge_spot'][0]
            and took == 102 and judge.z is None and judge.glow is None
            and not s.skipped, str((judge.tile, took, s.skipped)))
    judge, _, _ = judged('set_flag 595 1', 'entrance_tile 2 3')
    t.check('or to entrance_tile with story flag 595', judge.tile == (2, 3),
            str(judge.tile))

    s = stage.Stage(rom, scriptasm.loads(
        'place 2 3/4 1 0/2 0\nvanish 2\nset_flag 9 1\nend',
        scriptasm.lengths(rom)))
    seen = []
    while not s.over and s.frame < 200:
        s.step()
        seen += [s.actors[2].hidden] if 2 in s.actors else []
    flips = sum(a != b for a, b in zip(seen, seen[1:]))
    t.check('vanish flickers out in 32 flips and takes 73 frames',
            flips == 31 and seen[-1]
            and ran(s, 'set_flag')[0] - ran(s, 'vanish')[0] == 73,
            str((flips, ran(s, 'set_flag'))))

    s = scene(rom, 'select_unit 128 0', 'set_flag 9 1', 'end')
    t.check('select_unit does not wait',
            ran(s, 'set_flag')[0] == ran(s, 'select_unit')[0]
            and not s.skipped, str(s.skipped))
    # the game's BLDALPHA on the staff roll of event 105: instruction at
    # frame 3696, the first step 7 frames on, full 92, out from 348
    times = 0, 90, 250, 90
    got = [cards.eva(k, *times) for k in (6, 7, 13, 92, 347, 348, 433, 437)]
    t.check('a card fades in and out as the game does',
            got == [0, 1, 2, 16, 16, 15, 0, None]
            and cards.eva(5 + 90 + 2, 90, 90, 250, 90) == 1, got)
    s = scene(rom, 'picture 0 0 90 0 250 0 90 1', 'reset_view',
              'set_flag 9 1', 'end')
    t.check('picture takes its times and 5 frames, then reset_view blanks',
            ran(s, 'reset_view')[0] - ran(s, 'picture')[0] == 437
            and s.blank and not s.skipped, str((ran(s, 'reset_view'),
                                               s.skipped)))
    rows, palette = romdata.of(rom).ending_card(0)
    t.check('the card is a screen of 240x160 with a clear colour',
            (len(rows), len(rows[0])) == (160, 240) and rows[0][0] == 0
            and len(palette) == 256)
    for n, appear in clipfx.CLIPS.items():
        s = stage.Stage(rom, scriptasm.loads(
            'place 2 3/4 1 0/2 0\nclip_actor 2\nclip %d\nclip_wait\nend' % n,
            scriptasm.lengths(rom)))
        seen = []
        while not s.over and s.frame < 200:
            s.step()
            seen.append(s.actors[2].hidden if 2 in s.actors else None)
        began = ran(s, 'clip')[0]
        swap = began + N.clipfx_lead[n - 48] + N.clipfx_swap
        t.check('clip %d %s the unit at frame %d' % (
            n, 'shows' if appear else 'hides', swap - began),
            seen[swap - 2] is appear and seen[swap - 1] is not appear
            and s.sounds == [(began + N.clipfx_lead[n - 48] + 10, 144)],
            str((seen[swap - 3:swap + 1], s.sounds)))
    with tempfile.TemporaryDirectory() as temp:
        playdata.export(rom, temp)
        images = rom, playdata.image(temp)
        a, b = (clipfx.Clip(x) for x in images)
        t.check('a clip reads all it draws from the exported files',
                all(a.eva(v, k) == b.eva(v, k)
                    and a.sparks(v, k, 120, 100) == b.sparks(v, k, 120, 100)
                    for v in (False, True) for k in range(a.length(v))))

    for n, who in ((14, 28), (15, 29), (18, 32)):
        s = scene(rom, 'place5 %d 3/4 1 0' % who, 'clip %d' % n, 'clip_wait',
                  'show %d' % who, 'end')
        began = ran(s, 'clip')[0]
        t.check('clip %d flies unit %d to its place, which shows it' % (n, who),
                s.over and ran(s, 'show')[0] == began + 179 and s.flight is None
                and not s.actors[who].hidden
                and s.sounds == [(began + N.fly_lead, 489)],
                str((s.frame - began, s.sounds, s.flight)))
    s = scene(rom, 'place5 2 3/4 1 0', 'place5 3 5/4 1 1', 'end')
    t.check('place5 with a last byte of 0 leaves the unit hidden',
            s.actors[2].hidden and not s.actors[3].hidden)

    for n, frames in ((12, 132), (13, 72)):
        s = scene(rom, 'clip %d' % n, 'clip_wait', 'end')
        began = ran(s, 'clip')[0]
        t.check('clip %d opens a hole and waits %d frames' % (n, frames),
                s.over and s.frame == began + frames and s.portal is None
                and s.sounds == [(began + N.portal_lead, (637, 467)[n - 12])]
                and (s.fade[0] > began) == (n == 13),   # 13 ends black
                str((s.frame - began, s.sounds, s.fade)))
    with tempfile.TemporaryDirectory() as temp:
        playdata.export(rom, temp)
        a, b = (portalfx.Portal(x) for x in (rom, playdata.image(temp)))
        sines = romdata.of(rom).sines()
        t.check('a hole reads all it draws from the exported files',
                all(a.window(n, k) == b.window(n, k)
                    and a.wave(k, sines) == b.wave(k, sines)
                    for n, radii in a.radii.items()
                    for k in range(len(radii)))
                and (a.colours, a.fade, a.songs) == (b.colours, b.fade,
                                                    b.songs))

    for n, sound, black in ((37, -1, 16), (42, 15, 0)):
        s = scene(rom, 'clip %d' % n, 'clip_wait', 'end')
        began = ran(s, 'clip')[0]
        t.check('clip %d takes the map line by line, black %d after' % (n, black),
                s.over and s.frame == began + 158 and s.swipe is None
                and s.sounds == [(began + N.swipe_lead + sound, 638)]
                and s.curtain() == black,
                str((s.frame - began, s.sounds, s.curtain())))
    with tempfile.TemporaryDirectory() as temp:
        playdata.export(rom, temp)
        a, b = (swipefx.Swipe(x) for x in (rom, playdata.image(temp)))
        t.check('the lines read all they need from the exported files',
                (a.values, a.waits, a.sounds_after, a.song)
                == (b.values, b.waits, b.sounds_after, b.song))

    s = scene(rom, 'place 45 3/4 1 0/2 0', 'clip 40', 'clip_wait', 'end')
    began = ran(s, 'clip')[0]
    forms = {s.actors[45].form}
    t.check('clip 40 gives a unit its other sprite set, a sound a burst',
            s.over and forms == {67} and s.change is None
            and s.sounds == [(began + N.change_lead[0] + k, 253)
                             for k in (0, 20, 40)],
            str((forms, s.sounds, s.change)))
    s = scene(rom, 'place 15 3/4 1 0/2 0', 'clip 41', 'clip_wait', 'end')
    began = ran(s, 'clip')[0]
    t.check('clip 41 gives its unit set 43 and animation 4',
            s.over and s.actors[15].form == 43 and s.actors[15].pose.n == 4
            and s.sounds == [(began, 496)],
            str((s.actors[15].form, s.sounds)))
    with tempfile.TemporaryDirectory() as temp:
        playdata.export(rom, temp)
        a, b = (changefx.Change(x) for x in (rom, playdata.image(temp)))
        t.check('the change of sets reads all it needs from the exported files',
                (a.units, a.sets, a.flash, a.songs, a.length)
                == (b.units, b.sets, b.flash, b.songs, b.length)
                and all(a.bursts(k, 120, 100) == b.bursts(k, 120, 100)
                        for k in range(a.length)))

    s = scene(rom, 'place 9 3/4 1 0/2 0', 'place 129 4/4 1 0/2 0',
              'clip 47', 'clip_wait', 'end')
    began = ran(s, 'clip')[0]
    t.check('clip 47: unit 9 casts Stop, a clock\'s song and one a target',
            s.over and s.cast is None and s.actors[9].pose.held == (15, 60)
            and [song for _, song in s.sounds] == [392, 351, 237, 279]
            and s.sounds[2:] == [(began + N.cast_stop, 237),
                                 (began + N.cast_stop + 150, 279)],
            str(s.sounds))
    with tempfile.TemporaryDirectory() as temp:
        playdata.export(rom, temp)
        a, b = (castfx.Cast(x, (137, 120), [(89, 130), (57, 129)], 15,
                            [0] * 256) for x in (rom, playdata.image(temp)))
        t.check('the casting and Stop read all they need from the exported files',
                sorted(a.frames) == sorted(b.frames)
                and all(a.compose(k, None) == b.compose(k, None)
                        for k in (64, 124, 180, 280, 320)))

    s = scene(rom, 'place 22 3/4 1 0/2 0', 'clip 22', 'clip_wait', 'end')
    began = ran(s, 'clip')[0]
    t.check('clip 22 turns a light above its unit, which takes animation 6',
            s.over and s.gleam is None and s.actors[22].pose.n == 6
            and s.sounds == [(began + N.gleam_lead, 142),
                             (began + N.gleam_lead + N.gleam_wait, 415)],
            str((s.gleam, s.sounds)))
    with tempfile.TemporaryDirectory() as temp:
        playdata.export(rom, temp)
        a, b = (gleamfx.Gleam(x) for x in (rom, playdata.image(temp)))
        t.check('the light of clip 22 reads all it needs from the exported files',
                (a.actor, a.cells, a.steps_of, a.scales, a.values, a.flash,
                 a.songs, a.tiles, a.bg_base)
                == (b.actor, b.cells, b.steps_of, b.scales, b.values, b.flash,
                    b.songs, b.tiles, b.bg_base))

    s = scene(rom, 'place 32 3/4 1 0/2 0', 'place 129 4/4 1 0/2 0',
              'clip 24', 'clip_wait', 'end')
    began = ran(s, 'clip')[0]
    t.check('clip 24: unit 32 casts, the other side turns grey and back',
            s.over and s.seal is None and s.actors[129].pose is None
            and s.frame - began == s.clip_length
            and 490 in [song for _, song in s.sounds],
            str((s.clip_length, s.sounds)))
    with tempfile.TemporaryDirectory() as temp:
        playdata.export(rom, temp)
        a, b = (greyfx.Grey(x) for x in (rom, playdata.image(temp)))
        t.check('the grey circle reads all it needs from the exported files',
                (a.gaps, a.song, a.caster(24))
                == (b.gaps, b.song, b.caster(24)))

    s = scene(rom, 'place 13 3/4 1 0/2 0', 'clip 29', 'clip_wait',
              'clip 33', 'clip_wait', 'clip 34', 'clip_wait', 'end')
    t.check('clips 29, 33, 34 play an ability\'s effect on their unit',
            s.over and s.spell is None and len(s.sounds) >= 2
            and not s.skipped, str((s.sounds, s.skipped)))
    with tempfile.TemporaryDirectory() as temp:
        playdata.export(rom, temp)
        a, b = (unit_effects.effect(x, 33, palette=[0] * 256)
                for x in (rom, playdata.image(temp)))
        t.check('their effects are whole in the exported files',
                len(a.frames()) == len(b.frames())
                and a.sounds() == b.sounds()
                and all(a.compose(f, None) == b.compose(g, None) for f, g
                        in zip(a.frames()[::20], b.frames()[::20])))

    s = scene(rom, 'place 28 3/4 1 0/2 0', 'clip 19', 'clip_wait', 'end')
    began = ran(s, 'clip')[0]
    t.check('clip 19: rays out of unit 28, then it dissolves and is hidden',
            s.over and s.beam is None and s.actors[28].hidden
            and s.frame - began == N.beam_length
            and [song for _, song in s.sounds][-2:] == [373, 343],
            str((s.frame - began, s.sounds)))
    with tempfile.TemporaryDirectory() as temp:
        playdata.export(rom, temp)
        a, b = (beamfx.Beam(x, palette=[0] * 256)
                for x in (rom, playdata.image(temp)))
        t.check('the rays and the dissolve are whole in the exported files',
                all(a.compose(f) == b.compose(g) for f, g
                    in zip(a.frames()[::12], b.frames()[::12]))
                and a.cut(N.beam_hide + 20) == b.cut(N.beam_hide + 20) != set())

    t.check('the player is Marche in a box',
            boxtext.player_name(romdata.of(rom)) == textcodec.loads('Marche'))

    half = [scene(rom, 'place 2 3/4 1 0/2 0', 'facing 2 0 1', *lines,
                  'end').frame
            for lines in (['facing 2 2 1'], ['set_facing 2 2', 'facing 2 0 1'],
                          ['set_facing 2 2', 'facing 2 2 1'])]
    t.check('set_facing turns the picture only: facing turns from before it',
            half[0] - half[1] == 7 and half[2] == half[0], str(half))

    took = [scene(rom, *lines, 'end').frame for lines in (
        ['volume 0 90 1'], ['bgm default', 'volume 0 90 1'],
        ['bgm default', 'volume 0 90 1', 'volume 0 90 1'])]
    t.check('a fade of music that does not play ends at once',
            took[1] - took[0] == 90 and took[2] - took[1] == 3, str(took))

    s = scene(rom, 'place 2 3/4 1 0/2 0', 'select_unit 2 0',
              'bind_selected 0 128', 'select_unit 255 0', 'end')
    t.check('the clan: bind_selected gives 128 to the picked unit, 255 names '
            'the flagged one',
            not s.skipped and s.find(128) is s.actors[2]
            and s.find(255) is s.actors[2] and s.clan.flagged().special == 2,
            str((s.skipped, s.bound)))

    s = scene(rom, 'place 2 3/4 1 0/2 0', 'slide_by 2 0 -4 1 8', 'end')
    s.run(100)
    t.check('a small slide leaves the actor on its tile, as the game does',
            s.actors[2].tile == (3, 4), s.actors[2].tile)

    def box(*before):
        s = stage.Stage.of_event(rom, 101)
        s.code, s.scripts = scriptasm.loads('\n'.join(
            [*before, 'message 0 2 128', 'end']), s.lens), [stage.Script(0)]
        s.run(2000)
        return s

    s = box('set_flag 594 1', 'auto_advance 120')
    letters = sum(p.ticks for p in stage.boxtext.pages(
        s.data, (0, 2, 128), 101))
    t.check('auto_advance closes a box: 2 frames a letter and its frames',
            s.over and s.frame == 1 + 51 + 2 * letters + 120
            and not s.flags[594], (s.frame, letters))
    t.check('not without flag 594', not box('auto_advance 120').over)

    s = scene(rom, 'load_units', 'camera_on 40 1 0', 'end')
    t.check('camera_on nobody leaves the camera', s.camera == (0, 0)
            and s.over, str(s.camera))
    s = scene(rom, 'load_units', 'camera_on 20 1 0', 'end')
    s.run(100)
    t.check('camera_on a missing 20..23 leaves the map, as the game does',
            s.camera == stage.NOBODY_AT, str(s.camera))
    s = stage.Stage.of_event(rom, 47, tap=40)
    s.run(100000)
    named = [a for f, p, n, a, sc in s.seen if n == 'camera_on']
    t.check('128 and up name the encounter\'s units',
            named and not s.skipped['camera_on nobody'],
            s.skipped['camera_on nobody'])

    turned, event = 0, 1
    s = stage.Stage.of_event(rom, event)
    while not s.over and s.frame < 20000:
        s.step()
        if any(x.state == stage.KEY for x in s.scripts):
            before = s.page
            s.press()
            turned += s.page > before
    t.check('a press turns a page of the box before it closes it',
            turned > 0 and s.over, turned)

    errors, running = [], []
    for event in range(1, 234):
        s = stage.Stage.of_event(rom, event, tap=40)
        ended = s.run(100000 if event not in LOOPING else 2000)
        if s.error:
            errors.append((event, s.error))
        elif not ended and event not in LOOPING:
            running.append(event)
    t.check('no shipped event stops on an error', not errors, errors[:5])
    t.check('every one ends, the looping ones apart', not running, running[:9])

    sound_checks(rom)
    if has_qt():
        window_checks(rom)
        workspace_checks(rom)

    if '--boot' in sys.argv:
        from research import scene_trace
        for event, share in EVENTS.items():
            passed, stops, agree, timed, _ = scene_trace.compare(
                rom, event, scene_trace.trace(rom, event, frames=8000))
            t.check('event %d: passes every place the game stops' % event,
                    passed == stops and stops > 10,
                    '%d of %d' % (passed, stops))
            t.check('event %d: its waits take the game\'s frames' % event,
                    agree >= share * timed, '%d of %d' % (agree, timed))
    if '--boot' in sys.argv and has_qt():
        from research import scene_shot
        for (event, frame), share in STILLS.items():
            got, _ = scene_shot.compare(
                scene_shot.game_frame(rom, event, frame),
                scene_shot.our_frame(rom, event, frame))
            t.check('event %d frame %d looks as the game' % (event, frame),
                    got >= share, '%.1f%% of the pixels' % (100 * got))
        # `clip 12` of event 25, 58 frames after the instruction; the
        # game's frames run 298 later than ours there
        # the water (32 frames a turn) is half a turn off at that distance
        from ffta.ui import stageview
        shot = stage.Stage.of_event(rom, 25, tap=40)
        while shot.frame < 972:
            shot.step()
        shot.map_since -= 16
        got, _ = scene_shot.compare(scene_shot.game_frame(rom, 25, 1270),
                                    stageview.View(shot.data).draw(shot))
        t.check('clip 12 opens the hole as the game does', got >= 0.999,
                '%.2f%% of the pixels' % (100 * got))
        # effects played from their files (ffta.scene.shows): (event, the
        # game's frame of the instruction, ours, frames after it)
        for event, theirs, ours, k in ((209, 1283, 1170, 46),
                                       (209, 1283, 1170, 150),
                                       (101, 11025, 11033, 40),
                                       (101, 11025, 11033, 110),
                                       (207, 283, 282, 90),
                                       (207, 283, 282, 200),
                                       (208, 373, 319, 50),
                                       (208, 373, 319, 150),
                                       (98, 2628, 1927, 92),
                                       (98, 2628, 1927, 172),
                                       (217, 573, 514, 70),
                                       (217, 573, 514, 300),
                                       (193, 1002, 960, 40),
                                       (193, 1372, 1330, 64),
                                       (193, 1543, 1501, 160),
                                       (190, 848, 795, 24),
                                       (188, 373, 332, 50),
                                       (191, 197, 196, 84),
                                       # `clip 10` and `11`: the window on
                                       # its picture, then the unit fading in
                                       (197, 129, 128, 38),
                                       (197, 129, 128, 103),
                                       (197, 129, 128, 190),
                                       (198, 130, 127, 38),
                                       (198, 130, 127, 103),
                                       (198, 130, 127, 190)):
            got, _ = scene_shot.compare(
                scene_shot.game_frame(rom, event, theirs + k),
                scene_shot.our_frame(rom, event, ours + k))
            t.check('event %d, %d frames into its effect, looks as the game'
                    % (event, k),
                    got >= {98: 0.98, 207: 0.99, 208: 0.95,
                             217: 0.98, 193: 0.95,
                             190: 0.95,
                             188: 0.95, 191: 0.95}.get(event, 0.995),
                    '%.2f%% of the pixels' % (100 * got))
        # `clip 18` of event 25 (game 1070 later): the copy half way, and
        # turning solid
        for k in (60, 150):
            got, _ = scene_shot.compare(
                scene_shot.game_frame(rom, 25, 3884 + k),
                scene_shot.our_frame(rom, 25, 2814 + k))
            t.check('clip 18 flies the unit as the game does, %d' % k,
                    got >= 0.999, '%.2f%% of the pixels' % (100 * got))
        # `clip 37` of event 222 takes the map away, `clip 42` brings the
        # next one (there the game is a frame later than ours)
        for event_frame, ours in ((321, 321), (521, 520)):
            got, _ = scene_shot.compare(
                scene_shot.game_frame(rom, 222, event_frame),
                scene_shot.our_frame(rom, 222, ours))
            t.check('the lines of the map slide as the game\'s, %d' % ours,
                    got >= 0.999, '%.2f%% of the pixels' % (100 * got))
        # `clip 40` of event 225 (the game 4 frames later), a burst over the
        # second unit; `clip 41` of event 226, its unit white, then as it was
        for event, ours, after in ((225, 377, 40), (226, 892, 8),
                                   (226, 892, 44)):
            got, _ = scene_shot.compare(
                scene_shot.game_frame(rom, event, ours + 4 + after),
                scene_shot.our_frame(rom, event, ours + after))
            t.check('units take other sets as in the game, %d + %d'
                    % (ours, after), got >= 0.999,
                    '%.2f%% of the pixels' % (100 * got))
        # `clip 22` of event 93 (the game 1158 frames later): the light large
        # over the whitened map, then small and fading
        for k in (35, 53):
            got, _ = scene_shot.compare(
                scene_shot.game_frame(rom, 93, 3681 + k),
                scene_shot.our_frame(rom, 93, 2523 + k))
            t.check('clip 22 turns its light as the game does, %d' % k,
                    got >= 0.99, '%.2f%% of the pixels' % (100 * got))
        # `clip 47` of event 227 (the game 44 frames later): the glow over
        # the caster, the rings, the third target's flash.  The other side's
        # sprites differ there before the instruction.
        for k in (64, 180, 392):
            got, _ = scene_shot.compare(
                scene_shot.game_frame(rom, 227, 417 + k),
                scene_shot.our_frame(rom, 227, 373 + k))
            t.check('clip 47 casts Stop as the game does, %d' % k,
                    got >= 0.96, '%.2f%% of the pixels' % (100 * got))
        # `show_bg01 0` in place of a wait: the sky and the units stay
        hidden = scene_shot.poked(rom, 23, [(0x3C, bytes((0x0E, 0)))])
        got, _ = scene_shot.compare(scene_shot.game_frame(hidden, 23, 200),
                                    scene_shot.our_frame(hidden, 23, 200))
        t.check('show_bg01 0 hides the map as the game does', got >= 0.99,
                '%.1f%% of the pixels' % (100 * got))
        # `clip 51`, which event 2 reaches by a jump: the book, a title,
        # a drawing with the small ones on it (the game 10 frames sooner)
        cinema = scene_shot.poked(rom, 2, [(0x1A, bytes.fromhex('19800c'))])
        clip_at = (300, 760, 1000, 1900, 2500)
        for k, theirs, ours in zip(
                clip_at,
                scene_shot.game_frames(cinema, 2, [116 + k for k in clip_at]),
                scene_shot.our_frames(cinema, 2, [126 + k for k in clip_at])):
            got, _ = scene_shot.compare(theirs, ours)
            t.check('clip 51 shows the Grimoire as the game does, %d' % k,
                    got >= 0.999, '%.2f%% of the pixels' % (100 * got))
        # `leave_scene` there instead: the sky loses its gradient
        flat = scene_shot.poked(rom, 23, [(0x3C, bytes((0x0D, 0x6B)))])
        got, _ = scene_shot.compare(scene_shot.game_frame(flat, 23, 200),
                                    scene_shot.our_frame(flat, 23, 200))
        t.check('leave_scene flattens the sky as the game does', got >= 0.99,
                '%.1f%% of the pixels' % (100 * got))
    t.finish()


if __name__ == '__main__':
    main()
