# Boot tests

Images run headlessly on the mGBA core (`ffta/core/mgba.py`; `RECOMP` names
another emulator) and compared frame by frame with the
unmodified ROM (`tests/boot_test.py`). Every relocation image needs a wipe
control next to it: a relocation that is ignored plays perfectly. Check what the
control actually destroys, not only that it fails.

| Image | What it does | Result |
|---|---|---|
| `null`, `textnull`, `scriptnull` | rebuild with no edits | byte-identical to the source |
| `dlgwreck` | **control**: wipe the dialogue archive | freezes: portrait, no bubble |
| `dlgmoved` | relocate it, wipe the original | identical to the original |
| `dlggrow` | and the opening line 63 -> 117 bytes | three-line bubble on screen |
| `dlgpack` | the same line compressed | identical to `dlggrow` |
| `scriptgrow0` | all 233 script slots 16 bytes longer, original wiped | identical |
| `scriptgrow` | plus 8 `wait 255` in the opening | the scene lags |
| `enctabwreck` | **control**: wipe encounter records | dead from frame 3,720 |
| `enctab` | table moved, 31 pointers repointed | identical |
| `enctabgrow` | plus 8 records | identical |
| `maptabwreck` | **control**: wipe all 162 map records | dead by 3,720 |
| `maptab` | records moved, 29 pointers repointed | identical |
| `maptabgrow` | plus 4 records | identical |
| `slotref` | encounter 30 (opening) sent to map id 6 | snowball fight in a bedroom |
| `slotnew` | same content as encounter 443 on map id 163 | identical to `slotref` |
| `slotnoenc`, `slotnomap` | **controls**: wipe the new record | dead by 3,720 |

`tests/mapdata_test.py --boot`: the opening on a new map slot with a re-encoded
copy of its map is identical to the original; edited tiles, palette, layers,
clipping or terrain each differ.

`tests/spells_test.py --boot`: the first item of `newbattle_test.py`'s battle,
with the Potion given Fire's animation; turning Fire's colours changes the burst
(frame 20,200) and nothing before it.

`make_mod.py` also builds `map`, `units`, `full`, `wreck`, `moved`, `moved0`,
`full0` and `text`, for the in-place and relocation mechanisms.

`selftest.py` section [7] checks that the dump-and-apply tools produce the exact
bytes of `dlggrow` and `scriptgrow0`.

`tests/workspace_test.py --boot`: a new workspace with a title picture, a line,
a portrait and map 1's colours edited; all four show (frames 600 and 2,400). An
unedited workspace builds the ROM's bytes.

`tests/builds_test.py --boot`, frame 15,100 of `newbattle_test.py`'s battle: the
Goblin's sprite sheet in other colours changes only the Goblin. The battle's map
exported to Tiled and imported looks the same; tiles changed in the `.tmx` show.
Two of the template encounter's start tiles moved in `battles/encounters.tsv`
move on the deployment screen. AI rule 21 judged like rule 14 (never): the Goblin
walks off instead of attacking (frame 20,100, every turn a Wait); rule 2 changed
the same way does nothing. A dispatch held in the save returns after travel and
pays the 1,000 gil added in `stats/missions.tsv` (RAM).

It also plays a scene made with the Scenes page's functions
(`ffta/ui/scenedata.py`), under New Game, once whole and once with each step
left out or changed: turn, gesture once and repeated, stand, pose, box corners
130 and 146, a walk "at the same time" and the wait for it. It reaches the
battle. And ability 347 (Fire's copy at 9 MP), put into Viera entry 55 on the
Learn lists page: the archer who has mastered it sees it in Aim under the
entry's name (the cast's banner has the ability's own), casts it for 9 MP; not
mastered it is not listed; a bow whose grant names the entry teaches it in a new
game.
