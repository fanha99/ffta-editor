"""The text of a Stage's dialogue box: which message it shows, and its pages."""
import struct

from ffta.scene import cutscenes as cs
from ffta.scene import preview
from ffta.strings import dlgarc, font, textbanks, textcodec
from ffta.strings.messages import entry_slots, expand_format1

B = 0x08000000
TEXT_TABLE = 0x0836D678         # slot 1 notices with a choice, 2 the others
NAMES = 0x085516D0              # what @r inserts
DOT = 0xC65                     # the glyph before an answer of a choice


def _u32(rom, address):
    return struct.unpack_from('<I', rom, address - B)[0]


def message_bytes(rom, base, index):
    """Entry `index` of the u16 bank at `base`, format 1 expanded."""
    offset = dict(entry_slots(rom, base))[index]
    flags, payload, _ = textbanks._read(rom, base + offset)
    return expand_format1(payload) if flags & 1 else payload


def source(rom, message, event):
    """(bank base, index, kind) of `message` in the scene of `event`."""
    ident, _, corner = message
    if corner == 'notice':
        slot = 1 if ident & 0x80 else 2
        return _u32(rom, TEXT_TABLE + 4 * slot), ident & 0x7F, 'notice'
    bank = preview.entry_of(rom, event)[2]
    shared = rom[cs.events_base(rom) - B + cs.SHARED_EVENT * 4 + 2]
    bank, index = cs.resolve_message(rom, bank, shared, ident)
    base = dlgarc.archive_base(rom)
    return (base + dlgarc.bank_offsets(rom, base)[bank], index,
            'centred' if corner is None else 'box')


class Page:
    def __init__(self):
        self.lines = [[]]       # [[(x, glyph)]]
        self.widths = [0]
        self.dots = []          # (x, line) of the answers' dots
        self.arrow = False      # @p: the page waits with the arrow shown

    def put(self, rom, glyph):
        self.lines[-1].append((self.widths[-1], glyph))
        self.widths[-1] += font.width(rom, glyph)

    def newline(self):
        self.lines.append([])
        self.widths.append(0)


def layout(rom, data):
    """The pages of a message."""
    pages = [Page()]

    def run(data):
        answers = 0
        if data[:1] == b'\x01':             # one byte a glyph, as names are
            for byte in data[1:data.index(0)]:
                pages[-1].put(rom, byte - 1)
            return
        for token in textcodec.tokens(data):
            page = pages[-1]
            if token[0] == 'glyph':
                page.put(rom, token[1])
            elif token[0] == 'nul':
                answers -= 1
                if answers:
                    page.widths[-1] += 2
                    page.dots.append((page.widths[-1], len(page.lines) - 1))
                    page.put(rom, DOT)
                    page.widths[-1] -= 2
            elif token[0] == 'ctrl':
                c = chr(token[1])
                if c == 's':
                    page.widths[-1] += 6
                elif c == 'n':
                    page.newline()
                elif c == 'p':
                    page.arrow = True
                elif c == 'c':
                    pages.append(Page())
                elif c in '<>':
                    page.widths[-1] += token[2] * (1 if c == '>' else -1)
                elif c == 'r':
                    at = _u32(rom, NAMES + 4 * token[2]) - B
                    run(rom[at:rom.index(0, at) + 1])
                elif c == 'S':
                    answers = 2
                    page.widths[-1] += 2
                    page.dots.append((page.widths[-1], len(page.lines) - 1))
                    page.put(rom, DOT)
                    page.widths[-1] -= 2

    run(data)
    while len(pages) > 1 and not any(pages[-1].lines):
        pages.pop()
    return pages


def pages(rom, message, event):
    """The pages of what `message` (Stage.message) shows; none when its
    number leads to no text in the scene's bank (6 of the shipped 1,426)."""
    base, index, _ = source(rom, message, event)
    try:
        data = message_bytes(rom, base, index)
        return layout(rom, data)
    except (KeyError, textcodec.TextError):
        return []
