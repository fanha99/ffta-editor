"""The pictures and editable tables under assets/ (a stage of extract_all).

The tables and pictures are the ones a workspace holds (ffta/workspace.py);
added to them are whole map pictures, item icons and the font.  Every PNG is
indexed, with its clear colour marked.
"""
import os

from ffta import workspace
from ffta.sound import audio
from ffta.field import render_maps
from ffta.gfx import assembled, banks, icons, sheets
from ffta.gfx.screens_gba import write_indexed
from ffta.scene import assetdata
from ffta.strings import font

FONT_ROW = 32                       # glyphs across the font sheet
FONT_COLOURS = [(255, 0, 255), (0, 0, 0), (110, 110, 110), (190, 190, 190)]


def font_sheet(rom, outdir):
    """glyphs.png, every glyph at its number, and widths.tsv."""
    rows = [bytearray(FONT_ROW * font.W)
            for _ in range(-(-font.COUNT // FONT_ROW) * font.H)]
    for i in range(font.COUNT):
        x = i % FONT_ROW * font.W
        for y, line in enumerate(font.glyph(rom, i)):
            rows[i // FONT_ROW * font.H + y][x:x + font.W] = bytes(line)
    colours = FONT_COLOURS + [(0, 0, 0)] * 12
    write_indexed(os.path.join(outdir, 'glyphs.png'), rows, colours,
                  transparent=[0])
    with open(os.path.join(outdir, 'widths.tsv'), 'w', newline='\n') as f:
        f.write('glyph\twidth\n' + ''.join(
            '0x%03X\t%d\n' % (i, font.width(rom, i))
            for i in range(font.COUNT)))


def samples(rom, outdir):
    """The sound samples as WAV; returns how many."""
    sample_at = {}
    roots = {s['header']['voicegroup']
             for s in audio.songs(rom) if s['header']}
    for group in audio.walk_groups(rom, sorted(roots)).values():
        for voice in group['voices']:
            if voice['type'] in audio.PCM:
                found = audio.sample(rom, voice['a'])
                if found:
                    sample_at.setdefault(voice['a'], found)
    for at, found in sorted(sample_at.items()):
        audio.wav(os.path.join(outdir, 'sample_%08X.wav' % at), rom, found)
    return len(sample_at)


def export(rom, outdir, check):
    """Write them under `outdir`; `check(label, got, want)` hears how it went."""
    failed = []
    workspace._extract(rom, outdir, failed=failed)
    check('asset steps that failed', failed, [])
    check('map pictures',
          render_maps.export(rom, os.path.join(outdir, 'maps')), 162)
    check('sprite sheets',
          len(sheets.export(rom, os.path.join(outdir, 'sprites'))), 244)
    check('assembled screen pictures', assembled.export_screens(
        rom, os.path.join(outdir, 'screens', 'assembled')) > 0, True)
    done = banks.export(rom, os.path.join(outdir, 'screens', 'banks'))
    check('piece banks with no picture',
          [n for n, count in done.items() if not count], [])
    check('assembled spell pictures', assembled.export_spells(
        rom, os.path.join(outdir, 'spells', 'assembled'))[1], 1147)
    items, _ = icons.export(rom, os.path.join(outdir, 'icons'))
    check('item icons', len(items) > 0, True)
    os.makedirs(os.path.join(outdir, 'audio'), exist_ok=True)
    check('sound samples', samples(rom, os.path.join(outdir, 'audio')), 285)
    os.makedirs(os.path.join(outdir, 'font'), exist_ok=True)
    font_sheet(rom, os.path.join(outdir, 'font'))
    assetdata.export(rom, outdir)       # what else the scene player reads
