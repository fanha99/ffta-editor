# Audio

[All formats](../formats.md)

Code: `ffta/sound/audio.py` (samples and `assets/audio/index.json`),
`ffta/sound/songmap.py` (`songmap.json`), `ffta/sound/tracks.py` (track events),
`ffta/sound/midisong.py` (writing).

## MP2K audio

Nintendo's standard M4A / MP2K (Sappy) driver.

```
song table, 0x0814BB48, 640 entries of 8 bytes
    u32 header        song header, or junk in an unused slot
    u16 player        0, 1, 2
    u16 reserved

song header
    u8  tracks        1..16
    u8  blocks
    u8  priority
    u8  reverb
    u32 voicegroup
    u32 track[tracks]

voice, 12 bytes
    u8  type          0x00/0x08 PCM, 0x01..0x04 GB channels, 0x40 keysplit, 0x80 percussion
    u8  base_key
    u8  pan / sweep
    u8  (type-dependent)
    u32 a             PCM: the sample. keysplit/percussion: a sub-group
    u32 b             PCM: ADSR, a byte each. keysplit: the key table

PCM sample
    u32 flags         bit 30 = looped
    u32 pitch         base rate x 1024 (may exceed 48 kHz)
    u32 loop_start
    u32 length
    s8  data[length]
```

454 slots hold a song; 285 samples (1.90 MiB). Samples are laid end to end,
aligned to 4. The song table address came from the VG Music Studio config in
`other/` (`AFXE_00`), checked against the ROM.

### A voice group has no stated length

Cut each group at the next group, at 128 voices, or at the first unknown type
byte: 69 + 48, 128, 127, 127.

### Key tables

The eight keysplit voices share the group at `0x0814A004`. Their key tables
(byte per key = voice in the group) lie end to end at `0x0814B768..0x0814BA73`;
the pointer is biased by the table's lowest key (12 or 36), so it can point
before the data. GB wave patterns, 16 bytes each, follow to the player table.

### Script audio ids are song-table indices

**Opcodes `0x4B` (BGM) and `0x4C` (sound) take the song-table slot directly**
(from the code: `func_081451C0`, `func_08141570`).

| | id | player comes from |
|---|---|---|
| `0x4B` BGM | u8; `0xFF` = encounter record +0x26 | the slot's `player` field |
| `0x4C` sound | u16 | the mode byte: `0xFF`, `2` -> 1; `4` -> 2; else the mode is the player |

| player | MusicPlayerInfo | max tracks | role |
|---|---|---|---|
| 0 | `0x0200F2A0` | 16 | music (45 slots, `0..49`) |
| 1 | `0x0200F2E0` | 6 | sound A |
| 2 | `0x0200F320` | 3 | sound B |

The player table is at `0x0814BB24`, 12 bytes per entry, directly before the
song table.

`func_081416DC` starts the BGM only if bit 0 of `0x020084D8` is set, and keeps
the playing id at `0x020084D4`.

| id source | distinct ids |
|---|---|
| `0x4B` operands | 29 in 11..48, plus `0xFF`; all player-0 slots |
| `0x4C` operands | 44 in 122..639, mostly 600..639; none player 0 |
| immediates in code (21 of 29 `bl func_081416DC`) | 2, 6, 10, 12, 15, 42, 49 |
| encounter +0x26 | almost all 33..41 |

Live slots by player: 45 in `0..49` (music); 327, mostly 293..511 and 600..639;
82, mostly 100..156 and 275..292.

`0x4C` ids 122..167 are player-2 slots but mostly carry mode `0xFF` (player 1),
so moving a sound effect means fixing the mode byte too.

Unknown: what else the mode byte means; what `func_08121D80` (also called by
`0x4B`) does. Fanfares are started from compiled code, not scripts.

## Track events

`ffta/sound/tracks.py <rom> [song]` decodes them; all 454 songs (1,610 distinct
tracks) decode. Standard MP2K:

| Byte | Command | Operands |
|---|---|---|
| `80..B0` | wait 0..96 clocks | |
| `B1` | end of track | |
| `B2`, `B3` | goto, call pattern | u32 address |
| `B4` | return from pattern | |
| `B5` | repeat | u8 count, u32 address |
| `B9` | memory access | 3 bytes |
| `BA..C5`, `C8` | priority, tempo, key shift, voice, volume, pan, bend, bend range, LFO speed and delay, mod, mod type, tune | 1 byte |
| `CD` | extended | 2 bytes |
| `CE` | note off | optional key |
| `CF` | tie | optional key, velocity |
| `D0..FF` | note of 1..96 clocks | optional key, velocity, gate |

An operand is a byte below `0x80`. A byte below `0x80` where a command is
expected repeats the last command `>= 0xBD`.

A song's tracks are stored back to back, then its header on a 4-byte boundary;
446 songs fit exactly, and the other 8 have a spare `B1`, padding, or (402, 443)
a track no header points at.

## The play image's sound bytes

What `engine/play` took for sound (`playdata._sound`), 2,236,956 bytes, none of
them read by the spell or scene effects:

| Kind | Bytes | Editable export before |
|---|---|---|
| sample data | 1,987,587 | `audio/sample_*.wav`, read only |
| track events | 223,989 | none exact: `music/NN.mid` is one pass of slots 0..49 |
| song headers (454) | 10,072 | none |
| voice groups (499 voices) | 5,988 | none |
| sample headers (285) | 4,560 | none |
| song table (6 of the 8 bytes a slot) | 3,840 | none |
| key tables, and the 8 bytes after them | 788 | none |
| GB waves (8) | 128 | none |
| header the unused slots point at | 4 | none |

## Writing a song

`ffta/sound/midisong.py <rom> import SONG.mid SLOT OUT.gba` converts a MIDI file to
tracks and a header in free space and repoints the slot's song-table entry. A
MIDI program is a voice number in the donor song's voice group (`voices SONG`
lists what a song selects); a voice number indexes on from the group's address,
past the next group's start. A channel is a track: 16 on player 0, 6 and 3 on
the sound players. Loops jump back to the start.

`--sample VOICE=file.wav[,key=N][,loop=N]` makes a new instrument: the WAV
goes to free space as a PCM sample, and the song gets its own copy of the voice
group with that voice replaced. A sample plays at its `pitch` rate on MIDI key
60, so a recording of another note has the rate shifted to match.

`export SONG OUT.mid` writes one pass of a song (patterns and repeats followed,
loops not). All 45 music songs export with their notes.

Booted: a two-track song in slot 24, the opening's music; the player holds its
header, both tracks run, the clock moves and a sound channel plays a sample
added from a WAV (`tests/music_test.py --boot`, from RAM).

On a real NDS a new song in slot 42, the music the game starts with, plays and
is clearly heard, and so is a bell instrument made from a WAV. The headless
emulator has no sound output; levels and instruments are not checked by any
test.
