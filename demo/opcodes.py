#!/usr/bin/env python3
"""One short scene per cutscene opcode, run in mGBA and joined into a video.

    python demo/opcodes.py [out folder] [--only name,name]

Writes into the folder (default build/cutscene/opcodes):
    scripts/NN_name.txt   the clip's whole script, as scriptasm reads it
    opcodes.mp4           every clip in order, captioned (no sound)
    sheet_N.png           eight frames a clip, to check them at a glance

Each clip is its own image built like demo/make.py, so one that hangs does not
stop the others.  Needs the mGBA core, Pillow and OpenCV.
"""
import multiprocessing
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..'))

import make
from ffta.core import mgba
from ffta.core.rompath import take_rom
from ffta.scene import scriptasm

FIRST, STEP = 860, 4                        # recording starts, frames a picture
ME, BIP = 2, 86                             # Marche, and the demo's robot

HEAD = ['set_flag 1408 1', 'set_flag 2 1', 'set_battle 1', 'setmap 163',
        'maptype 1', 'place 2 6/9 0 0/2 0', 'place 86 10/7 2 0/2 0', 'bgm 24',
        'volume 100 1 1', 'camera 136 284 1 0', 'brightness 19 60 100',
        'wait 60']
SHOW = ['camera 136 284 1 0', 'brightness 19 60 100', 'wait 30']
BARE = ['set_flag 1408 1', 'set_flag 2 1', 'set_battle 1']
TAIL = ['@stay:', 'wait 60', 'goto @stay', 'end']

CLIPS = []


def clip(name, title, body, frames=420, talk=(), head=None, press=110,
         tail=True):
    CLIPS.append(dict(name=name, title=title, body=body, frames=frames,
                      talk=talk, head=HEAD if head is None else head,
                      press=press, tail=tail))


def say(n, corner=128, who=ME):
    """Line n of the clip's talk; filled in at build time."""
    return '{%d %d %d}' % (n, who, corner)


def branch(test, name):
    """Run a branch opcode and say which way it went."""
    return ['%s @%s_yes' % (test, name), say(0), 'goto @%s_done' % name,
            '@%s_yes:' % name, say(1), '@%s_done:' % name, 'wait 20']


NO_YES = ('Khong nhay.', 'Da nhay!')

# ---------------------------------------------------------------- actors
clip('place', 'Tạo nhân vật: place, place5 (cần load_units)', [
    'wait 30', 'place 87 4/9 3 0/2 0', 'wait 40', 'load_units',
    'place5 15 8/11 2 1', 'wait 90'], 260)
clip('show_hide', 'hide / show: ẩn và hiện', [
    'wait 30', 'hide 2', 'wait 60', 'show 2', 'wait 40', 'hide 86', 'wait 60',
    'show 86', 'wait 40'], 280)
clip('remove', 'remove_actor: xóa nhân vật', [
    'wait 40', 'remove_actor 86', 'wait 60', 'remove_actor 0', 'wait 60'], 220)

# ---------------------------------------------------------------- movement
clip('walk_to', 'walk_to: đi tới ô (tốc độ = subunit/khung)', [
    'walk_to 2 9 9 0 0 1', 'wait 20', 'walk_to 2 9 5 2 0 2', 'wait 20',
    'walk_to 2 6 9 1 0 4', 'wait 30'], 480)
clip('walk_by', 'walk_by: đi một đoạn, 32 = 1 ô', [
    'wait 20', 'walk_by 2 96 0 0 0 2', 'wait 20', 'walk_by 2 0 -96 2 0 2',
    'wait 20', 'walk_by 2 -96 96 1 0 2', 'wait 30'], 440)
clip('slide', 'slide_by / slide_to: trượt, không bước chân', [
    'wait 20', 'slide_by 2 96 0 1 2', 'wait 20', 'slide_by 2 -96 0 1 2',
    'wait 20', 'slide_to 2 6 5 1 2', 'wait 30'], 460)
clip('move_teleport', 'move_by (x, y, độ cao) / teleport', [
    'wait 20', 'move_by 2 16 0 0', 'wait 30', 'move_by 2 0 16 0', 'wait 30',
    'move_by 2 0 0 48', 'wait 30', 'move_by 2 0 0 -48', 'wait 30',
    'teleport 2 4 4', 'wait 40', 'teleport 2 keep 9', 'wait 40'], 340)
clip('height', 'change_height: nâng và hạ dần', [
    'wait 20', 'change_height 2 64 1 2', 'wait 40',
    'change_height 2 65472 1 2', 'wait 40'], 360)
clip('spawn', 'spawn / wait_all: hai người đi cùng lúc', [
    'wait 20', 'spawn @other', 'walk_to 2 9 9 0 0 1', 'wait_all', say(0),
    'goto @over', '@other:', 'walk_to 86 7 7 2 0 1', 'end', '@over:'], 420,
    ('Cung den noi!',))
clip('spawn_kind', 'spawn_as / wait_kind / stop_children', [
    'spawn_as 1 @a', 'spawn_as 2 @b', 'wait_kind 1', say(0), 'stop_children',
    say(1), 'goto @over',
    '@a:', 'walk_to 2 9 9 0 0 2', 'end',
    '@b:', 'walk_to 86 3 7 2 0 1', 'walk_to 86 10 7 3 0 1', 'goto @b', 'end',
    '@over:'], 480, ('A da toi, B van di.', 'B bi dung lai.'))

# ---------------------------------------------------------------- paths
clip('path_walk', 'path_line + path_walk: đi theo đường', [
    'path_line 6/9 9/9 0', 'path_line 9/9 9/5 1', 'wait 20',
    'path_walk 2 16 0', 'refresh 2', 'path_walk 2 17 0', 'refresh 2',
    'wait 30'], 420)
clip('path_more', 'path_line_from / path_join / path_walk_range / path_move', [
    'path_line_from 2 9/9 0', 'path_line 9/9 9/5 1', 'path_join 0/1 2',
    'wait 20', 'path_walk_range 2 18 1', 'refresh 2', 'wait 30',
    'path_line 10/7 10/11 3', 'path_move 86 19 0 1/0', 'wait 40'], 520)
clip('path_load', 'path_load: đường có sẵn trong ROM', [
    'path_load 1 1', 'wait 20', 'path_walk_range 2 16 1', 'refresh 2',
    'wait 30'], 440)

# ---------------------------------------------------------------- facing, poses
clip('facing', 'facing: quay mặt 0 1 2 3', [
    'wait 20', 'facing 2 1 1', 'wait 40', 'facing 2 2 1', 'wait 40',
    'facing 2 3 1', 'wait 40', 'facing 2 0 1', 'wait 40'], 300)
clip('lookat', 'lookat / set_facing + refresh', [
    'wait 30', 'lookat 2 86', 'wait 60', 'set_facing 2 2', 'refresh 2',
    'wait 60', 'set_facing 2 0', 'refresh 2', 'wait 40'], 280)
clip('animate', 'animate: diễn một cử chỉ rồi chờ', [
    'wait 20', 'animate 2 1 0', 'wait 30', 'animate 2 33 0', 'wait 30',
    'animate 2 35 0', 'wait 30', 'animate 2 43 0', 'wait 30',
    'animate 2 49 0', 'wait 40'], 500)
clip('set_animation', 'set_animation: đổi tư thế, không chờ', [
    'wait 20', 'set_animation 2 8 0', 'wait 70', 'set_animation 2 34 0',
    'wait 70', 'set_animation 2 10 0', 'wait 70', 'set_animation 2 0 0',
    'wait 40'], 340)

# ---------------------------------------------------------------- actor looks
clip('palette', 'actor_palette / _set / reset_palette: nhuộm màu', [
    'wait 20', 'actor_palette 2 0 100 30', 'wait 60', 'reset_palette 2',
    'wait 30', 'actor_palette 2 100 0 30', 'wait 60', 'reset_palette 2',
    'wait 30', 'actor_palette_set 86 1 50', 'wait 80'], 360)
clip('blend', 'blend_on / actor_blend / fade_alpha: bán trong suốt', [
    'blend_on', 'actor_blend 2 1', 'fade_alpha 16 0 1', 'wait 30',
    'fade_alpha 0 16 60', 'wait 30', 'fade_alpha 16 0 60', 'wait 30',
    'actor_blend 2 0', 'blend_off', 'wait 30'], 340)
clip('actor_flags', 'actor_flags: bit nội bộ (không thấy gì)', [
    'wait 30', 'actor_flags 2 0 1', 'walk_to 2 9 9 0 0 2',
    'actor_flags 2 0 0', 'wait 30'], 260)

# ---------------------------------------------------------------- camera
clip('camera', 'camera: tới điểm x, y', [
    'wait 20', 'camera 60 284 3 2', 'wait 60', 'camera 220 284 3 2',
    'wait 60', 'camera 136 200 3 2', 'wait 60', 'camera 136 284 1 60',
    'wait 60'], 520)
clip('camera_on', 'camera_on: theo nhân vật', [
    'wait 20', 'camera_on 86 0 2', 'wait 60', 'camera_on 2 0 2', 'wait 30',
    'spawn @f', 'walk_to 2 9 3 2 0 1', 'goto @over', '@f:',
    'camera_on 2 3 32', 'end', '@over:', 'wait 40'], 480)
clip('shake', 'shake / shake_off: rung màn hình', [
    'wait 30', 'shake 3 4 8 1', 'wait 90', 'shake_off', 'wait 40'], 220)

# ---------------------------------------------------------------- dialogue
clip('message', 'message: góc 128, 130, 144, 146, 164', [
    say(0, 128), say(1, 130, BIP), say(2, 144), say(3, 146, BIP),
    say(4, 164)], 720,
    ('Goc 128.', 'Goc 130.', 'Goc 144.', 'Goc 146.', 'Goc 164.'), press=130)
clip('auto_advance', 'auto_advance: hộp thoại tự lật (cờ 594)', [
    'set_flag 594 1', 'auto_advance 90', say(0), 'auto_advance 90',
    say(1, 146, BIP), 'set_flag 594 0', 'wait 30'], 420,
    ('Toi tu dong.', 'Khong can bam nut.'), press=None)
clip('centered', 'message_centered: chữ giữa màn hình', [
    'wait 20', 'message_centered 13', 'wait 30', 'message_centered 14',
    'wait 30'], 420, press=130)
clip('notice', 'notice: hộp thông báo', [
    'wait 20', 'notice 1', 'wait 30', 'notice 173', 'wait 30',
    'if_first_choice @one', say(0), 'goto @over', '@one:', say(1), '@over:'],
    520, ('Chon dong 2.', 'Chon dong 1.'), press=130)
clip('wait', 'wait / wait_long / wait_key: chờ', [
    'set_animation 2 8 0', 'wait 60', 'set_animation 2 0 0', 'wait_long 90',
    'set_animation 2 34 0', 'wait_key', 'set_animation 2 0 0', 'wait 30'],
    360, press=240)
clip('banner', 'mission_banner: bảng "Mission"', [
    'wait 20', 'mission_banner 0', 'wait 60'], 320)

# ---------------------------------------------------------------- screen
clip('brightness', 'brightness / fade_default: tối và sáng', [
    'wait 20', 'brightness 49 60 0', 'wait 30', 'brightness 19 60 100',
    'wait 30', 'brightness 35 40 50', 'wait 40', 'brightness 19 40 100',
    'wait 20', 'fade_default', 'wait 60'], 480)
clip('show_bg01', 'show_bg01: tắt / bật lớp nền', [
    'wait 30', 'show_bg01 0', 'wait 60', 'show_bg01 1', 'wait 60'], 240)
clip('weather', 'weather: 1, 2, rồi 0', [
    'weather 1', 'wait 150', 'weather 2', 'wait 150', 'weather 0', 'wait 40'],
    460)
clip('scene_change', 'leave_scene / setmap / maptype: đổi bản đồ', [
    'wait 30', 'brightness 49 40 0', 'leave_scene', 'remove_actor 0',
    'restore_screen 1', 'setmap 3', 'maptype 0', 'camera 136 192 1 0',
    'brightness 19 40 100', 'wait 90'], 420)
clip('reset_view', 'reset_view / picture: thẻ toàn màn hình', [
    'brightness 49 40 0', 'reset_view', 'wait 20',
    'picture 0 0 90 0 90 0 90 1', 'picture 90 0 90 1 90 1 90 1'], 700,
    press=None)
clip('gate', 'gate: cổng chuyển động', [
    'wait 20', 'gate 100', 'sfx 622 255', 'wait 120'], 420)

# ---------------------------------------------------------------- effects, sound
clip('effects', 'clip_open / clip_actor / clip / clip_wait / clip_close', [
    'clip_open', 'clip_actor 2', 'clip 49', 'clip_wait', 'clip 45',
    'clip_wait', 'clip 46', 'clip_wait', 'clip_close', 'wait 30'], 720)
clip('vanish', 'vanish: nhân vật nhấp nháy rồi biến mất', [
    'wait 20', 'clip_open', 'vanish 86', 'clip_close', 'wait 60'], 420)
clip('judge', 'entrance_tile / judge_entrance: trọng tài nhảy xuống', [
    'set_flag 595 1', 'entrance_tile 4 4', 'camera 136 136 3 4',
    'judge_entrance', 'refresh 20', 'wait 30', 'facing 20 3 1', 'wait 90'],
    480)
clip('sound', 'bgm / sfx / volume: âm thanh (video không có tiếng)', [
    'bgm 27', 'sfx 609 255', 'wait 60', 'volume 0 60 1', 'bgm default',
    'volume 100 60 1', say(0)], 320, ('Nhac va am thanh.',))

# ---------------------------------------------------------------- battle setup
clip('units', 'load_units / units_pose / actor_to_spot: quân trong trận', [
    'load_units', 'place5 15 3/5 0 1', 'place5 16 3/6 2 1',
    'place5 17 6/5 3 1', *SHOW, 'wait 30', 'units_pose 1 1', 'wait 60',
    'actor_to_spot 15 1', 'actor_to_spot 16 4', 'wait 60'], 360,
    head=BARE + ['setmap scene', 'maptype 1'])
clip('encounter', 'set_battle + spawn_encounter_units: quân của trận', [
    'spawn_encounter_units', 'bgm 11', 'volume 100 1 1', 'fade_default',
    'wait 120'], 300, head=BARE + ['setmap scene', 'maptype 8'])
clip('spawn_actor', 'spawn_actor / call_51 / restore', [
    'wait 20', 'spawn_actor 6 2 5 6 4 3 11 5', 'call_51', 'restore 2',
    'camera_on 6 0 2', 'wait 90'], 320)
clip('select', 'select_unit / bind_selected / mark_unit', [
    'wait 20', 'select_unit 255 0', 'bind_selected 0 128', 'mark_unit 2',
    'if_unit_free 128 @yes', say(0), 'goto @over', '@yes:', say(1), '@over:',
    'restore 2', 'wait 30'], 340, ('Khong co unit 128.', 'Co unit 128.'))
clip('recruit', 'recruit: mời nhân vật vào clan', [
    'wait 20', 'recruit 9', say(0)], 520, ('Xong phan moi.',), press=130)

# ---------------------------------------------------------------- logic
clip('if_flag', 'set_flag + if_flag', [
    'set_flag 700 1'] + branch('if_flag 700', 'f'), 260, NO_YES)
clip('if_var', 'set_var + if_var13 + var13_done', [
    'set_var 13 1'] + branch('if_var13', 'v') + ['var13_done'], 260, NO_YES)
clip('if_unit', 'if_unit_ok / if_unit_bit / if_hp_above',
     branch('if_unit_ok 2', 'a') + ['set_unit_bit 2 45 1']
     + branch('if_unit_bit 2 0', 'b') + branch('if_hp_above 2 0', 'c'), 560,
     NO_YES)
clip('if_battle', 'if_battle_bit0 / unless_battle_bit1 / if_no_enc22',
     branch('if_battle_bit0', 'a') + branch('unless_battle_bit1', 'b')
     + branch('if_no_enc22', 'c'), 560, NO_YES)
clip('if_world', 'set_location + if_location / if_above_21b4 / if_none_left',
     ['set_location 3'] + branch('if_location 3', 'a')
     + branch('if_above_21b4 0', 'b') + branch('if_none_left', 'c'), 560,
     NO_YES)
clip('state', 'set_byte_2190 / clear_law_marks / queue_scene / nop', [
    'set_byte_2190 7', 'clear_law_marks', 'queue_scene 4', 'nop', say(0)],
    240, ('Khong thay doi gi.',))

# ---------------------------------------------------------------- leaving
clip('event', 'event 10: đặt tên nhân vật chính', [
    'wait 20', 'event 10', say(0)], 420, ('Sau event.',), press=130)
clip('finish', 'finish: kết thúc cảnh', [
    say(0), 'finish 5'], 420, ('Het canh.',), tail=False)
clip('to_title', 'to_title: về màn hình tiêu đề', [
    say(0), 'volume 0 8 15', 'to_title', 'finish 5'], 600, ('Tam biet.',),
    tail=False)

# Opcodes that no clip runs, and why.
SKIPPED = {
    'await_signal': 'waits for something nothing starts: the scene would hang',
    'nop8': 'does nothing, unused',
    'nop6': 'does nothing, unused',
}


def used(c):
    return {'message' if line[0] == '{' else line.split()[0]
            for line in c['head'] + c['body'] + (TAIL if c['tail'] else ['end'])
            if line[0] != '@'}


def lines_of(c, says):
    """The clip's script with its messages filled in."""
    out = []
    for line in c['head'] + c['body'] + (TAIL if c['tail'] else ['end']):
        if line.startswith('{'):
            n, who, corner = (int(x) for x in line[1:-1].split())
            words = says[n].split()
            line = '%s %s %d %d' % (words[0], words[1], who, corner)
        out.append(line)
    return out


def run(job):
    """Build one clip and record it: (name, frames as raw RGB, script)."""
    index, out, rom = job
    c = CLIPS[index]
    seen = []

    def scene(says):
        seen[:] = lines_of(c, says)
        return seen

    make.scene = scene
    make.TALK = tuple((ME, t) for t in c['talk']) or ((ME, '.'),)
    image = make.build(rom, os.path.join(out, 'art')).result()
    path = os.path.join(out, 'roms', c['name'] + '.gba')
    with open(path, 'wb') as f:
        f.write(image)

    core = mgba.Core(mgba.CORE, path)
    shots, size = [], None
    for frame in range(1, FIRST + c['frames'] + 1):
        if frame < 850:
            core.keys = mgba.demo_keys(frame)
        elif (c['press'] and frame >= 940
              and (frame - 940) % c['press'] >= c['press'] - 6):
            core.keys = 0x3FE                                        # A
        else:
            core.keys = 0x3FF
        core.want = frame > FIRST and frame % STEP == 0
        core.lib.retro_run()
        if core.want:
            w, h, rgb = core.rgb()
            shots.append(rgb)
            size = (w, h)
    return index, shots, size, seen


def main(argv):
    import cv2
    import numpy
    from PIL import Image, ImageDraw, ImageFont

    path, argv = take_rom(argv)
    only = None
    if '--only' in argv:
        at = argv.index('--only')
        only = argv[at + 1].split(',')
        del argv[at:at + 2]
    out = argv[0] if argv else os.path.join(HERE, '..', 'build', 'cutscene',
                                            'opcodes')
    for sub in ('scripts', 'roms', 'art'):
        os.makedirs(os.path.join(out, sub), exist_ok=True)
    with open(path, 'rb') as f:
        rom = f.read()

    names = {mnemonic for mnemonic, _ in scriptasm.OPERANDS.values()}
    covered = set().union(*(used(c) for c in CLIPS))
    unknown = covered - names
    missing = names - covered - set(SKIPPED)
    assert not unknown and not missing, (unknown, missing)

    wanted = [i for i, c in enumerate(CLIPS)
              if only is None or c['name'] in only]
    make.build(rom, os.path.join(out, 'art'))       # the art, once
    with multiprocessing.Pool() as pool:
        done = pool.map(run, [(i, out, rom) for i in wanted])

    font = ImageFont.truetype('C:/Windows/Fonts/arial.ttf', 17)
    video = cv2.VideoWriter(os.path.join(out, 'opcodes.mp4'),
                            cv2.VideoWriter_fourcc(*'mp4v'), 60 / STEP,
                            (480, 356))
    rows = []
    for index, shots, size, script in done:
        c = CLIPS[index]
        stem = '%02d_%s' % (index + 1, c['name'])
        with open(os.path.join(out, 'scripts', stem + '.txt'), 'w',
                  encoding='utf-8') as f:
            f.write('; %s\n%s\n' % (c['title'], '\n'.join(script)))
        pictures = [Image.frombytes('RGB', size, s) for s in shots]
        for picture in pictures:
            frame = Image.new('RGB', (480, 356), (20, 20, 30))
            frame.paste(picture.resize((480, 320), 0), (0, 0))
            ImageDraw.Draw(frame).text(
                (8, 328), '%02d  %s' % (index + 1, c['title']), font=font,
                fill=(255, 230, 120))
            video.write(numpy.array(frame)[:, :, ::-1])
        row = Image.new('RGB', (8 * 242, 180), (255, 0, 255))
        for k in range(8):
            row.paste(pictures[k * len(pictures) // 8], (k * 242, 18))
        ImageDraw.Draw(row).text((4, 0), stem, fill=(0, 0, 0))
        rows.append(row)
    video.release()
    for n in range(0, len(rows), 8):
        sheet = Image.new('RGB', (8 * 242, 180 * len(rows[n:n + 8])))
        for k, row in enumerate(rows[n:n + 8]):
            sheet.paste(row, (0, 180 * k))
        sheet.save(os.path.join(out, 'sheet_%d.png' % (n // 8)))
    print('%d clips, %d opcodes, %.0f s of video -> %s' % (
        len(done), len(covered),
        sum(len(d[1]) for d in done) * STEP / 60, out))


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
