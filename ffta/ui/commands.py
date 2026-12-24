"""One script line as a form: which command, and a box for each operand.

The operands and their widths are scriptasm.OPERANDS; this names them for a
person and says which are a character, a tile, a line of dialogue and so on
(docs/formats/scripts.md, "The 114 opcodes").  An operand whose meaning is not
known is a numbered box."""
from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (QComboBox, QCompleter, QDialog,
                               QDialogButtonBox, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

from ffta.scene import scriptasm
from ffta.ui.inputs import ComboBox, SpinBox

LABEL = 'label'         # an `@name:` line: a place jumps land on
RANGES = {'u8': (0, 255), 'i8': (-128, 127), 'i16': (-32768, 32767),
          'u16': (0, 65535)}

FACING = ((0, 'front, down-left', 'ra trước, xuống trái'),
          (1, 'back, up-left', 'ra sau, lên trái'),
          (2, 'back, up-right', 'ra sau, lên phải'),
          (3, 'front, down-right', 'ra trước, xuống phải'))
BOX = ((128, 'top left', 'trên trái'), (130, 'top right', 'trên phải'),
       (144, 'bottom left', 'dưới trái'), (146, 'bottom right', 'dưới phải'),
       (164, 'top right (164)', 'trên phải (164)'))
ONOFF = ((1, 'on', 'bật'), (0, 'off', 'tắt'))
AXIS = ((1, 'left-right', 'ngang'), (2, 'up-down', 'dọc'),
        (3, 'both', 'cả hai'))
CHOICES = {'facing': FACING, 'box': BOX, 'onoff': ONOFF, 'axis': AXIS}

# what an operand is called: id -> (English, Vietnamese)
NAMES = {
    'actor': ('Character', 'Nhân vật'),
    'actor2': ('Towards', 'Quay về ai'),
    'speaker': ('Speaker', 'Người nói'),
    'message': ('Line of dialogue', 'Câu thoại'),
    'box': ('Box corner', 'Vị trí khung thoại'),
    'tile': ('Tile', 'Ô'),
    'x': ('Tile x', 'Ô x'), 'y': ('Tile y', 'Ô y'),
    'from': ('From tile', 'Từ ô'), 'to': ('To tile', 'Tới ô'),
    'facing': ('Facing', 'Hướng'),
    'map': ('Map', 'Bản đồ'),
    'song': ('Song', 'Bài nhạc'),
    'target': ('Jump to label', 'Nhảy tới nhãn'),
    'frames': ('Frames (60 = 1 s)', 'Số khung hình (60 = 1 giây)'),
    'speed': ('Speed (1 = a tile in 32 frames)',
              'Tốc độ (1 = một ô trong 32 khung)'),
    'dx': ('Move x (32 = a tile)', 'Dịch x (32 = một ô)'),
    'dy': ('Move y (32 = a tile)', 'Dịch y (32 = một ô)'),
    'dz': ('Move height', 'Dịch độ cao'),
    'route': ('Route', 'Kiểu đường đi'),
    'mode': ('Mode', 'Chế độ'),
    'amount': ('Amount', 'Mức'),
    'level': ('Level', 'Mức'),
    'kind': ('Kind', 'Loại'),
    'anim': ('Gesture number', 'Số động tác'),
    'on': ('On / off', 'Bật / tắt'),
    'flag': ('Story flag', 'Cờ cốt truyện'),
    'bit': ('Bit', 'Bit'),
    'value': ('Value', 'Giá trị'),
    'id': ('Number', 'Số hiệu'),
    'slot': ('Slot', 'Ô nhớ'),
    'weight1': ('First weight', 'Trọng số 1'),
    'weight2': ('Second weight', 'Trọng số 2'),
    'effect': ('Effect number', 'Số hiệu ứng'),
    'axis': ('Axis', 'Trục'),
    'distance': ('Distance', 'Biên độ'),
    'period': ('Period', 'Chu kỳ'),
    'jitter': ('Jitter', 'Độ giật'),
    'sound': ('Sound number', 'Số âm thanh'),
    'player': ('Player', 'Kênh phát'),
    'channels': ('Channels', 'Kênh'),
    'times': ('Times', 'Số lần'),
    'hp': ('HP above (10 up: percent)', 'HP trên mức (từ 10: phần trăm)'),
    'camx': ('Camera x', 'Camera x'), 'camy': ('Camera y', 'Camera y'),
    'p': ('Operand', 'Tham số'),
}


def _p(spec):
    """'actor x:keep p' -> [(name id, kind or None), ...]"""
    out = []
    for word in spec.split():
        name, _, kind = word.partition(':')
        out.append((name, kind or None))
    return out


# group -> (English, Vietnamese, [(mnemonic, English, Vietnamese, operands)])
GROUPS = (
    ('Dialogue', 'Thoại', (
        ('message', 'Say a line', 'Nói một câu',
         'message:message speaker:actor box:box'),
        ('message_centered', 'Centred message', 'Thông báo giữa màn hình',
         'id'),
        ('notice', 'Notice box', 'Hộp thông báo', 'id'),
        ('auto_advance', 'Next line turns itself', 'Câu sau tự lật', 'frames'),
        ('mission_banner', '“Mission:” banner', 'Băng-rôn “Mission:”', 'id'),
    )),
    ('Characters', 'Nhân vật', (
        ('place', 'Put a character on the map', 'Đặt nhân vật lên bản đồ',
         'actor:actor tile:tile facing:facing p:pair p'),
        ('place5', 'Put a character (short form)', 'Đặt nhân vật (dạng ngắn)',
         'actor:actor tile:tile facing:facing p'),
        ('walk_to', 'Walk to a tile', 'Đi tới một ô',
         'actor:actor x:x y:y facing:facing route speed'),
        ('walk_by', 'Walk by a distance', 'Đi một đoạn',
         'actor:actor dx dy facing:facing route speed'),
        ('slide_to', 'Slide to a tile', 'Trượt tới một ô',
         'actor:actor x:x y:y mode speed'),
        ('slide_by', 'Slide by a distance', 'Trượt một đoạn',
         'actor:actor dx dy mode speed'),
        ('teleport', 'Jump to a tile at once', 'Nhảy ngay tới ô',
         'actor:actor x:keepx y:keepy'),
        ('move_by', 'Shift position', 'Dịch vị trí', 'actor:actor dx dy dz'),
        ('change_height', 'Raise or lower', 'Nâng / hạ độ cao',
         'actor:actor p p p'),
        ('remove_actor', 'Take a character away', 'Cho nhân vật biến mất',
         'actor:actor'),
        ('show', 'Show', 'Hiện nhân vật', 'actor:actor'),
        ('hide', 'Hide', 'Ẩn nhân vật', 'actor:actor'),
        ('vanish', 'Flicker out', 'Nhấp nháy rồi biến mất', 'actor:actor'),
        ('facing', 'Turn (with animation)', 'Quay người (có động tác)',
         'actor:actor facing:facing p'),
        ('set_facing', 'Set facing', 'Đặt hướng', 'actor:actor facing:facing'),
        ('lookat', 'Turn towards someone', 'Quay mặt về ai đó',
         'actor:actor actor2:actor'),
        ('animate', 'Gesture (wait for it)', 'Làm động tác (chờ xong)',
         'actor:actor anim mode'),
        ('set_animation', 'Gesture (do not wait)', 'Làm động tác (không chờ)',
         'actor:actor anim mode'),
        ('refresh', 'Redraw', 'Vẽ lại nhân vật', 'actor:actor'),
        ('actor_blend', 'See-through on/off', 'Bật tắt trong suốt',
         'actor:actor on:onoff'),
        ('actor_palette', 'Tint for a while', 'Đổi màu một lúc',
         'actor:actor p p p'),
        ('actor_palette_set', 'Tint', 'Đổi màu', 'actor:actor p p'),
        ('reset_palette', 'Own colours again', 'Trả lại màu gốc',
         'actor:actor'),
        ('actor_flags', 'Character bits (effect unknown)',
         'Cờ nhân vật (chưa rõ tác dụng)', 'actor:actor p p'),
        ('actor_to_spot', 'Put on an encounter position',
         'Đặt vào vị trí của trận', 'actor:actor id'),
        ('spawn_actor', 'Create a unit', 'Tạo một unit',
         'kind actor:actor p p p p p p'),
    )),
    ('Camera and screen', 'Camera và màn hình', (
        ('camera_on', 'Camera to a character', 'Camera tới nhân vật',
         'actor:actor mode amount'),
        ('camera', 'Camera to a point', 'Camera tới một điểm',
         'camx camy mode amount'),
        ('setmap', 'Load a map', 'Nạp bản đồ', 'map:map'),
        ('maptype', 'Map scene type', 'Kiểu cảnh bản đồ', 'kind'),
        ('brightness', 'Brightness', 'Độ sáng', 'mode frames level'),
        ('fade_default', 'Screen transition', 'Chuyển cảnh', ''),
        ('fade_alpha', 'Fade the blending', 'Mờ dần độ trộn',
         'weight1 weight2 frames'),
        ('blend_on', 'Blending on', 'Bật trộn màu', ''),
        ('blend_off', 'Blending off', 'Tắt trộn màu', ''),
        ('show_bg01', 'Background layers on/off', 'Bật tắt lớp nền',
         'on:onoff'),
        ('weather', 'Weather', 'Thời tiết', 'kind'),
        ('shake', 'Shake the map', 'Rung bản đồ',
         'axis:axis distance period jitter'),
        ('shake_off', 'Stop shaking', 'Ngừng rung', ''),
        ('picture', 'Full-screen card', 'Ảnh toàn màn hình',
         'p p p p p p p p'),
        ('leave_scene', 'Leave the scene', 'Rời cảnh', ''),
        ('reset_view', 'Clear the screen', 'Xóa màn hình', ''),
        ('restore_screen', 'Rebuild the screen', 'Dựng lại màn hình', 'on'),
        ('clip_open', 'Effects: load', 'Hiệu ứng: nạp', ''),
        ('clip_actor', 'Effects: on whom', 'Hiệu ứng: trên ai', 'actor:actor'),
        ('clip', 'Effects: play', 'Hiệu ứng: phát', 'effect'),
        ('clip_wait', 'Effects: wait', 'Hiệu ứng: chờ xong', ''),
        ('clip_close', 'Effects: unload', 'Hiệu ứng: gỡ', ''),
        ('gate', 'Animated gate', 'Cổng chuyển động', 'times'),
        ('entrance_tile', 'Judge: entrance tile', 'Trọng tài: ô xuất hiện',
         'x:x y:y'),
        ('judge_entrance', 'Judge drops in', 'Trọng tài xuất hiện', ''),
        ('call_51', 'Move a panel away', 'Dẹp khung trên màn hình', ''),
    )),
    ('Sound', 'Âm thanh', (
        ('bgm', 'Music', 'Nhạc nền', 'song:song'),
        ('sfx', 'Sound effect', 'Âm thanh hiệu ứng', 'sound player'),
        ('volume', 'Fade the volume', 'Chỉnh âm lượng',
         'level frames channels'),
    )),
    ('Waiting and flow', 'Chờ và luồng chạy', (
        (LABEL, 'Label (a place to jump to)', 'Nhãn (điểm nhảy tới)', ''),
        ('wait', 'Wait', 'Chờ', 'frames'),
        ('wait_long', 'Wait long', 'Chờ lâu', 'frames'),
        ('wait_key', 'Wait for a button', 'Chờ bấm nút', ''),
        ('wait_all', 'Wait for the side scripts', 'Chờ các nhánh song song', ''),
        ('wait_kind', 'Wait for one kind', 'Chờ một loại nhánh', 'kind'),
        ('spawn', 'Run a part alongside', 'Chạy song song', 'target:label'),
        ('spawn_as', 'Run alongside (kind)', 'Chạy song song (theo loại)',
         'kind target:label'),
        ('stop_children', 'Stop the side scripts', 'Dừng các nhánh song song',
         ''),
        ('goto', 'Jump', 'Nhảy tới', 'target:label'),
        ('end', 'End this part', 'Kết thúc nhánh này', ''),
        ('finish', 'End the scene', 'Kết thúc cảnh', 'mode'),
        ('event', 'Named event', 'Sự kiện đặc biệt', 'id'),
        ('queue_scene', 'Play another scene after', 'Xếp cảnh tiếp theo', 'id'),
        ('await_signal', 'Wait for a signal', 'Chờ tín hiệu', 'id'),
    )),
    ('Conditions', 'Điều kiện', (
        ('if_flag', 'If a story flag is set', 'Nếu cờ cốt truyện bật',
         'flag target:label'),
        ('if_unit_ok', 'If the unit is fit', 'Nếu unit còn hoạt động',
         'actor:actor target:label'),
        ('if_unit_free', 'If the unit is free', 'Nếu unit rảnh',
         'actor:actor target:label'),
        ('if_unit_bit', 'If a unit bit is set', 'Nếu bit của unit bật',
         'actor:actor bit target:label'),
        ('if_hp_above', 'If HP is above', 'Nếu HP trên mức',
         'actor:actor hp target:label'),
        ('if_location', 'If at a location', 'Nếu đang ở địa điểm',
         'id target:label'),
        ('if_above_21b4', 'If a game byte is greater',
         'Nếu một byte trạng thái lớn hơn', 'value target:label'),
        ('if_battle_bit0', 'If battle bit 0', 'Nếu bit 0 của trận bật',
         'target:label'),
        ('unless_battle_bit1', 'Unless battle bit 1',
         'Nếu bit 1 của trận tắt', 'target:label'),
        ('if_no_enc22', 'If encounter byte 0x22 is 0',
         'Nếu byte 0x22 của trận bằng 0', 'target:label'),
        ('if_var13', 'If variable 13 is 1', 'Nếu biến 13 bằng 1',
         'target:label'),
        ('if_none_left', 'If nobody is left', 'Nếu không còn unit nào',
         'target:label'),
        ('if_first_choice', 'If the first answer was chosen',
         'Nếu chọn câu trả lời đầu', 'target:label'),
    )),
    ('Story and battle', 'Cốt truyện và trận đấu', (
        ('set_flag', 'Set a story flag', 'Đặt cờ cốt truyện',
         'flag on:onoff'),
        ('set_var', 'Set a story variable', 'Đặt biến cốt truyện', 'id value'),
        ('set_battle', 'Choose the battle', 'Chọn trận đấu', 'id'),
        ('set_location', 'Current location', 'Địa điểm hiện tại', 'id'),
        ('load_units', 'Build the scene’s units', 'Nạp unit của cảnh', ''),
        ('spawn_encounter_units', 'Put the battle’s units', 'Đặt quân của trận',
         ''),
        ('units_pose', 'Pose a group', 'Đặt tư thế một nhóm', 'id mode'),
        ('restore', 'Full HP and MP', 'Hồi đầy HP, MP', 'actor:actor'),
        ('recruit', 'Offer to join the clan', 'Mời vào clan', 'actor:actor'),
        ('mark_unit', 'Mark a unit', 'Đánh dấu unit', 'actor:actor'),
        ('set_unit_bit', 'Set a unit bit', 'Đặt bit của unit',
         'actor:actor bit on:onoff'),
        ('select_unit', 'Save a unit', 'Ghi nhớ một unit', 'p p'),
        ('bind_selected', 'Use a saved unit', 'Dùng unit đã nhớ', 'p p'),
        ('clear_law_marks', 'Clear law marks', 'Xóa dấu phạm luật', ''),
        ('var13_done', 'Signal the deploy screen', 'Báo cho màn xếp quân', ''),
        ('to_title', 'Back to the title screen', 'Về màn hình tiêu đề', ''),
        ('set_byte_2190', 'World map state (unclear)',
         'Trạng thái world map (chưa rõ)', 'value'),
    )),
    ('Paths', 'Đường đi dựng sẵn', (
        ('path_line', 'Straight path', 'Đường thẳng', 'from:pair to:pair slot'),
        ('path_line_from', 'Path from a character',
         'Đường từ chỗ nhân vật', 'actor:actor to:pair slot'),
        ('path_walk', 'Walk a path', 'Đi theo đường', 'actor:actor p p'),
        ('path_walk_range', 'Walk a path, random times',
         'Đi theo đường, số lần ngẫu nhiên', 'actor:actor p p'),
        ('path_join', 'Join two paths', 'Nối hai đường', 'p:pair slot'),
        ('path_move', 'Move along a path', 'Di chuyển theo đường',
         'actor:actor p p p:pair'),
        ('path_load', 'Load a path', 'Nạp đường có sẵn', 'id slot'),
    )),
    ('No effect', 'Không tác dụng', (
        ('nop', 'Nothing', 'Không làm gì', ''),
        ('nop6', 'Nothing (6 bytes)', 'Không làm gì (6 byte)', 'p p p p p'),
        ('nop8', 'Nothing (8 bytes)', 'Không làm gì (8 byte)',
         'p p p p p p p'),
    )),
)

# mnemonic -> (group number, English, Vietnamese, [(name, kind)])
COMMANDS = {m: (g, en, vi, _p(spec))
            for g, (_, _, rows) in enumerate(GROUPS)
            for m, en, vi, spec in rows}

# a new line of a command; `{a}` is the character.  Others start at zero.
DEFAULTS = {'message': 'message 0 {a} 128', 'place': 'place {a} 8/8 0 0/2 0',
            'walk_to': 'walk_to {a} 8 8 0 0 1', 'wait': 'wait 30',
            'walk_by': 'walk_by {a} 32 0 0 0 1', 'bgm': 'bgm 24',
            'camera_on': 'camera_on {a} 0 2', 'lookat': 'lookat {a} {a}',
            'slide_to': 'slide_to {a} 8 8 0 1', 'setmap': 'setmap scene',
            'slide_by': 'slide_by {a} 32 0 0 1'}


def fields(mnemonic):
    """The operand widths of a command, from the assembler."""
    if mnemonic == LABEL:
        return ()
    return scriptasm.OPERANDS[scriptasm.BY_NAME[mnemonic]][1]


def split_line(line):
    """(command, words) of a script line; command None for one with no form
    (`.byte`, `op_XX`)."""
    define = scriptasm.DEFINE.match(line)
    if define:
        return LABEL, [define.group(1)]
    words = line.split()
    if words[0] not in COMMANDS or (
            words[0] != LABEL and len(words) - 1 != len(fields(words[0]))):
        return None, words
    return words[0], words[1:]


def title(mnemonic, language):
    _, en, vi, _ = COMMANDS[mnemonic]
    return '%s  (%s)' % (vi if language == 'vi' else en, mnemonic)


class Picker(ComboBox):
    """A drop-down of (value, label) that can be typed in to narrow it; only
    what is on the list can be taken."""

    def __init__(self, choices, value):
        super().__init__()
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.NoInsert)
        self.setMaxVisibleItems(20)
        self.setSizeAdjustPolicy(
            QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(36)
        for v, label in choices:
            self.addItem(label, v)
        complete = self.completer()
        complete.setCompletionMode(QCompleter.PopupCompletion)
        complete.setFilterMode(Qt.MatchContains)
        complete.setCaseSensitivity(Qt.CaseInsensitive)
        self.setCurrentIndex(max(0, self.findData(value)))
        # a long label shows its start, not its end
        self.currentIndexChanged.connect(
            lambda *_: self.lineEdit().setCursorPosition(0))
        self.lineEdit().setCursorPosition(0)

    def value(self):
        at = self.findText(self.currentText())
        if at < 0:
            raise ValueError('“%s”' % self.currentText())
        return self.itemData(at)


class CommandDialog(QDialog):
    """Edit one line.  `context` says what there is to choose from; `apply`
    takes (new line, context) and returns why it cannot be, or None.

    The context gives: `actors(current)` [(id, label)], `labels()` [name],
    `songs()` [number], `maps()` [(word, label)], `character` for a new line,
    and may give `messages()` [(number, text)] with `new_message()` ((number,
    text) or None), and `map_view(tile, actor)` -> (view, point to show) or
    (None, None), for picking a tile."""

    def __init__(self, window, context, line, apply, heading):
        super().__init__(window)
        self.window_, self.context, self.apply = window, context, apply
        self.line = line
        self.boxes, self.view, self.made = [], None, None
        tr, language = window.tr_, window.language
        self.setWindowTitle(heading)
        self.setModal(True)
        column = QVBoxLayout(self)

        command, words = split_line(line) if line else ('message', None)
        if command not in context.offered:
            command, words = context.offered[0], None
        self.first = command, words
        choices = [(m, '%s · %s' % (GROUPS[g][1 if language == 'vi' else 0],
                                    title(m, language)))
                   for g, (_, _, rows) in enumerate(GROUPS)
                   for m, *_ in rows if m in context.offered]
        self.command = Picker(choices, command)
        top = QFormLayout()
        top.addRow(tr('command'), self.command)
        column.addLayout(top)
        self.operands = QWidget()
        self.form = QFormLayout(self.operands)
        self.form.setContentsMargins(0, 0, 0, 0)
        column.addWidget(self.operands)
        self.area = QScrollArea()
        self.area.setAlignment(Qt.AlignCenter)
        self.area.setMinimumHeight(280)
        column.addWidget(self.area, 1)
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet('color: #c00000')
        column.addWidget(self.error)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok
                                   | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Cancel).setText(tr('cancel'))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        column.addStretch(0)
        column.addWidget(buttons)
        self.command.currentIndexChanged.connect(lambda *_: self.draw())
        self.drawn = None
        self.draw()

    def words_of(self, command):
        """The line's own operands, or those a new one starts with."""
        if command == self.first[0] and self.first[1] is not None:
            return self.first[1]
        if command == LABEL:
            return ['']
        if command in DEFAULTS:
            return DEFAULTS[command].format(
                a=self.context.character).split()[1:]
        words = []
        for field, (_, kind) in zip(fields(command), COMMANDS[command][3]):
            if kind == 'actor':
                words.append(str(self.context.character))
            elif field == 'nib':
                words.append('0/0')
            elif kind == 'label':
                words.append('@' + (self.context.labels() or [''])[0])
            elif kind == 'onoff':
                words.append('1')
            else:
                words.append('0')
        return words

    def draw(self):
        """The boxes of the command now chosen."""
        try:
            command = self.command.value()
        except ValueError:          # half typed
            return
        if command == self.drawn:
            return
        self.drawn = command
        while self.form.rowCount():
            self.form.removeRow(0)
        self.boxes, self.made = [], None
        self.error.setText('')
        tr, language = self.window_.tr_, self.window_.language
        at = 1 if language == 'vi' else 0
        words = self.words_of(command)
        if command == LABEL:
            box = QLineEdit(words[0])
            self.form.addRow(tr('label_name'), box)
            self.boxes.append(box.text)
            self.draw_map(command, words)
            self.resize(640, 380)
            return
        params = COMMANDS[command][3]
        for n, (field, (name, kind), word) in enumerate(
                zip(fields(command), params, words)):
            caption = NAMES[name][at]
            if name == 'p':
                caption = '%s %d' % (caption, n + 1)
            widget, read = self.box(field, kind, word)
            self.form.addRow(caption, widget)
            self.boxes.append(read)
        if not params:
            self.form.addRow(QLabel(tr('no_operands')))
        self.draw_map(command, words)
        self.resize(640, 700 if self.view else 380)

    def box(self, field, kind, word):
        """(widget, function giving the word) for one operand."""
        tr, language = self.window_.tr_, self.window_.language
        at = 2 if language == 'vi' else 1

        def picker(choices, value):
            if value not in [v for v, _ in choices]:
                choices = [(value, str(value))] + list(choices)
            widget = Picker(choices, value)
            return widget, lambda: str(widget.value())

        def spin(low, high, value):
            widget = SpinBox()
            widget.setRange(low, high)
            widget.setValue(value)
            return widget, lambda: str(widget.value())

        if field == 'nib':              # `x/y`, two boxes
            lo, hi = map(int, word.split('/'))
            holder = QWidget()
            row = QHBoxLayout(holder)
            row.setContentsMargins(0, 0, 0, 0)
            first, one = spin(0, 15, lo)
            second, two = spin(0, 15, hi)
            for text, widget in (('x', first), ('y', second)):
                row.addWidget(QLabel(text))
                row.addWidget(widget)
            row.addStretch()
            holder.spins = first, second
            return holder, lambda: one() + '/' + two()
        if kind in ('keepx', 'keepy'):
            widget, read = spin(-1, 254, -1 if word == 'keep' else int(word))
            widget.setSpecialValueText(tr('keep'))
            return widget, lambda: 'keep' if widget.value() < 0 else read()
        if field == 'map':
            return picker(self.context.maps(), word)
        if field == 'ff':
            return picker([('default', tr('song_default'))]
                          + [(str(s), str(s)) for s in self.context.songs()],
                          word)
        if kind == 'label':
            return picker([('@' + name, name)
                           for name in self.context.labels()], word)
        if kind == 'actor':
            value = int(word, 0)
            return picker(self.context.actors(value), value)
        if kind == 'message':
            return self.message_box(int(word, 0))
        if kind in CHOICES:
            return picker([(row[0], row[at]) for row in CHOICES[kind]],
                          int(word, 0))
        if kind in ('x', 'y'):
            return spin(0, 255, int(word, 0))
        return spin(*RANGES[field], int(word, 0))

    def message_box(self, value):
        """Which line is said: chosen, never typed here."""
        tr = self.window_.tr_
        texts = dict(self.context.messages())

        def label(n):
            return '%d · %s' % (n, texts[n].replace('\n', ' '))

        if value not in texts:
            texts[value] = '?'
        widget = Picker([(n, label(n)) for n in sorted(texts)], value)
        holder = QWidget()
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(widget)
        shown = QLabel()
        shown.setWordWrap(True)
        shown.setTextFormat(Qt.PlainText)
        shown.setStyleSheet('border: 1px solid #c0c0c0; padding: 4px')
        column.addWidget(shown)
        row = QHBoxLayout()
        add = QPushButton(tr('make_line'))
        row.addWidget(add)
        edit = QPushButton(tr('edit_text'))
        row.addWidget(edit)
        row.addStretch()
        column.addLayout(row)

        def show():
            try:
                shown.setText(texts.get(widget.value(), ''))
            except ValueError:
                shown.setText('')

        def make():
            found = self.context.new_message()
            if found is None:
                self.error.setText(tr('no_new_line'))
                return
            number, text = found
            self.made = number
            texts[number] = text
            if widget.findData(number) < 0:
                widget.addItem(label(number), number)
            widget.setCurrentIndex(widget.findData(number))
            add.setEnabled(False)

        def go():
            number = self.accept()
            if number is not None:
                self.context.open_text(number)

        widget.currentIndexChanged.connect(lambda *_: show())
        add.clicked.connect(lambda *_: make())
        edit.clicked.connect(lambda *_: go())
        show()
        holder.picker, holder.add, holder.edit = widget, add, edit
        return holder, lambda: str(widget.value())

    def widget(self, n):
        """The box of operand `n`."""
        return self.form.itemAt(n, QFormLayout.FieldRole).widget()

    def draw_map(self, command, words):
        """The map, for a command that names a tile: a click sets it."""
        kinds = [k for _, k in COMMANDS[command][3]]
        if command == LABEL or not hasattr(self.context, 'map_view'):
            spots = None
        elif 'tile' in kinds:
            spots = self.widget(kinds.index('tile')).spins
        elif 'x' in kinds or 'keepx' in kinds:
            first = 'x' if 'x' in kinds else 'keepx'
            spots = (self.widget(kinds.index(first)),
                     self.widget(kinds.index(first) + 1))
        else:
            spots = None
        self.view = None
        if spots:
            who = kinds.index('actor') if 'actor' in kinds else None

            def redraw():
                actor = None
                if who is not None:
                    try:
                        actor = int(self.boxes[who](), 0)
                    except ValueError:      # half typed
                        pass
                x, y = spots[0].value(), spots[1].value()
                tile = (x, y) if 0 <= x < 16 and 0 <= y < 16 else None
                view, spot = self.context.map_view(tile, actor)
                if view is None:
                    return
                view.clicked.connect(pick)
                self.view = view
                self.area.takeWidget()
                self.area.setWidget(view)
                QTimer.singleShot(30, view, lambda: self.area.ensureVisible(
                    int(spot.x()), int(spot.y()), 200, 100))

            def pick(x, y):
                for spin, v in zip(spots, (x, y)):
                    spin.blockSignals(True)
                    spin.setValue(v)
                    spin.blockSignals(False)
                redraw()

            for spin in spots:
                spin.valueChanged.connect(lambda *_: redraw())
            if who is not None:
                self.widget(who).currentIndexChanged.connect(
                    lambda *_: redraw())
            redraw()
        self.area.setVisible(self.view is not None)

    def text(self):
        """The line as the boxes say it."""
        command = self.command.value()
        words = [read() for read in self.boxes]
        if command == LABEL:
            return '@%s:' % words[0].strip()
        return ' '.join([command] + words)

    def accept(self):
        """Store the line and close; the message number it says, if any."""
        try:
            chosen = self.command.value()
        except ValueError as e:
            chosen = None
            self.error.setText(self.window_.tr_('bad_value',
                                                self.window_.tr_('command'), e))
        if chosen != self.drawn:    # typed, its boxes not yet seen
            self.draw()
            return None
        try:
            line = self.text()
            why = self.apply(line, self)
        except (ValueError, IndexError, OSError) as e:
            why = str(e)
        if why:
            self.error.setText(self.window_.tr_('bad_value',
                                                self.window_.tr_('line'), why))
            return None
        super().accept()
        words = line.split()
        return int(words[1]) if words[0] == 'message' else None
