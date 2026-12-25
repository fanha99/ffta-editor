"""The scene player's data of a workspace: its edits built into an image in
memory, which is then read as any ROM.

    data = built.of(ws)         # a workspace.Workspace
    data.scenes                 # {name of a new scene: its event number}
    data.play_image()           # the image: sound, spells and effects too

Nothing is written on disk.  What a build refuses is refused here, but for the
steps a scene shows nothing of (LEFT_OUT).
"""
from ffta import campaign
from ffta.core.follow import Follow
from ffta.core.rompath import take_rom
from ffta.field import mapdata
from ffta.gamedata import index
from ffta.gfx import portraits
from ffta.gfx.spells import numbers as spell_numbers
from ffta.scene import numbers, romdata

LEFT_OUT = ('laws', 'worldmap', 'ai')
# of campaign.build, each with a value in a workspace's project
SCENE = tuple(k for k in (*(s[0] for s in campaign.STEPS), 'music_voices')
              if k not in LEFT_OUT)
SPELLS = ('audio', 'spells')            # what an ability's effect is played of


class BuiltData(romdata.RomData):
    def __init__(self, image, base, scenes=()):
        """`base` is the ROM the image was built on."""
        super().__init__(image)
        self.scenes = dict(scenes)
        found = Follow(self.rom, base)
        self.places = {
            'portraits': found.follow(portraits.PORTRAITS),
            'portrait colours': found.follow(portraits.PAL_ARCHIVES[0]),
            'maps': found.follow(mapdata.TABLE),
            'weather': found.follow(romdata.WEATHER_TILES),
            'jobs': index.address(self.rom, 'jobs')}
        self.job_count = index.counts(self.rom)[0]['jobs']
        self.map_count = 255            # what an encounter can name


def of(ws):
    image, scenes = ws.image(SCENE)
    data = BuiltData(image, ws.rom, scenes)
    # the player's own numbers are in no image
    data._cache['numbers'] = numbers.load(ws.files)
    spell_numbers.use(ws.at('spells/player.tsv'))
    return data


def take_source(argv):
    """(what the player reads, the other arguments): the workspace
    `--workspace` names, with its edits, else the ROM image."""
    if '--workspace' in argv:
        from ffta.workspace import Workspace
        at = argv.index('--workspace')
        return of(Workspace(argv[at + 1])), argv[:at] + argv[at + 2:]
    path, argv = take_rom(argv)
    with open(path, 'rb') as f:
        return f.read(), argv
