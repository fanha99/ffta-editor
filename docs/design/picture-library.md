# One picture library

`ffta/pic/`: what every kind of picture shares, tiles, palettes, pieces, frames,
and putting them together ([how the game draws](../formats/graphics.md#screen-piece-lists)).
The library, the scene player's and the viewer's use of it are done; the kinds of
picture are still read and written by their own code.

## Rules

- `ffta/pic/` imports nothing else of `ffta`: no ROM address, no file path but
  the PNG it is given, no Qt. A test checks the imports.
- A picture stays **colour numbers** (palette row x 16 + pixel, 0 clear) until it
  is shown or saved, as on the GBA. A tint or another palette changes the
  colours, never the pixels.
- Colours are BGR555 words. RGB exists only in PNG files and on screen.
- What a kind needs that only the game's code knows (tile base, palette row,
  place) stays data given by that kind, as `banks_*.json` does.

## Layers

| layer | does | where |
|---|---|---|
| ROM | addresses, codecs; bytes to `Set` and changed tiles back | the kind's module (`portraits.py`, `sheets.py`, `banks.py`...) |
| files | `Set` to PNG + JSON/TSV and back, no ROM | the kind's module; to be split from the ROM part |
| library | the model, drawing, tracing, cutting | `ffta/pic/` |
| window | colour numbers to `QImage`, cached by palette | `ffta/ui/qpic.py` |

## Model (`pic/model.py`)

    Tiles     pixels: uint8 (n, 8, 8); bpp; origin: name or address of the block
    Piece     x, y, w, h, tile, row, hflip, vflip, bpp, priority
    Frame     pieces, duration, dx, dy, flip_x, flip_y      pieces may be empty
    Set       tiles, palettes {name: BGR555 words}, frames, animations
              {key: [frame number]}, anchor
    Drawn     numbers: uint8 (h, w); source: int32 (h, w); left, top

`x`, `y` count from the anchor, signed. The first piece is in front. A tilemap is
a `Set` of one frame whose pieces are 8x8. `source` says which tile pixel
(tile x 64 + pixel) each dot shows, -1 for none.

## Functions

| file | functions |
|---|---|
| `gba.py` | `tiles(data, bpp)`, `untiles(pixels, bpp)`; `piece(a0, a1, a2)`, `attributes(piece)`, `piece_list(data, at)`; `map_pieces(entries, width, add)`; `rgb(word)`, `word(rgb)`; the one shape table |
| `draw.py` | `compose(tiles, pieces) -> Drawn`; `text_map(tiles, entries, width)` (whole maps, faster); `placed(frame)`: its flips and offset applied to its pieces |
| `cut.py` | `places(tiles, pieces)`: every tile pixel under each dot, not only the top one; `changes(pictures)`: {tile pixel: number}, or `ValueError` for a dot no piece covers, a number of another row, one tile pixel changed two ways |
| `colour.py` | `scaled`, `between`, `blend(top, under, eva, evb)` on words and arrays |
| `png.py` | `read_indexed`, `write_indexed` (from `screens_gba.py`, which keeps the names) |
| `ui/qpic.py` | `image(numbers, words)` |

`source` serves the viewer (dot to tile to ROM address to every other picture
that shows it). `places` serves writing back: it replaces the same walk in
`bankimport.py` and `sheetimport.py`.

## How each kind fits

| kind | tiles | pieces | own part that stays |
|---|---|---|---|
| portrait | LZSS, 8bpp | OAM list | palette starts at 0x60; 3 COLOR MODEs |
| unit sprite | raw, 4bpp | OAM list a frame, up to 3 layers | action table, palette row of the user |
| screen banks | several blocks in one VRAM | OAM list, bare list or tilemap | `banks_*.json` |
| tile sheets (`panel_b`) | one block | the sheet's own layout | replaced by banks as they are found |
| item, UI icons | A7, 4bpp | one 16x16 piece | palette row table |
| field map | LZSS, 4bpp, animated tiles | tilemap, two layers; entry 0 is blank | clipping, animation copies |
| world map | several | OAM lists, tilemaps | screen composition, blend |
| font, dialogue box | raw, A7 | made by code | layout |
| spells, scene effects | raw, LZ77 | made by code | **only the tile decoder is shared**; `spellfast.py` and `ppu.py` keep the screen's blends and affine layers |

## Decisions

- **NumPy** is needed by the editor, the players, extracting and building.
- **No file format changes with the library.** `sprite.json` + `frames.tsv`,
  `bank.json` and `engine/sprites.json` already say piece, tile number and block,
  so readers can make a `Set` of them. One common format would mean upgrading
  every workspace.
- **One conversion to RGB: `c << 3 | c >> 2`** (`pic/bgr.py`; white is 255).
  Palettes are compared by their 5 bits, so sheets exported before it still match.
- **Tile pixel in several places:** the change is made everywhere and the names
  are listed, as `sheetimport.py` does.

## Left

The kinds one by one: addresses and codecs, files and display apart, as in the
layers above ([to do](../status.md#to-do)). `cut.py` gives the same changes and
refusals as `bankimport.plan` and `sheetimport.plan`; neither uses it yet.

When the write-back moves to `cut.py`:

- `sheetimport.py` takes the last object as the front one, the game the first.
  No shipped frame stacks two objects.
- `bankimport.py` can give a drawn dot to a clear piece that reaches in from the
  next cell of the sheet; `places` with a `box` a cell avoids it.

Still pixel by pixel in the scene player: `composed`, `gleam`, `flight`,
`white_copy`, `risen` in `stageview.py`.
