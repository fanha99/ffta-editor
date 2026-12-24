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
    sheets = None           # the image has the edited sheets already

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
