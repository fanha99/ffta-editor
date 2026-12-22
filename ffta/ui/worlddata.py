"""The world map sheets of a workspace as the World map page edits them.  No Qt.

One record per place, plus one for the rules of the wandering clans.  Map
positions, paths, treasure and the law card stock are left to the files."""
import os

from ffta.gamedata import worldmap
from ffta.ui import data

# sheet -> (key column, the columns a place shows)
PLACE = {
    'locations': ('location', ['type', 'clan_weight', 'attack_interval',
                               'days_to_respond', 'help_mission',
                               'safe_percent', 'description_id']),
    'facilities': ('location', worldmap.FACILITIES),
    'towns': ('location', ['discount_item_types', 'items_by_freed_areas',
                           'fee_surcharge_percent_unfreed',
                           'fee_discount_percent_by_freed']),
    'clans': ('location', ['behaviour', 'goal']),
}
CLANS = 'clans 0'       # the record with the rules of the wandering clans
FILES = tuple(PLACE) + ('clan_chance', 'clan_rules')


class Sheet(data.Table):
    def __init__(self, workspace, name, key, number=int):
        self.name, self.key, self.fields = name, key, {}
        self.number = number
        self.path = workspace.at('world/%s.tsv' % name)
        self.original_path = os.path.join(workspace.original, 'world',
                                          name + '.tsv')
        self.original_columns, self.original = data._read(self.original_path,
                                                          key, number)
        self.load()

    def load(self):
        self.stamp = self._stamp()
        if self.stamp is None:
            self.columns, self.rows = list(self.original_columns), {}
        else:
            self.columns, self.rows = data._read(self.path, self.key,
                                                 self.number)

    def check(self, column, text):
        return text                     # World.check has done it

    def id_at_line(self, line):
        ids = list(self.rows)
        return ids[line - 2] if 0 <= line - 2 < len(ids) else None


class _Dry:
    """A builder that only lets a field refuse a value."""
    buf = bytes(64)         # every field of `_fields` is at address 0

    def write(self, address, value):
        pass


def _fields(descriptions):
    """{column: worldmap.Field} of FILES but clan_rules: what worldmap.tables
    accepts, without the ROM.  `descriptions` are the game's description ids."""
    num, nums, within = worldmap.num, worldmap.nums, worldmap._in

    def goal(text):
        if text.startswith('s'):
            return 0x80 | within(int(text[1:]), 1, worldmap.N)
        return within(int(text), 0, worldmap.N)

    def clan(parse):
        return worldmap.Field(None, lambda b, v: None, parse)

    fields = {
        'type': num(0, 4, 1, 8),
        'description_id': num(0, 2, min(descriptions), max(descriptions)),
        'clan_weight': num(0),
        'attack_interval': num(0),
        'days_to_respond': num(0, 2),
        'help_mission': num(0, 2, 0, worldmap.MISSIONS - 1),
        'safe_percent': nums(0, 31, 1, 0, 100),
        'discount_item_types': worldmap.discount_types(0),
        'items_by_freed_areas': nums(0, 30, 2, 0, worldmap.ITEMS - 1),
        'fee_surcharge_percent_unfreed': num(0, 2),
        'fee_discount_percent_by_freed': nums(0, 30),
        'behaviour': clan(lambda t: within(
            int(t), 0, len(worldmap.BEHAVIOURS) - 1)),
        'goal': clan(goal),
        'percent_minus_1': num(0, 1, 0, 100),
    }
    fields.update((f, num(0, 1, 0, worldmap.FACILITY_MAX[k]))
                  for k, f in enumerate(worldmap.FACILITIES))
    return fields


class World:
    name = 'worldmap'

    def __init__(self, workspace):
        self.sheets = {n: Sheet(workspace, n, key)
                       for n, (key, _) in PLACE.items()}
        self.sheets['clan_chance'] = Sheet(workspace, 'clan_chance',
                                           'active_clans')
        self.sheets['clan_rules'] = Sheet(workspace, 'clan_rules', 'rule', str)
        self.dry = _Dry()
        self.fields = _fields([int(r['description_id']) for r in
                               self.sheets['locations'].original.values()])
        self.cells = {}         # record -> {column: (sheet, row, column)}
        for n in self.sheets['locations'].original:
            self.cells['place %d' % n] = {
                c: (self.sheets[s], n, c)
                for s, (_, columns) in PLACE.items()
                if n in self.sheets[s].original for c in columns}
        chance = self.sheets['clan_chance']
        clans = {'chance %d' % n: (chance, n, 'percent_minus_1')
                 for n in chance.original}
        rules = self.sheets['clan_rules']
        clans.update((n, (rules, n, 'value')) for n in rules.original)
        self.cells[CLANS] = clans
        self.columns = list(dict.fromkeys(
            c for cells in self.cells.values() for c in cells))
        self.original = {i: {c: s.original[row][column]
                             for c, (s, row, column) in cells.items()}
                         for i, cells in self.cells.items()}

    def ids(self):
        return list(self.cells)

    @property
    def rows(self):
        return [i for i in self.cells if self.modified(i)]

    def get(self, i, column):
        if column not in self.cells[i]:
            return ''
        sheet, row, column = self.cells[i][column]
        return sheet.get(row, column)

    def changed(self, i, column):
        if column not in self.cells[i]:
            return False
        sheet, row, column = self.cells[i][column]
        return sheet.changed(row, column)

    def modified(self, i):
        return any(self.changed(i, c) for c in self.cells[i])

    def check(self, column, text):
        """`text` as it is to be stored; ValueError if the build would refuse."""
        if column.startswith('chance '):
            field = self.fields['percent_minus_1']
        else:       # a clan rule is a row of one column, checked by its own
            field = self.fields.get(column) or self.rules()[column]
        text = ' '.join(text.split())
        field.write(self.dry, field.parse(text))
        return text

    def rules(self):
        return {r[0]: worldmap.rule(*r[1:]) for r in worldmap.CLAN_RULES}

    def set(self, i, column, text):
        sheet, row, column = self.cells[i][column]
        sheet.set(row, column, text)

    def id_at(self, file, line):
        sheet = self.sheets.get(file)
        row = sheet and sheet.id_at_line(line)
        if row is None:
            return None
        return CLANS if file in ('clan_chance', 'clan_rules') \
            else 'place %d' % row

    def reload_if_changed(self):
        return any([s.reload_if_changed() for s in self.sheets.values()])
