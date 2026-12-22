"""The workspace's new scenes, `scenes/*.json` (docs/formats/scripts.md,
"Adding a scene"), as a list of steps a form can show.  No Qt here.

A step is one script line.  The lines the form knows become {'op': ..} with
their operands; any other stays {'op': 'other', 'line': ..}, so a script
written by hand keeps every byte of its meaning."""
import json
import os
import re

from ffta.ui.data import script_lengths
from ffta.scene import scriptasm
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
    'remove': ('actor',), 'look': ('actor', 'other'),
    'camera': ('actor', 'mode', 'amount'), 'wait': ('frames',),
    'music': ('song',), 'map': ('map',),
}


def parse(script, texts):
    """The script's lines and texts -> steps."""
    steps = []
    for line in script:
        line = ' '.join(line.split())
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
                    continue
                step['text'] = texts[n]
            break
        else:
            step = {'op': 'other', 'line': line}
        steps.append(step)
    return steps


def lines_of(steps):
    """Steps -> (script, texts)."""
    script, texts = [], []
    for step in steps:
        if step['op'] == 'other':
            script.append(step['line'])
            continue
        values = dict(step)
        if step['op'] == 'say':
            values['n'] = len(texts)
            texts.append(step['text'])
        script.append(_LINES[step['op']][1].format(**values))
    return script, texts


def new_step(op, actor, text=''):
    """A step as the form adds it, `actor` being the one worked with."""
    return dict({
        'say': {'actor': actor, 'flags': 0, 'text': text},
        'place': {'actor': actor, 'x': 8, 'y': 8, 'facing': 0,
                  'mode': '0/2', 'height': 0},
        'walk': {'actor': actor, 'x': 8, 'y': 8, 'facing': 0, 'route': 0,
                 'speed': 1},
        'remove': {'actor': actor}, 'look': {'actor': actor, 'other': actor},
        'camera': {'actor': actor, 'mode': 0, 'amount': 2},
        'wait': {'frames': 30}, 'music': {'song': 'default'},
        'other': {'line': 'wait_all'},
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
            if s['op'] in ('place', 'walk')}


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
        self.check_script(script, len(texts))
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

    def check_script(self, script, texts):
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
