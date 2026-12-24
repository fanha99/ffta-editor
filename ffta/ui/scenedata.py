"""The workspace's new scenes, `scenes/*.json` (docs/formats/scripts.md,
"Adding a scene"), as a list of steps a form can show.  No Qt here.

A step is one script line.  The lines the form knows become {'op': ..} with
their operands; any other stays {'op': 'other', 'line': ..}, so a script
written by hand keeps every byte of its meaning.

A step with 'side' runs alongside what follows it: a child script, written
where it starts and jumped over ("At the same time").  Neighbouring steps with
the same 'side' labels are one branch, run in order.  A 'join' step waits for
such children."""
import json
import os
import re

from ffta.ui.data import script_lengths
from ffta.battle import actors
from ffta.scene import newscene, scriptasm
from ffta.strings import textcodec as tc

FOLDER = 'scenes'
SCENE_MAP = 'scene'             # setmap: the battle's own map
# op -> (pattern of its line, how to write it back)
_LINES = {
    'say': (r'message \{(\d+)\} (\d+) (\d+)', 'message {{{n}}} {actor} {flags}'),
    'place': (r'place (\d+) (\d+)/(\d+) (\d+) (\d+/\d+) (\d+)',
              'place {actor} {x}/{y} {facing} {mode} {height}'),
    'walk': (r'walk_to (\d+) (\d+) (\d+) (\d+) (\d+) (\d+)',
             'walk_to {actor} {x} {y} {facing} {route} {speed}'),
    'turn': (r'facing (\d+) ([0-3]) 1', 'facing {actor} {facing} 1'),
    'gesture': (r'animate (\d+) (\d+) (\d+)', 'animate {actor} {anim} {mode}'),
    'pose': (r'set_animation (\d+) (\d+) (\d+)',
             'set_animation {actor} {anim} {picture}'),
    'stand': (r'refresh (\d+)', 'refresh {actor}'),
    'join': (r'wait_all', 'wait_all'),
    'remove': (r'remove_actor (\d+)', 'remove_actor {actor}'),
    'look': (r'lookat (\d+) (\d+)', 'lookat {actor} {other}'),
    'camera': (r'camera_on (\d+) (\d+) (\d+)',
               'camera_on {actor} {mode} {amount}'),
    'wait': (r'wait (\d+)', 'wait {frames}'),
    'music': (r'bgm (\w+)', 'bgm {song}'),
    'map': (r'setmap (\w+)', 'setmap {map}'),
    'setup': (r'maptype 1', 'maptype 1'),
    'units': (r'load_units', 'load_units'),
    'fade': (r'brightness 19 60 100', 'brightness 19 60 100'),
}
_KEYS = {
    'say': ('n', 'actor', 'flags'),
    'place': ('actor', 'x', 'y', 'facing', 'mode', 'height'),
    'walk': ('actor', 'x', 'y', 'facing', 'route', 'speed'),
    'turn': ('actor', 'facing'), 'gesture': ('actor', 'anim', 'mode'),
    'pose': ('actor', 'anim', 'picture'), 'stand': ('actor',),
    'remove': ('actor',), 'look': ('actor', 'other'),
    'camera': ('actor', 'mode', 'amount'), 'wait': ('frames',),
    'music': ('song',), 'map': ('map',),
}


# commands that no branch holds: they start, end or wait for a part of the
# script, or build the map under it.  Jumps and labels are out too.
NOT_IN_BRANCH = ('end', 'finish', 'goto', 'spawn', 'spawn_as', 'wait_all',
                 'wait_kind', 'stop_children', 'setmap', 'maptype',
                 'load_units')


def branchable(line):
    """Whether a script line may be part of a branch."""
    name = (line.split() or [''])[0]
    return name in scriptasm.BY_NAME and name not in NOT_IN_BRANCH \
        and not name.startswith(('if_', 'unless_'))


def line_of(step, n=0):
    """The script line of a step, `n` being its message number."""
    if step['op'] == 'other':
        return step['line']
    return _LINES[step['op']][1].format(**dict(step, n=n))


def _step(line, texts):
    """One line -> the step the form knows, or None."""
    for op, (pattern, _) in _LINES.items():
        m = re.fullmatch(pattern, line)
        if not m:
            continue
        step = {'op': op}
        for key, value in zip(_KEYS.get(op, ()), m.groups()):
            step[key] = int(value) if value.isdigit() else value
        if op == 'say':
            n = step.pop('n')
            if n >= len(texts):
                return None
            step['text'] = texts[n]
        return step
    return None


def _branch(lines, at, texts):
    """The branch written at `at` -> (its steps, the line after it), or None."""
    if at + 6 > len(lines):
        return None
    start = re.fullmatch(r'spawn @(\w+)', lines[at])
    past = re.fullmatch(r'goto @(\w+)', lines[at + 1])
    if not start or not past:
        return None
    a, b = start.group(1), past.group(1)
    if a == b or lines[at + 2] != '@%s:' % a or 'end' not in lines[at + 3:]:
        return None
    end = lines.index('end', at + 3)
    body = lines[at + 3:end]
    if not body or lines[end + 1:end + 2] != ['@%s:' % b] \
            or not all(map(branchable, body)):
        return None
    return [dict(_step(x, texts) or {'op': 'other', 'line': x}, side=[a, b])
            for x in body], end + 2


def parse(script, texts):
    """The script's lines and texts -> steps."""
    lines = [' '.join(line.split()) for line in script]
    steps, at = [], 0
    while at < len(lines):
        found = _branch(lines, at, texts)
        if found:
            steps += found[0]
            at = found[1]
        else:
            steps.append(_step(lines[at], texts)
                         or {'op': 'other', 'line': lines[at]})
            at += 1
    return steps


def fresh_side(steps, taken=()):
    """Two labels for a new branch, taken by no step nor in `taken`."""
    used = {label for side in taken for label in side}
    for step in steps:
        label = step['op'] == 'other' and scriptasm.DEFINE.match(step['line'])
        if label:
            used.add(label.group(1))
        if isinstance(step.get('side'), list):
            used.update(step['side'])
    n = 1
    while {'side%d' % n, 'side%d_done' % n} & used:
        n += 1
    return ['side%d' % n, 'side%d_done' % n]


def block(steps, at):
    """range() of the branch step `at` is in; of the step alone otherwise."""
    side = steps[at].get('side')
    start, stop = at, at + 1
    if isinstance(side, list):
        while start and steps[start - 1].get('side') == side:
            start -= 1
        while stop < len(steps) and steps[stop].get('side') == side:
            stop += 1
    return range(start, stop)


def move(steps, at, by):
    """(steps, where step `at` is now) after moving it one up or down.  Inside
    its branch it changes places; past the end, the whole branch moves, and a
    branch in the way is jumped over, so that no branch is cut in two."""
    new, mine, to = list(steps), block(steps, at), at + by
    if to in mine:
        new[at], new[to] = new[to], new[at]
        return new, to
    other = block(steps, to)
    first, second = sorted((mine, other), key=lambda r: r.start)
    new[first.start:second.stop] = (steps[second.start:second.stop]
                                    + steps[first.start:first.stop])
    return new, at + by * len(other)


def leave(steps, at):
    """(steps, where step `at` is now) with it waited for again.  From the
    middle of a branch it goes below it."""
    new, mine = [dict(s) for s in steps], block(steps, at)
    step = new[at]
    del step['side']
    if mine.start < at < mine.stop - 1:
        del new[at]
        at = mine.stop - 1
        new.insert(at, step)
    return new, at


def join_above(steps, at):
    """Step `at` in the branch of the step above it."""
    new = [dict(s) for s in steps]
    new[at]['side'] = steps[at - 1]['side']
    return new


def split_branch(steps, at):
    """Step `at` and the rest of its branch as a branch of their own."""
    new, side = [dict(s) for s in steps], fresh_side(steps)
    for n in range(at, block(steps, at).stop):
        new[n]['side'] = side
    return new


def lines_of(steps):
    """Steps -> (script, texts).  A 'side' of True gets labels of its own."""
    script, texts, done, at = [], [], [], 0
    while at < len(steps):
        side = steps[at].get('side')
        run = [steps[n] for n in block(steps, at)] if side else [steps[at]]
        at += len(run)
        if side:
            # labels of its own for a new branch, or one found cut in two
            if side is True or side in done:
                side = fresh_side(steps, done)
            done.append(side)
            script += ['spawn @' + side[0], 'goto @' + side[1],
                       '@%s:' % side[0]]
        for step in run:
            script.append(line_of(step, len(texts)))
            if step['op'] == 'say':
                texts.append(step['text'])
        if side:
            script += ['end', '@%s:' % side[1]]
    return script, texts


def problems(steps):
    """What would build and still go wrong: [(kind, step number, actor)]."""
    there, others, found = set(), {}, []    # others: left by no `remove`
    everyone = False                        # the battle's units are on the map
    for n, step in enumerate(steps):
        words = line_of(step).split() or ['']
        name = words[0]
        if name in ('end', 'finish') and not step.get('side'):
            found.append(('ends', n + 1, None))
        if name == 'spawn_encounter_units':
            everyone = True
        if name not in scriptasm.BY_NAME or len(words) < 2:
            continue
        actor = words[2 if name == 'spawn_actor' else 1:][:1]
        actor = int(actor[0]) if actor and actor[0].isdigit() else None
        if name in ('place', 'place5', 'spawn_actor', 'actor_to_spot'):
            there.add(actor)
            if name in ('spawn_actor', 'actor_to_spot'):
                others[actor] = n + 1
        elif name == 'remove_actor':
            there = there - {actor} if actor else set()
            others = {a: k for a, k in others.items() if actor and a != actor}
        elif step['op'] == 'other' and _names_actor(name) and not everyone \
                and actor is not None and 1 < actor < 128 \
                and actor not in there:
            found.append(('absent', n + 1, actor))
    return found + [('stays', n, a) for a, n in others.items()]


def _names_actor(name):
    """Whether the first operand of command `name` is a character on the map."""
    return scriptasm.BY_NAME[name] in actors.ACTOR_OPERANDS \
        and name not in ('clip_actor',)


def unjoined(steps):
    """Whether a step run alongside has no 'join' after it."""
    waiting = False
    for step in steps:
        if step.get('side'):
            waiting = True
        elif step['op'] == 'join':
            waiting = False
    return waiting


def new_step(op, actor, text=''):
    """A step as the form adds it, `actor` being the one worked with."""
    return dict({
        'say': {'actor': actor, 'flags': 0, 'text': text},
        'place': {'actor': actor, 'x': 8, 'y': 8, 'facing': 0,
                  'mode': '0/2', 'height': 0},
        'walk': {'actor': actor, 'x': 8, 'y': 8, 'facing': 0, 'route': 0,
                 'speed': 1},
        'turn': {'actor': actor, 'facing': 0},
        'gesture': {'actor': actor, 'anim': 8, 'mode': 0},
        'pose': {'actor': actor, 'anim': 0, 'picture': 0},
        'stand': {'actor': actor}, 'join': {},
        'remove': {'actor': actor}, 'look': {'actor': actor, 'other': actor},
        'camera': {'actor': actor, 'mode': 0, 'amount': 2},
        'wait': {'frames': 30}, 'music': {'song': 'default'},
        'other': {'line': 'shake_off'},
    }[op], op=op)


def opening(actor, text):
    """The steps of a new scene: what the generic battles' script does before
    its battle, and one line."""
    return ([{'op': 'map', 'map': SCENE_MAP}, {'op': 'setup'},
             {'op': 'units'}, new_step('music', actor), {'op': 'fade'},
             {'op': 'wait', 'frames': 60}]
            + [new_step('say', actor, text)])


def actors_before(steps, index):
    """{actor: (x, y)} as it stands after step `index`."""
    there = {}
    for step in steps[:index + 1]:
        if step['op'] in ('place', 'walk'):
            if step['op'] == 'place' or step['actor'] in there:
                there[step['actor']] = step['x'], step['y']
        elif step['op'] == 'remove':
            if step['actor']:
                there.pop(step['actor'], None)
            else:
                there.clear()
    return there


def facing_before(steps, index):
    """{actor: 0..3} as it stands after step `index`."""
    return {s['actor']: s['facing'] for s in steps[:index + 1]
            if s['op'] in ('place', 'walk', 'turn')}


class Scenes:
    """The scene files, each stored whole on a change."""

    def __init__(self, workspace):
        self.workspace = workspace
        self.folder = workspace.at(FOLDER)
        self.lens = script_lengths(workspace)
        self.load()

    def _files(self):
        if not os.path.isdir(self.folder):
            return []
        return sorted(n for n in os.listdir(self.folder)
                      if n.endswith('.json'))

    def _stamp(self):
        out = []
        for name in self._files():
            s = os.stat(os.path.join(self.folder, name))
            out.append((name, s.st_mtime_ns, s.st_size))
        return out

    def load(self):
        self.stamp = self._stamp()
        self.files, self.errors = {}, []
        for name in self._files():
            try:
                with open(os.path.join(self.folder, name),
                          encoding='utf-8-sig') as f:
                    spec = json.load(f)
                if not (isinstance(spec, dict)
                        and isinstance(spec.get('name'), str)
                        and isinstance(spec.get('script'), list)):
                    raise ValueError('a scene has "name" and "script"')
            except ValueError as e:     # a hand edit: say so, leave it alone
                self.errors.append('%s/%s: %s' % (FOLDER, name, e))
                continue
            self.files[name] = spec

    def reload_scenes(self):
        changed = self._stamp() != self.stamp
        if changed:
            self.load()
        return changed

    def names(self):
        return [s['name'] for s in self.files.values()]

    def steps(self, key):
        spec = self.files[key]
        return parse(spec['script'], spec.get('text', []))

    def text_of(self, key):
        """The file as it is stored, None for no file."""
        spec = self.files.get(key)
        return None if spec is None else \
            json.dumps(spec, ensure_ascii=False, indent=1) + '\n'

    def with_steps(self, key, steps):
        script, texts = lines_of(steps)
        self.check_script(script, len(texts),
                          self.files[key].get('battle'))
        spec = dict(self.files[key], script=script, text=texts)
        return json.dumps(spec, ensure_ascii=False, indent=1) + '\n'

    def new_file(self, name, actor, text):
        """(file name, its contents) for a scene not there yet."""
        taken, n = set(self._files()), 1
        while 'scene%d.json' % n in taken:
            n += 1
        script, texts = lines_of(opening(actor, text))
        spec = {'name': name, 'script': script, 'text': texts, 'battle': True}
        return ('scene%d.json' % n,
                json.dumps(spec, ensure_ascii=False, indent=1) + '\n')

    def check_script(self, script, texts, battle=False):
        """As the build assembles it: with the battle's lines after."""
        if battle:
            script = script + newscene.BATTLE + ['end']
        try:
            source = '\n'.join(script).format(*range(texts))
            scriptasm.loads(source, self.lens)
        except (IndexError, KeyError, scriptasm.AsmError) as e:
            raise ValueError(str(e) or type(e).__name__)

    @staticmethod
    def check_text(text):
        try:
            tc.loads(text)
        except tc.TextError as e:
            raise ValueError(e)

    def write(self, key, text):
        """Store one file; None removes it."""
        path = os.path.join(self.folder, key)
        if text is None:
            if os.path.exists(path):
                os.remove(path)
            self.files.pop(key, None)
        else:
            os.makedirs(self.folder, exist_ok=True)
            with open(path + '.tmp', 'w', encoding='utf-8', newline='') as f:
                f.write(text)
            os.replace(path + '.tmp', path)
            self.files[key] = json.loads(text)
            self.files = dict(sorted(self.files.items()))
        self.stamp = self._stamp()
