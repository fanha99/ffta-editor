"""The text of a Stage's dialogue box: which message it shows, and its pages.

`data` is a romdata.RomData or an assetdata.AssetData.
"""

from ffta.scene import cutscenes as cs
from ffta.scene import clan as clans
from ffta.strings import textcodec

DOT = 0xC65                     # the glyph before an answer of a choice
MARCHE = 2                      # his special unit: `@%0` puts his name in


def source(data, message, event):
    """(text kind, bank, index, box kind) of `message` in the scene of
    `event`."""
    ident, _, corner = message
    if corner == 'notice':
        slot = 1 if ident & 0x80 else 2
        return 'table', slot, ident & 0x7F, 'notice'
    bank, index = cs.resolve_message(None, data.entry(event)[2],
                                     data.shared_bank(), ident)
    return 'story', bank, index, 'centred' if corner is None else 'box'


class Page:
    def __init__(self):
        self.lines = [[]]       # [[(x, glyph)]]
        self.widths = [0]
        self.dots = []          # (x, line) of the answers' dots
        self.arrow = False      # @p: the page waits with the arrow shown
        self.ticks = 0          # letters and commands the game steps through

    def put(self, data, glyph):
        self.ticks += 1
        self.lines[-1].append((self.widths[-1], glyph))
        self.widths[-1] += data.width(glyph)

    def newline(self):
        self.lines.append([])
        self.widths.append(0)


def player_name(data):
    """The player's name as New Game gives it, in the bytes of a message."""
    def make():
        member = clans.new_game(data).by_special(MARCHE)
        return textcodec.loads(member.name if member else 'Marche')
    return data._once('player name', make)


def layout(data, text):
    """The pages of a message's bytes."""
    pages = [Page()]

    def run(text):
        answers = 0
        if text[:1] == b'\x01':             # one byte a glyph, as names are
            for byte in text[1:text.index(0)]:
                pages[-1].put(data, byte - 1)
            return
        for token in textcodec.tokens(text):
            page = pages[-1]
            if token[0] == 'glyph':
                page.put(data, token[1])
            elif token[0] == 'nul':
                answers -= 1
                if answers:
                    page.widths[-1] += 2
                    page.dots.append((page.widths[-1], len(page.lines) - 1))
                    page.put(data, DOT)
                    page.widths[-1] -= 2
            elif token[0] == 'ctrl':
                c = chr(token[1])
                # a command takes the time of a letter (func_08012950); the
                # ends of a page do not, a name only its letters
                if c in 'snc<>S':
                    page.ticks += 1
                elif c == '%' and token[2] == 0:
                    run(player_name(data))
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
                    run(data.name(token[2]))
                elif c == 'S':
                    answers = 2
                    page.widths[-1] += 2
                    page.dots.append((page.widths[-1], len(page.lines) - 1))
                    page.put(data, DOT)
                    page.widths[-1] -= 2

    run(text)
    while len(pages) > 1 and not any(pages[-1].lines):
        pages.pop()
    return pages


def pages(data, message, event):
    """The pages of what `message` (Stage.message) shows; none when its
    number leads to no text in the scene's bank (6 of the shipped 1,426)."""
    kind, bank, index, _ = source(data, message, event)
    try:
        return layout(data, data.message(kind, bank, index))
    except (KeyError, textcodec.TextError):
        return []
