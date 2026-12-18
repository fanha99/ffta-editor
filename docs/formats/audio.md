# Audio

[All formats](../formats.md)

Code: `tools/audio.py` (samples and `assets/audio/index.json`),
`tools/songmap.py` (`songmap.json`).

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

454 slots hold a song; 285 samples (1.90 MiB).

### A voice group has no stated length

Cut each group at the next group, at 128 voices, or at the first unknown type
byte: 69 + 48, 128, 127, 127.

### Script audio ids are song-table indices

**Opcodes `0x4B` (BGM) and `0x4C` (sound) take the song-table slot directly**
(from the code: `func_081451C0`, `func_08141570`).

| | id | player comes from |
|---|---|---|
| `0x4B` BGM | u8; `0xFF` = encounter record +0x26 | the slot's `player` field |
| `0x4C` sound | u16 | the mode byte: `0xFF`, `2` -> 1; `4` -> 2 |

| player | MusicPlayerInfo | max tracks | role |
|---|---|---|---|
| 0 | `0x0200F2A0` | 16 | music (45 slots, `0..49`) |
| 1 | `0x0200F2E0` | 6 | sound A |
| 2 | `0x0200F320` | 3 | sound B |

The player table is at `0x0814BB24`, 12 bytes per entry.

`0x4C` ids 122..167 are player-2 slots but mostly carry mode `0xFF` (player 1),
so moving a sound effect means fixing the mode byte too.

Unknown: what else the mode byte means; what `func_08121D80` (also called by
`0x4B`) does. Fanfares are started from compiled code, not scripts.

### What this does not do

No track events: no MIDI and no rebuilding. To choose music, use `index.json`
and `songmap.json`.
