#!/usr/bin/env python3
"""Draw the diagrams of docs/rom-map.md that are lists of boxes and arrows.

    python research/rom_map_svg.py          # writes docs/rom-map/<name>.svg

To add a table: a line in a DIAGRAMS entry, then its arrows.  An arrow starts
at the record that holds the link, and joins boxes of one column or of two
columns side by side.  The table's address is checked against the rows of
rom-map.md, so that a box and its row stay the same.
"""
import os
import re
import sys
from html import escape

DOCS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    'docs')
W, H, GAP, ROW, LEFT, TOP = 236, 62, 104, 92, 10, 12
FILL = {'story': '#e8e1f5', 'script': '#dbe9f7', 'battle': '#d8f0e6',
        'data': '#fbe9cf', 'text': '#f8dde0', 'code': '#e6e6e6'}
SANS, MONO = 'Segoe UI, Arial, sans-serif', 'Consolas, monospace'

# name: (what it shows, {key: (column, row, kind, title, address line, note)},
#        [(from, to, label)])
DIAGRAMS = {
    'ky-nang-hoc': (
        'Job, danh sách học, vật phẩm dạy và kỹ năng, tới hàm của hiệu ứng.', {
            'command': (0, 0, 'data', 'Nhóm lệnh của job',
                        '0x08527244 · 4 B mỗi dòng', 'u16 chuỗi "ui"'),
            'job': (0, 1, 'data', 'Job', '0x08521A14 · 116 × 0x34',
                    '+0x2E, +0x2F: mục học đầu, cuối'),
            'unlock': (0, 2, 'data', 'Điều kiện mở job',
                       '0x085231A4 · 20 × 4', '{job, số kỹ năng} × 2'),
            'item': (0, 3, 'data', 'Vật phẩm', '0x0851D180 · 376 × 0x20', ''),
            'mask': (1, 0, 'data', 'Loại trang bị mặc được',
                     '0x0851D0F4 · 35 × 4', 'bit = loại vật phẩm - 1'),
            'lists': (1, 1, 'data', 'Con trỏ danh sách học',
                      '0x0851BA84 · 24 tộc × 4', 'tộc 0 = lệnh dùng vật phẩm'),
            'grant': (1, 3, 'data', 'Vật phẩm dạy mục nào',
                      '0x08520080 · 225 × 20', '{job, số mục} × 9'),
            'ui': (2, 0, 'text', 'Chuỗi "ui"', '0x085567F0 · 767', ''),
            'entry': (2, 1, 'data', 'Danh sách học: các mục',
                      '0x0851BAE4 · 700 × 8', '+6 loại  +7 AP / 10'),
            'about': (2, 2, 'text', 'Mô tả kỹ năng',
                      '0x08497418 · bank 17, 19', 'id từ 105, từ 478'),
            'ability': (3, 1, 'data', 'Kỹ năng', '0x0855187C · 347 × 0x1C',
                        'loại 1 và 4 của mục học'),
            'spell': (3, 2, 'code', 'Bảng hàm của phép',
                      '0x083947D8 · 341 × 8', 'hình động'),
            'formula': (4, 0, 'code', 'Hàm chọn đích, trúng, sức mạnh',
                        '0x083A8604 · 29 + 32 + 46', 'con trỏ hàm'),
            'effect': (4, 1, 'data', 'Hiệu ứng kỹ năng',
                       '0x08553E70 · 209 × 4', ''),
            'routine': (4, 2, 'code', 'Routine của hiệu ứng',
                        '0x083A87B0 · 93 × 12', ''),
            'ai': (4, 3, 'code', 'Luật AI theo hiệu ứng',
                   '0x080C3624 · 92 × 4', 'bảng nhảy trong mã'),
        }, [
            ('job', 'command', '+0x10'), ('job', 'unlock', '+0x30'),
            ('job', 'mask', '+0x2D'), ('job', 'lists', '+4 tộc'),
            ('item', 'grant', '+0x1D'), ('lists', 'entry', 'con trỏ'),
            ('grant', 'entry', 'số mục'), ('entry', 'ui', '+0 tên'),
            ('entry', 'about', '+2 mô tả'), ('entry', 'ability', '+4 ref'),
            ('ability', 'spell', '+0x14'), ('ability', 'effect', '+0xC..E'),
            ('effect', 'formula', '+0, +2, +3'), ('effect', 'routine', '+1'),
            ('routine', 'ai', 'cùng số'),
        ]),
    'the-gioi': (
        'Bản đồ thế giới: bảng theo địa điểm, theo ô, và thứ chúng trỏ tới.', {
            'place': (0, 3, 'code', 'Địa điểm n (1..30)',
                      'save 0x02002CC0 · 30 × 12', 'trong RAM; +3 là ô đặt địa điểm'),
            'help': (1, 0, 'data', 'Message mô tả (HELP)',
                     '0x0839191C · 31 × 2', ''),
            'banner': (1, 1, 'data', 'Độ rộng, vị trí ảnh tên',
                       '0x08391DE4 · 30 × (1 + 2)', ''),
            'town': (1, 2, 'data', 'Cơ sở trong thị trấn',
                     '0x08391D1C · 5 × 8', 'quán rượu, cửa hàng, nhà tù...'),
            'sale': (1, 3, 'data', 'Giảm giá, hàng mới, phí',
                     '0x085289E4 · 6 × 96', 'địa điểm 1..6'),
            'clan': (1, 4, 'battle', 'Tỉ lệ gặp clan lang thang',
                     '0x08563A50 · 30 × 1', ''),
            'turf': (1, 5, 'data', 'Vùng bị tấn công',
                     '0x085653F0 · 31 × 38', 'nhịp, số ngày, xác suất'),
            'treasure': (1, 6, 'data', 'Kiểu vùng, kho báu',
                         '0x08391BBC · 5 bảng rời',
                         'kho báu theo kiểu của các ô kề'),
            'slot': (1, 7, 'data', 'Ô trên bản đồ', '0x08391E40 · 30 × 20',
                     'x, y và 4 ô kề'),
            'range': (2, 0, 'text', 'Dải message id theo bank',
                      '0x0836DA1C', ''),
            'name': (2, 1, 'text', 'Ảnh tên địa điểm', '0x083AB42C · A7', ''),
            'mission': (2, 5, 'story', 'Nhiệm vụ', '0x0855AE4C · 512 × 0x46',
                        ''),
            'path': (2, 7, 'data', 'Đường đi giữa các ô',
                     '0x083931B0 · 45 × 8', 'số điểm, con trỏ tới dx, dy'),
            'banks': (3, 0, 'text', 'Con trỏ 27 bank text',
                      '0x0836D678 · 27 × 4', ''),
            'entry': (3, 5, 'battle', 'Mục trận đấu',
                      '0x08563A70 · 256 × 12', 'trận clan của địa điểm: 225 + n'),
        }, [
            ('place', 'help', 'n'), ('place', 'banner', 'n'),
            ('place', 'town', 'n - 2'), ('place', 'sale', 'thị trấn'),
            ('place', 'clan', 'n'), ('place', 'turf', 'n'),
            ('place', 'treasure', 'n'), ('place', 'slot', '+3 ô'),
            ('help', 'range', 'id'), ('range', 'banks', 'bank'),
            ('banner', 'name', 'vị trí'), ('turf', 'mission', '"Help"'),
            ('mission', 'entry', '+0x45'), ('slot', 'path', 'số đường'),
        ]),
    'luat-the': (
        'Lịch luật, thẻ luật, luật và những gì một luật cấm hoặc phạt.', {
            'stock': (0, 0, 'data', 'Kho thẻ của người bán thẻ',
                      '0x08528C86 · 7 × 58', 'cột 45: mọi thẻ 1..177'),
            'calendar': (0, 1, 'data', 'Lịch luật', '0x08528E1C · 7 × 20 × 2',
                         '7 bộ theo cốt truyện'),
            'mission': (0, 2, 'story', 'Nhiệm vụ', '0x0855AE4C · 512 × 0x46',
                        'thẻ thưởng; 0xFF: rút từ lịch luật'),
            'extra': (1, 0, 'data', 'Hạng của 7 thẻ thêm',
                      '0x0839475C · 7 × 4', 'thẻ 171..177'),
            'law': (1, 1, 'data', 'Luật', '0x08528F34 · 86 × 0x10',
                    '+4 kiểu kiểm tra  +5.. tham số'),
            'name': (1, 2, 'text', 'Chuỗi "units"', '0x08526680 · 753', ''),
            'command': (2, 0, 'data', 'Nhóm lệnh của job',
                        '0x08527244 · 4 B mỗi dòng', ''),
            'status': (2, 1, 'data', 'Trạng thái mà luật xét',
                       '0x083A8C3C · 21 × 1', ''),
            'fine': (2, 2, 'data', 'Án phạt thẻ vàng', '0x083A8260 · 4 mức',
                     'mức: thẻ vàng + 2 × thẻ đỏ'),
        }, [
            ('stock', 'extra', 'cột 45'), ('stock', 'law', 'id luật'),
            ('calendar', 'law', 'id luật'), ('mission', 'law', '+0x26, +0x28'),
            ('law', 'name', '625 + id'), ('law', 'command', 'kiểu 1, 20'),
            ('law', 'status', 'kiểu 16'), ('law', 'fine', '+0xD'),
        ]),
    'hinh-script': (
        'Hình của unit và vật phẩm; bảng lệnh của hai loại script.', {
            'job': (0, 1, 'data', 'Số bộ sprite', 'job +7 · unit đặc biệt +4',
                    ''),
            'item': (0, 3, 'data', 'Vật phẩm', '0x0851D180 · 376 × 0x20', ''),
            'scene': (0, 5, 'script', 'Script cutscene',
                      '0x089A5D54 · 62 nhóm', ''),
            'trigger': (0, 6, 'script', 'Script kích hoạt (VM nhỏ)',
                        '0x08A1A908 · 8 bank', ''),
            'action': (1, 0, 'data', 'Con trỏ hành động của bộ sprite',
                       '0x08390E44 · 248 × 4', ''),
            'vram': (1, 1, 'data', 'Số tile VRAM của bộ sprite',
                     '0x08391224 · 248 × 2', '16 hoặc 24'),
            'small': (1, 2, 'data', 'Hình nhỏ của bộ sprite',
                      '0x08393F0C · 248 × 2', ''),
            'icon': (1, 3, 'data', 'Icon vật phẩm', '0x083C83FC · A7', ''),
            'nibble': (1, 4, 'data', 'Bảng màu của icon vật phẩm',
                       '0x083C7FE8 · 522 × 2', ''),
            'opcodes': (1, 5, 'code', 'Lệnh của script cảnh',
                        '0x083A7EE4 · 114 × 6', 'độ dài, hàm'),
            'smallop': (1, 6, 'code', 'Lệnh của script kích hoạt',
                        '0x0836D5A4 · 17 × 6', 'độ dài, hàm'),
            'frame': (2, 0, 'data', 'Khung hình và mảnh',
                      '0x08852E7C', 'bản ghi khung ở 0x088540FC'),
            'signs': (2, 2, 'data', 'Hình nhỏ', '0x083B5A5C', ''),
            'uiicon': (2, 3, 'data', 'Icon giao diện', '0x083D3D18 · 38',
                       'hình ở 0x083D3D64'),
            'colour': (2, 4, 'data', 'Màu của icon',
                       '0x0841A100 · 3 × 32 B', ''),
            'credits': (2, 5, 'data', 'Trang danh sách người làm',
                        '0x083A832C', 'hình ở 0x08A1BEDC'),
            'banner': (2, 6, 'data', 'Màu của băng nhiệm vụ',
                       '0x0841A260 · 2 × 32 B', 'hình ở 0x083C11BC'),
            'tiles': (3, 0, 'data', 'Tile của sprite', '0x0869B89C', ''),
        }, [
            ('job', 'action', 'số bộ'), ('job', 'vram', 'số bộ'),
            ('job', 'small', 'số bộ'), ('action', 'frame', 'con trỏ'),
            ('frame', 'tiles', 'con trỏ'), ('small', 'signs', 'số hình'),
            ('item', 'icon', 'id'), ('item', 'nibble', 'id'),
            ('nibble', 'colour', 'số bảng'), ('uiicon', 'colour', 'số bảng'),
            ('scene', 'opcodes', 'mã lệnh'), ('trigger', 'smallop', 'mã lệnh'),
            ('opcodes', 'credits', 'lệnh'), ('opcodes', 'banner', 'lệnh'),
        ]),
}


def text(x, y, words, size, weight, family, colour, more=''):
    return ('<text x="%g" y="%g" font-size="%d" font-weight="%d" '
            'font-family="%s" fill="%s"%s>%s</text>'
            % (x, y, size, weight, family, colour, more, escape(words)))


def place(node):
    return LEFT + node[0] * (W + GAP), TOP + node[1] * ROW


def box(node):
    x, y = place(node)
    dash = ' stroke-dasharray="4 3"' if node[2] == 'code' else ''
    return '\n'.join([
        '<rect x="%d" y="%d" width="%d" height="%d" rx="5" fill="%s" '
        'stroke="#c9cfda"%s />' % (x, y, W, H, FILL[node[2]], dash),
        text(x + 10, y + 19, node[3], 13, 600, SANS, '#1c2330'),
        text(x + 10, y + 35, node[4], 11, 500, MONO, '#1c2330')]
        + ([text(x + 10, y + 50, node[5], 11, 400, SANS, '#5b6577')]
           if node[5] else []))


def arrow(a, b, label, start, end):
    """The line and its label; start and end are 0..1 along the sides."""
    (ax, ay), (bx, by) = place(a), place(b)
    if a[0] == b[0]:
        if abs(a[1] - b[1]) != 1:
            raise ValueError('%s -> %s: a box lies between' % (a[3], b[3]))
        down = b[1] > a[1]
        x = ax + W / 2
        ends = (x, ay + H * down, x, by + H * (not down))
        at, anchor = (x + 6, (ends[1] + ends[3]) / 2 + 4), 'start'
    else:
        if b[0] - a[0] != 1:
            raise ValueError('%s -> %s: columns not side by side'
                             % (a[3], b[3]))
        ends = (ax + W, ay + H * start, bx, by + H * end)
        # near the head, where the lines of one box lie apart
        at = (ends[0] + (ends[2] - ends[0]) * .56,
              ends[1] + (ends[3] - ends[1]) * .56 - 3)
        anchor = 'middle'
    more = ' text-anchor="%s"' % anchor
    halo = more + (' stroke="#ffffff" stroke-width="4" '
                   'stroke-linejoin="round"')
    return ('<line x1="%g" y1="%g" x2="%g" y2="%g" marker-end="url(#ah)" '
            'stroke="#0b6e6a" stroke-width="1.6" />' % ends,
            text(*at, label, 11, 500, MONO, '#ffffff', halo)
            + text(*at, label, 11, 500, MONO, '#0b6e6a', more))


def draw(title, nodes, links):
    width = 2 * LEFT + W + max(n[0] for n in nodes.values()) * (W + GAP)
    height = 2 * TOP + H + max(n[1] for n in nodes.values()) * ROW

    def port(key, link, side):
        """Where a link meets the side of its box: in the order of the boxes
        at the other end."""
        same = sorted((k for k in links if k[side] == key
                       and nodes[k[0]][0] != nodes[k[1]][0]),
                      key=lambda k: nodes[k[1 - side]][1])
        return (same.index(link) + 1) / (len(same) + 1) if link in same else 0

    lines = [arrow(nodes[k[0]], nodes[k[1]], k[2], port(k[0], k, 0),
                   port(k[1], k, 1)) for k in links]
    return '\n'.join(
        ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" '
         'width="%d" height="%d" role="img" aria-label="%s">'
         % (width, height, width, height, escape(title, True)),
         '<rect width="%d" height="%d" fill="#ffffff" />' % (width, height),
         '<defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" '
         'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
         '<path d="M0 0L10 5L0 10z" fill="#0b6e6a" /></marker></defs>']
        + [box(n) for n in nodes.values()]
        + [line for line, _ in lines] + [label for _, label in lines]
        + ['</svg>', ''])


def main():
    with open(os.path.join(DOCS, 'rom-map.md'), encoding='utf-8') as f:
        known = set(re.findall(r'0x0[89][0-9A-F]{6}', f.read()))
    bad = 0
    for name, (title, nodes, links) in DIAGRAMS.items():
        for n in nodes.values():
            for a in re.findall(r'0x0[89][0-9A-F]{6}', n[4] + n[5]):
                if a not in known:
                    print('%s: %s (%s) is not in rom-map.md' % (name, a, n[3]))
                    bad += 1
        path = os.path.join(DOCS, 'rom-map', name + '.svg')
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(draw(title, nodes, links))
        print('%s: %d boxes, %d arrows' % (path, len(nodes), len(links)))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
