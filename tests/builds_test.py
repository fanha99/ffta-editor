#!/usr/bin/env python3
"""Kinds of edit built as campaign.py builds them, seen in the game.

    python tests/builds_test.py [--boot]
    python tests/builds_test.py --trace IMAGE FOLDER    (used by --boot)

--boot adds the newbattle_test battle to every image and takes one frame of it,
with and without each edit: the deployment screen, or for an AI rule the screen
after the Goblin's turn.  A dispatch's pay is read from the game's RAM.  PNGs
are under build/test/builds/run/.

--boot also plays two things made with the editor's own code.  A new scene with
the steps of the Scenes page (turn, gestures, pose, stand, box corner, "at the
same time") is played by New Game (ffta/scene/preview.py), once whole and once
for each step left out or changed; where the script stands is read from the
game's RAM.  An added ability put into a learn list on the Learn lists page is
looked for in the battle menu of a unit that has it, and cast.
"""
import copy
import json
import os
import shutil
import struct
import sys
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

import testlib as t
from ffta import campaign, workspace
from ffta.core import mgba
from ffta.scene import cutscenes as cs, preview, scriptasm
from ffta.ui import scenedata
from ffta.core.build import B, ENC_REC, ENCOUNTERS
from ffta.field import mapdata, tmx
from ffta.gfx import sheets, sprites as sp
from ffta.gfx.screens_gba import read_indexed, write_indexed
import newbattle_test as nb
from ffta import savefile
import worldmap_data_boot as wm

GOBLIN_SET = 88
FRAME = 15100               # nobody placed yet, the Goblin on the screen
AFTER = 20100               # Waiting: the Goblin has had a turn
ATTACKS, OTHER, NEVER = 21, 2, 14       # AI rules
DISPATCH, PAY = 123, 1000               # a dispatch counted down in days
SPEC = {'battles': nb.SPEC['battles'][:1]}
# the added ability: Fire's copy at another cost, in the Viera archer's list
FIRE, ADDED, COST = 23, 347, 9
ARCHER_UNIT, ENTRY, METEOR = 5, '4 55', 466     # METEOR: a name id of ui.tsv
BOW_GRANT, ARCHER_JOB = 118, 33                 # the grant record of her bow
# the scene's waits have a length each, which says where the script stands
BASE, TURNED, GESTURED, LOOPING, STOOD, POSED, AGAIN, SIDE, JOINED = (
    31, 32, 33, 61, 34, 35, 36, 37, 38)
SAMPLES = (6, 12, 20, 28, 36, 44, 46, 48, 56, 100)  # frames into a command
VARIANTS = ('full', 'no-turn', 'no-gesture', 'no-pose', 'no-stand',
            'no-corner', 'waiting')
TEMPLATE = SPEC['battles'][0]['encounter']['template']

rom = t.rom()
W = t.work('builds', 'x')[:-2]
TRACING = sys.argv[1:2] == ['--trace']
if not TRACING:                 # a traced run plays an image kept there
    shutil.rmtree(W, ignore_errors=True)
    os.makedirs(W)


def build(**project):
    project.setdefault('new_battles', SPEC)
    if project['new_battles'] is None:
        del project['new_battles']
    return campaign.build(rom, project, W)[0].result()


base = None if TRACING else build()
images = {'base': base}         # seen on the deployment screen
waiting = {}                    # seen after the Goblin's first turn
returned = {}                   # read from RAM after a dispatch is back


def sheet():
    """The Goblin's sprite sheet in other colours of its own palette."""
    folder = os.path.join(W, 'sheet')
    os.makedirs(folder)
    b = sp.bases(rom)
    sheets.export_set(rom, GOBLIN_SET, folder, b, sheets.palettes(rom, b))
    t.check('an unedited sprite sheet changes nothing',
            build(sheets=[folder]) == base)
    path = os.path.join(folder, sheets.SHEET)
    rows, pal = read_indexed(path)
    write_indexed(path, [[1 + (v + 6) % 15 if v else 0 for v in r]
                         for r in rows], pal, transparent=[0])
    images['sheet'] = build(sheets=[folder])
    t.check('the recoloured sheet is written', images['sheet'] != base)


def tiled():
    """The battle's map through Tiled and back, then with a block of its
    ground layer filled with one tile."""
    folder = os.path.join(W, 'tiled')
    number = rom[ENCOUNTERS - B + TEMPLATE * ENC_REC + 2]
    mapdata.write_dir(mapdata.read_map(rom, number),
                      os.path.join(folder, 'map'))
    tmx.export(os.path.join(folder, 'map'), folder)
    path = os.path.join(folder, 'map.tmx')

    def through(name):
        out = os.path.join(folder, name)
        tmx.import_(path, out)
        return build(edited_maps={str(number): out})

    images['tmx-same'] = through('same')

    with open(path, encoding='utf-8') as f:
        text = f.read()
    start = text.index('<data encoding="csv">', text.index('name="ground"'))
    start = text.index('\n', start) + 1
    end = text.rindex('\n', start, text.index('</data>', start))
    rows = [r.rstrip(',').split(',') for r in text[start:end].split('\n')]
    tile = rows[42][42]                 # around the deployment tile
    for row in rows[40:48]:
        row[36:48] = [tile] * 12
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text[:start] + ',\n'.join(map(','.join, rows)) + text[end:])
    images['tmx-edit'] = through('edit')
    t.check('the edit made in the .tmx is written',
            images['tmx-edit'] != images['tmx-same'])


def deploy():
    """The start tiles of the template encounter, two of them moved, in a
    battle that states none of its own."""
    folder = os.path.join(W, 'battles')
    code, out = t.tool('ffta.battle.battles', t.ROM, 'dump', folder)
    if not t.check('the battle sheets are written', code == 0, out[-400:]):
        return
    plain = copy.deepcopy(SPEC)
    del plain['battles'][0]['encounter']['deploy']
    images['deploy-same'] = build(battles=folder, new_battles=plain)
    t.check('unedited battle sheets change nothing',
            images['deploy-same'] == build(new_battles=plain))
    path = os.path.join(folder, 'encounters.tsv')
    with open(path, encoding='utf-8-sig') as f:
        rows = [r.split('\t') for r in f.read().split('\n')]
    cell = next(r for r in rows if r[0] == str(TEMPLATE))
    column = rows[0].index('deploy')
    tiles = cell[column].split()
    cell[column] = ' '.join(['9,8', '9,9'] + tiles[2:])
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(map('\t'.join, rows)))
    images['deploy-edit'] = build(battles=folder, new_battles=plain)
    t.check('the moved start tiles are written',
            images['deploy-edit'] != images['deploy-same'])


def ai():
    """The rule of Goblin Punch and most attacks judged like the rule that
    never wants the move; as a control, another rule."""
    plain = os.path.join(W, 'ai')
    code, out = t.tool('ffta.battle.ai', 'dump', t.ROM, plain)
    if not t.check('the AI sheets are written', code == 0, out[-400:]):
        return
    t.check('unedited AI sheets change nothing', build(ai=plain) == base)
    for name, rule in (('ai-never', ATTACKS), ('ai-other', OTHER)):
        folder = os.path.join(W, name)
        shutil.copytree(plain, folder)
        path = os.path.join(folder, 'ai_rules.tsv')
        with open(path, encoding='utf-8') as f:
            rows = [r.split('\t') for r in f.read().split('\n')]
        next(r for r in rows if r[0] == str(rule))[1] = str(NEVER)
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write('\n'.join(map('\t'.join, rows)))
        waiting[name] = build(ai=folder)
        t.check('rule %d judged like %d is written' % (rule, NEVER),
                waiting[name] != base)


def dispatch():
    """The money a dispatch mission pays, in missions.tsv."""
    folder = os.path.join(W, 'stats')
    code, out = t.tool('ffta.gamedata.stats', t.ROM, 'dump', folder)
    if not t.check('the game data sheets are written', code == 0, out[-400:]):
        return
    t.check('unedited game data sheets change nothing',
            build(stats=folder, new_battles=None) == rom)
    path = os.path.join(folder, 'missions.tsv')
    with open(path, encoding='utf-8-sig') as f:
        rows = [r.split('\t') for r in f.read().split('\n')]
    cell = next(r for r in rows if r[0] == str(DISPATCH))
    column = rows[0].index('gil')
    was = int(cell[column])
    cell[column] = str(was + PAY)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(map('\t'.join, rows)))
    returned['gil'] = build(stats=folder, new_battles=None)
    t.check('the dispatch pay is written', returned['gil'] != rom)


def held(sav):
    """`sav` with Montblanc away on the dispatch, a day left to it."""
    unit = savefile.UNIT + savefile.UNIT_STRIDE
    record = ((DISPATCH | 1 << 10).to_bytes(3, 'little')
              + bytes([0xFF, 0, 0, 1, 0]))
    for offset, value in (
            (0x21C8, record + bytes(8)),            # the list's one node
            (0x25C8, (0x020021C8).to_bytes(4, 'little') + bytes(8)),
            (0x28C8, (0x020025C8).to_bytes(4, 'little')),
            (unit + 0x16, DISPATCH.to_bytes(2, 'little')),
            (unit + 0x28, bytes([4]))):
        sav = wm.poke(sav, offset, value)
    return sav


def scene_steps(scenes, key, without):
    """The steps of the Scenes page, `without` naming what is left out."""
    new = scenedata.new_step

    def wait(n):
        return dict(new('wait', 2), frames=n)

    def step(name, *steps):
        return [] if without == name else list(steps)

    corners = (0, 0) if without == 'no-corner' else (130, 146)
    walk = dict(new('walk', 8), x=11, y=8, facing=1)
    if without != 'waiting':
        walk['side'] = True             # "At the same time"
    return (scenes.steps(key)[:-1]      # the opening without its line
            + [dict(new('place', 2), x=8, y=7),
               dict(new('place', 8), x=12, y=4, facing=2),
               new('camera', 2), wait(BASE)]
            + step('no-turn', dict(new('turn', 2), facing=1))
            + [wait(TURNED)]
            + step('no-gesture', new('gesture', 2))
            + [wait(GESTURED)]
            + step('no-gesture', dict(new('gesture', 2), mode=1))
            + [wait(LOOPING), new('stand', 2), wait(STOOD)]
            + step('no-pose', dict(new('pose', 2), anim=8, picture=0))
            + [wait(POSED)]
            + step('no-stand', new('stand', 2))
            + [wait(AGAIN),
               dict(new('say', 2, 'First box.'), flags=corners[0]),
               dict(new('say', 2, 'Second box.'), flags=corners[1]),
               walk, dict(new('turn', 2), facing=3), wait(SIDE),
               new('join', 2), wait(JOINED), new('say', 2, 'Done.')])


def scene_images():
    """{variant: an image whose New Game plays the scene}."""
    folder = os.path.join(W, 'scene-ws')
    workspace.create(t.ROM, folder)
    scenes = scenedata.Scenes(workspace.Workspace(folder))
    key, text = scenes.new_file('Opening', 2, 'Hello!')
    scenes.write(key, text)
    out = {}
    for name in VARIANTS:
        scenes.write(key, text)
        steps = scene_steps(scenes, key, name)
        scenes.write(key, scenes.with_steps(key, steps))
        if name == 'full':
            read = scenes.steps(key)
            t.check('the page reads back the steps it wrote',
                    scenedata.lines_of(read) == scenedata.lines_of(steps)
                    and not any(x['op'] == 'other' for x in read), read)
        b = campaign.build(rom, {
            'scenes': [os.path.join(scenes.folder, key)],
            'new_battles': {'battles': [dict(nb.WINDOW, event='Opening')]}},
            folder)[0]
        out[name] = preview.image_of(b.result(), b.scenes['Opening'])
    return out


def instructions(image):
    """[(offset, words)] of the script New Game plays in `image`."""
    group, script, _ = preview.entry_of(image, preview.OPENING)
    table = cs.groups(image, cs.archive_base(image))[group - 1]
    at = table - B + struct.unpack_from('<I', image, table - B + script * 4)[0]
    lengths, out, p = scriptasm.lengths(image), [], 0
    while not out or out[-1][1][0] != 'finish':
        n = lengths[image[at + p]]
        line = scriptasm.dumps(image[at + p:at + p + n], lengths)
        out.append((p, line.strip().split('\n')[-1].split()[1:]))
        p += n
    return out


def trace(path, folder):
    """Play the image's scene, tapping A when the script stands still.  Leaves
    trace.json ([frame, position of the script, positions of its children] on
    each change), eP.png (the last frame at position P), mP_F.png (F frames
    after it came to P) and end.png (600 frames after `event` 3).  A position
    is the offset of the next instruction: at P the one before P is running."""
    from research.scene_trace import Ram        # one game per process
    with open(path, 'rb') as f:
        image = f.read()
    battle = next(p for p, w in instructions(image) if w == ['event', '3']) + 2
    core = mgba.Core(mgba.CORE, path)
    ram, out, began, since, last, shown = Ram(core), [], None, 0, None, None

    def save(name, picture):
        # turned into colours only here: it is slow, a frame at a time
        core.picture = picture
        rgb = core.rgb()[2]
        Image.frombytes('RGB', (240, 160), rgb).save(
            os.path.join(folder, name + '.png'))

    for frame in range(1, 9000):
        if began is None:
            core.keys = mgba.demo_keys(frame)
        else:
            still = frame - since
            core.keys = 0x3FE if still > 150 and still % 40 < 4 else 0x3FF
        core.want = True
        core.lib.retro_run()
        ram.refresh()
        scripts = ram.scripts()
        if began is None:
            if not scripts:
                continue
            began = since = frame
        root = scripts[0][1] if scripts else None
        now = [root, [s[1] for s in scripts[1:]]]
        picture = core.picture
        if not out or out[-1][1:] != now:
            out.append([frame - began] + now)
        if root != last:
            if last is not None:
                save('e%d' % last, shown)
            since, last = frame, root
        if frame - since in SAMPLES:
            save('m%s_%d' % (root, frame - since), picture)
        shown = picture
        if root is None or root == battle and frame - since == 600:
            save('end', picture)
            break
    with open(os.path.join(folder, 'trace.json'), 'w') as f:
        json.dump(out, f)


def scene_checks(folders, images):
    traces, codes = {}, {}
    for name, folder in folders.items():
        with open(os.path.join(folder, 'trace.json')) as f:
            traces[name] = json.load(f)
        codes[name] = instructions(images[name])

    def after(name, *words, **kw):
        """The position at which the nth such instruction is running."""
        code = codes[name]
        return [q for (_, w), (q, _) in zip(code, code[1:])
                if w[:len(words)] == list(words)][kw.get('nth', 0)]

    def shot(name, at):
        with Image.open(os.path.join(folders[name], at + '.png')) as im:
            return im.convert('RGB')

    def end_of(name, wait):
        return shot(name, 'e%d' % after(name, 'wait', str(wait)))

    def marche(image):
        return image.crop((108, 62, 132, 100)).tobytes()

    def same(wait, a='full', b=None, other=None):
        return marche(end_of(a, wait)) == marche(end_of(b or a, other or wait))

    reached = {}
    for name, rows in traces.items():
        battle = after(name, 'event', '3')
        reached[name] = any(r[1] == battle for r in rows) and os.path.exists(
            os.path.join(folders[name], 'end.png'))
    t.check('every scene gets to the battle', all(reached.values()), reached)
    t.check('the runs look alike before the first step tried',
            all(same(BASE, 'full', name) for name in VARIANTS))
    t.check('turn: the character faces another way, and not without the step',
            not same(TURNED, other=BASE) and same(TURNED, 'no-turn', other=BASE))
    arm = after('full', 'animate')
    once = marche(shot('full', 'm%d_20' % arm))
    t.check('gesture: the character moves while it plays',
            once != marche(end_of('full', TURNED))
            and once != marche(end_of('no-gesture', TURNED)),
            folders['full'])

    def pictures(name):
        at = after(name, 'wait', str(LOOPING))
        return {marche(shot(name, 'm%d_%d' % (at, f))) for f in SAMPLES if f <= LOOPING}

    t.check('gesture repeated: it goes on through the next wait',
            len(pictures('full')) > 1 and len(pictures('no-gesture')) == 1,
            str([len(pictures(n)) for n in ('full', 'no-gesture')]))
    t.check('stand: the repeated gesture ends', same(STOOD, other=TURNED))
    t.check('pose: the picture is held, and not without the step',
            not same(POSED, other=STOOD)
            and same(POSED, 'no-pose', other=STOOD))
    t.check('stand: the pose ends, and stays without the step',
            same(AGAIN, other=STOOD)
            and not same(AGAIN, 'no-stand', other=STOOD)
            and same(AGAIN, 'no-stand', other=POSED))

    def box(name, nth):
        """(left, top) half of the screen the dialogue box covers."""
        at = after(name, 'message', nth=nth)
        with_box = shot(name, 'm%d_100' % at)
        clean = end_of(name, AGAIN)
        area = [(x, y) for x in range(0, 240, 2) for y in range(0, 160, 2)
                if with_box.getpixel((x, y)) != clean.getpixel((x, y))]
        if len(area) < 500:
            return None
        return (sum(x for x, _ in area) / len(area) < 120,
                sum(y for _, y in area) / len(area) < 80)

    corners = [box('full', 0), box('full', 1)]
    t.check('box corner: top right and bottom right, top left without',
            corners == [(False, True), (False, False)]
            and [box('no-corner', 0), box('no-corner', 1)]
            == [(True, True)] * 2,
            str((corners, box('no-corner', 0), box('no-corner', 1))))

    def moments(name):
        """Frames at which: the walk starts, the turn after it starts, that
        turn's wait is over, the walk is over, wait_all is passed."""
        rows = traces[name]
        walk = after(name, 'walk_to')
        turn = after(name, 'facing', nth=0 if name == 'no-turn' else 1)
        join = after(name, 'wait_all')
        side = any(r[2] for r in rows)
        started = next(r[0] for r in rows
                       if (r[2] if side else r[1] == walk))
        turned = next(r[0] for r in rows if r[1] == turn)
        waited = next(r[0] for r in rows
                      if r[1] is not None
                      and r[1] > after(name, 'wait', str(SIDE)))
        over = next((r[0] for r in rows if r[0] > started and not r[2]),
                    None) if side else turned
        passed = next(r[0] for r in rows if r[1] is not None and r[1] > join)
        return started, turned, waited, over, passed

    f, w = moments('full'), moments('waiting')
    t.check('at the same time: the next step runs while the walk goes on',
            f[1] - f[0] <= 2 and f[2] < f[3] - 60, str(f))
    t.check('wait for everyone holds until the walk is over',
            f[2] < f[3] <= f[4] <= f[3] + 3, str(f))
    t.check('control: waited for, the walk ends before the next step',
            not any(r[2] for r in traces['waiting']) and w[1] - w[0] > 100,
            str(w))

    def moogle(name, wait):
        return end_of(name, wait).crop((130, 60, 200, 140)).tobytes()

    t.check('the walker is on the way in one and arrived in the other, '
            'and there in both after the join',
            moogle('full', SIDE) != moogle('waiting', SIDE)
            and moogle('full', JOINED) == moogle('waiting', JOINED))


def ability_images():
    """An added ability put into the archer's learn list, made in the window:
    {name: image}."""
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtWidgets import QApplication
    from ffta.ui import app
    folder = os.path.join(W, 'ability-ws')
    workspace.create(t.ROM, folder)
    with open(os.path.join(folder, 'new_battles.json'), 'w') as f:
        json.dump(SPEC, f)
    qt = QApplication.instance() or QApplication([])
    window = app.Window(settings=False)
    errors = []
    window.fail = errors.append
    window.rom_path = lambda: t.ROM
    window.load(folder)

    def pick(name, value):
        box = window.editors[name]
        box.setCurrentIndex(box.findData(value))
        box.activated.emit(box.currentIndex())

    window.show_table('abilities', FIRE)
    window.add_record(FIRE)
    added = window.current
    window.commit('mp', str(COST))
    window.show_table('learn', ENTRY)
    pick('ref', added)
    pick('name_id', METEOR)         # the page filled in "Fire"
    out = {'ability': window.ws.build()[0].result()}
    pick('ref', FIRE)
    pick('name_id', METEOR)
    out['ability-fire'] = window.ws.build()[0].result()
    pick('ref', added)
    pick('name_id', METEOR)
    page = window.tables['learn']
    t.check('the Learn lists page puts the added ability into the list',
            not errors and added == ADDED
            and page.get(ENTRY, 'ref') == str(ADDED), errors)

    # the archer's bow teaches it too
    path = os.path.join(folder, 'stats', 'grants.tsv')
    with open(window.ws.was('stats/grants.tsv'), encoding='utf-8-sig') as f:
        rows = [r.split('\t') for r in f.read().split('\n')]
    cell = next(r for r in rows if r[0] == str(BOW_GRANT))
    for column, value in (('count', 3), ('job2', ARCHER_JOB),
                          ('entry2', ENTRY.split()[1])):
        cell[rows[0].index(column)] = str(value)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(map('\t'.join, rows)))
    out['ability-bow'] = window.ws.build()[0].result()
    window.undo.clear()
    return out


def taught_save(game, name, image):
    """The world-map save of a new game of `image`: what equipment teaches is
    stored in the unit, set by the game as the item is given."""
    path, out = game.path(name + '.gba'), game.path(name + '.sav')
    with open(path, 'wb') as f:
        f.write(image)
    if os.path.exists(out):
        os.remove(out)
    code, said = t.tool('ffta.savefile', 'newgame', path, out,
                        '--recomp', t.RECOMP)
    if code:
        raise SystemExit('savefile.py newgame failed:\n' + said)
    with open(out, 'rb') as f:
        return wm.world_save(f.read())


def taught(sav):
    """Bit 7 of the entry in the archer's record."""
    at = savefile.UNIT + ARCHER_UNIT * savefile.UNIT_STRIDE + 0x40
    return savefile.newest(sav)[0].data[at + int(ENTRY.split()[1])] >> 7


def ability_jobs(game, sav, images):
    """[(name, image, save, keys, frames)] of the archer's first turn."""
    bow = taught_save(game, 'new-game-bow', images['ability-bow'])
    t.check('a new game gives the archer what her bow now teaches',
            (taught(bow), taught(sav)) == (1, 0),
            str((taught(bow), taught(sav))))
    plain, mastered = game.path('plain.sav'), game.path('mastered.sav')
    with open(plain, 'wb') as f:
        f.write(sav)
    if os.path.exists(mastered):
        os.remove(mastered)
    code, out = t.tool('ffta.savefile', 'set', plain, mastered, '--ability',
                       '%d.%s=mastered' % (ARCHER_UNIT, ENTRY.split()[1]),
                       '--data', os.path.join(W, 'ability-ws'))
    if code:
        raise SystemExit('savefile.py set failed:\n' + out)
    with open(mastered, 'rb') as f:
        mastered = f.read()
    a, down, left = wm.A, wm.DOWN, wm.LEFT
    # Action, Aim, the second entry, the unit beside, A, Do it
    presses = [k for k in nb.keys() if k[0] <= 18800]
    presses += [(19000, down), (19100, a), (19300, down), (19500, a),
                (19900, left), (20100, a), (21000, a), (21400, a)]
    menu, cast = [19400], [19400, 21500, 22200]    # 21500: its banner
    return [('learnt', images['ability'], mastered, presses, cast),
            ('learnt-fire', images['ability-fire'], mastered, presses, cast),
            ('unlearnt', images['ability'], sav, presses, menu),
            ('bow', images['ability-bow'], bow, presses, menu),
            ('plain-learnt', base, mastered, presses, menu),
            ('plain-unlearnt', base, sav, presses, menu)]


def ability_checks(seen):
    def crop(name, frame, box):
        data = seen[name][frame][-240 * 160 * 3:]
        return Image.frombytes('RGB', (240, 160), data).crop(box).tobytes()

    def menu(name):
        return crop(name, 19400, (150, 96, 240, 160))

    mp = (48, 126, 130, 139)
    t.check('control: the game lists its own entry for who has mastered it',
            menu('plain-learnt') != menu('plain-unlearnt'))
    t.check('the added ability is listed under the name the entry gives',
            menu('learnt') != menu('plain-learnt')
            and menu('learnt') != menu('plain-unlearnt'),
            'build/test/builds/run/learnt_19400.png')
    t.check('it is not listed for who has not learnt it',
            menu('unlearnt') == menu('plain-unlearnt'))
    t.check('a bow that teaches it lists it too',
            menu('bow') == menu('learnt'))
    t.check('it is cast, at its own MP cost',
            crop('learnt', 22200, mp) != crop('learnt', 19400, mp)
            and crop('learnt', 22200, mp) != crop('learnt-fire', 22200, mp)
            and crop('learnt', 19400, mp) == crop('learnt-fire', 19400, mp),
            'build/test/builds/run/learnt_22200.png')


def boot():
    scenes, abilities = scene_images(), ability_images()
    game = wm.Game(t.RECOMP, os.path.join(W, 'run'))
    with open(t.new_game_save(), 'rb') as f:
        sav = wm.world_save(f.read())

    tough = sav                 # nobody falls while Waiting
    for i in range(6):
        for off in (0x18, 0x1A, 0x22, 0x26):    # HP, its maximum, defences
            tough = wm.poke(tough, savefile.UNIT + i * savefile.UNIT_STRIDE
                            + off, (999).to_bytes(2, 'little'))
    waiting['ai-base'] = base
    jobs = [(n, d, sav, nb.keys(), FRAME) for n, d in images.items()]
    jobs += [(n, d, tough, nb.survive_keys(), AFTER)
             for n, d in waiting.items()]

    def shot(job):
        name, image, save, keys, frame = job
        path = game.path(name + '.gba')
        with open(path, 'wb') as f:
            f.write(image)
        data = game.frames(name, path, save, keys, [frame])[frame]
        return name, data[-240 * 160 * 3:]

    away = held(sav)
    travel = wm.TRAVEL_KEYS[:-4] + [(f, wm.A) for f in range(8700, 10500, 200)]

    def money(job):
        name, image = job
        path = game.path(name + '.gba')
        with open(path, 'wb') as f:
            f.write(image)
        ram = game.peek(name, path, away, travel, 10800)
        return name, ram and struct.unpack_from('<I', ram, savefile.MONEY)[0]

    def cast(job):
        name, image, save, keys, frames = job
        path = game.path(name + '.gba')
        with open(path, 'wb') as f:
            f.write(image)
        return name, game.frames(name, path, save, keys, frames)

    def play(item):
        name, image = item
        folder = os.path.join(W, 'run', 'scene-' + name)
        os.makedirs(folder)
        path = os.path.join(folder, 'scene.gba')
        with open(path, 'wb') as f:
            f.write(image)
        code, out = t.tool('builds_test.py', '--trace', path, folder)
        if code:
            raise SystemExit('scene %s did not play:\n%s' % (name, out))
        return name, folder

    with ThreadPoolExecutor(6) as pool:
        later = pool.map(money, dict(original=rom, **returned).items())
        played = pool.map(play, scenes.items())
        learnt = pool.map(cast, ability_jobs(game, sav, abilities))
        seen = dict(pool.map(shot, jobs))
        paid = dict(later)
        folders, casts = dict(played), dict(learnt)

    scene_checks(folders, scenes)
    ability_checks(casts)

    def changed(name, against='base'):
        """(x, y) of every pixel that differs."""
        a, b = seen[name], seen[against]
        return [(i % 240, i // 240) for i in range(240 * 160)
                if a[3 * i:3 * i + 3] != b[3 * i:3 * i + 3]]

    found = changed('sheet')
    t.check('the recoloured unit shows where it stands and nowhere else',
            found and all(88 <= x < 124 and 44 <= y < 88 for x, y in found),
            '%d pixels, %s..%s' % (len(found), min(found, default=None),
                                   max(found, default=None)))
    t.check('a map through Tiled and back looks the same',
            not changed('tmx-same'))
    found = changed('tmx-edit')
    t.check('tiles changed in the .tmx show',
            len(found) > 500 and all(y < 110 for _, y in found),
            len(found))
    found = changed('deploy-edit', 'deploy-same')
    t.check('moved start tiles show on the deployment screen',
            len(found) > 500, len(found))
    found = changed('ai-never', 'ai-base')
    t.check('a rule never wanted: the Goblin walks off and the HP stays whole',
            len(found) > 500
            and any(48 <= x < 120 and 120 <= y < 130 for x, y in found),
            len(found))
    t.check('control: another rule leaves the turn as it was',
            not changed('ai-other', 'ai-base'))
    t.check('the dispatch returns and pays what missions.tsv says',
            None not in paid.values()
            and paid['gil'] - paid['original'] == PAY, paid)


if sys.argv[1:2] == ['--trace']:
    trace(sys.argv[2], sys.argv[3])
else:
    sheet()
    tiled()
    deploy()
    ai()
    dispatch()
    if '--boot' in sys.argv:
        boot()
    t.finish()
