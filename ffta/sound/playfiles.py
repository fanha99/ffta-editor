"""The game's sound as files a person can edit, the folder audio/ of an export.

    export(rom, folder)         write them
    overlay(image, folder)      put their bytes into an image of the ROM's size
    apply(builder, folder)      write into a ROM what differs from it

A workspace's file is read where it has one, else the extracted copy.
Formats: docs/formats/audio.md ("Editable files").
"""
import os
import struct

from ffta.core import files
from ffta.core.arcfmt import BASE as B
from ffta.sound import audio, midisong, tracks as T

#: kind -> (file, the columns that name a row)
TABLES = {'samples': ('samples.tsv', ('address',)),
          'voices': ('voices.tsv', ('group', 'slot')),
          'keys': ('keys.tsv', ('address',)),
          'waves': ('waves.tsv', ('address',)),
          'songs': ('songs.tsv', ('slot',)),
          'unused': ('unused.tsv', ('address',))}
SONGS = 'songs'                     # the folder of the tracks, NNN.txt
UNUSED = 4                          # bytes read to tell a slot holds no song

ADSR = ('attack', 'decay', 'sustain', 'release')
SPLITS = (audio.KEYSPLIT, audio.PERCUSSION)
KEYS_PER_ROW = 12                   # an octave: the key tables step by it
WAVE = 16                           # bytes, 32 points of 4 bits


def _hex(value):
    return '0x%08X' % value


def _int(row, name, low, high, what):
    try:
        value = int(str(row.get(name)).strip(), 0)
    except ValueError:
        raise ValueError('%s: %s: %r is not a number'
                         % (what, name, row.get(name)))
    if not low <= value <= high:
        raise ValueError('%s: %s is %d..%d' % (what, name, low, high))
    return value


def _write(folder, kind, header, rows):
    with open(os.path.join(folder, TABLES[kind][0]), 'w', encoding='utf-8',
              newline='\n') as f:
        f.writelines('\t'.join(map(str, r)) + '\n' for r in [header, *rows])


def _files(folder):
    """A workspace's audio/ over the extracted one; else the folder itself."""
    folder = os.path.abspath(folder)
    was = os.path.join(os.path.dirname(folder), *files.ORIGINAL,
                       os.path.basename(folder))
    return files.Files(folder, was if os.path.isdir(was) else None)


def _rows(found, kind):
    """The rows of a table, None when the export has no such file."""
    name, keys = TABLES[kind]
    if not os.path.isfile(found.find(name)):
        return None
    return found.rows(name, keys=keys)


def _groups(rom):
    """{address: voice group} of every group a song reaches."""
    roots = {s['header']['voicegroup']
             for s in audio.songs(rom) if s['header']}
    return audio.walk_groups(rom, sorted(roots))


def _voices(rom):
    return [(at, voice) for at, group in sorted(_groups(rom).items())
            for voice in group['voices']]


# ------------------------------------------------------------------ samples

def _samples(rom):
    """{address: audio.sample} of every sample a voice names."""
    out = {}
    for _, voice in _voices(rom):
        if voice['type'] in audio.PCM:
            found = audio.sample(rom, voice['a'])
            if found:
                out[voice['a']] = found
    return dict(sorted(out.items()))


def _wav_name(address):
    return 'sample_%08X.wav' % address


def export_samples(rom, folder):
    """The samples as WAV and samples.tsv; returns how many."""
    os.makedirs(folder, exist_ok=True)
    found = _samples(rom)
    rows = []
    for at, s in found.items():
        audio.wav(os.path.join(folder, _wav_name(at)), rom, s)
        flags, pitch = struct.unpack_from('<2I', rom, at - B)
        rows.append((_hex(at), int(s['looped']), pitch, s['loop_start']))
    _write(folder, 'samples', ('address', 'loops', 'pitch', 'loop_start'),
           rows)
    return len(found)


def _sample_bytes(found, row, was=None):
    """Header and data of one row of samples.tsv and its WAV.  `was` is the
    pitch as extracted: when the WAV's rate and pitch disagree, an unchanged
    pitch gives way to the WAV."""
    address = int(row['address'], 0)
    what = 'audio: sample %s' % _hex(address)
    rate, data = midisong.read_wav(found.find(_wav_name(address)))
    looped = _int(row, 'loops', 0, 1, what)
    pitch = _int(row, 'pitch', 1024, 0xFFFFFFFF, what)
    loop = _int(row, 'loop_start', 0, len(data), what)
    if rate != pitch // 1024:
        if was is None or pitch == was:
            pitch = rate * 1024             # a new recording: its own rate
        elif rate != was // 1024:
            raise ValueError('%s: the WAV is at %d Hz and pitch says %d'
                             % (what, rate, pitch // 1024))
    return struct.pack('<4I', looped << 30, pitch, loop, len(data)) + data


def _pitches(found):
    """{address: pitch} of samples.tsv as extracted."""
    return {int(r['address'], 0): int(r['pitch'], 0)
            for r in files.read(found.was(TABLES['samples'][0]))}


def _load_samples(found):
    rows = _rows(found, 'samples')
    if rows is None:
        return []
    was = _pitches(found)
    return [(a, _sample_bytes(found, r, was.get(a)))
            for r in rows for a in [int(r['address'], 0)]]


def _apply_samples(builder, found):
    rows = _rows(found, 'samples')
    if rows is None:
        return 0
    rom = builder.src
    known = _samples(rom)
    order = sorted(known)
    pitches = _pitches(found)
    changed = 0
    for row in rows:
        address = int(row['address'], 0)
        if address not in known:
            raise ValueError('audio: there is no sample at %s; rows cannot be '
                             'added' % _hex(address))
        s = known[address]
        new = _sample_bytes(found, row, pitches.get(address))
        old = rom[address - B:address - B + 16 + s['length']]
        if new == old:
            continue
        after = order.index(address) + 1
        # up to the next sample; the last one keeps its own length
        room = order[after] - address - 16 if after < len(order) \
            else s['length']
        if len(new) - 16 > room:
            raise ValueError('audio: sample %s holds %d frames, the WAV has %d'
                             % (_hex(address), room, len(new) - 16))
        if len(new) - 16 < room:            # one frame on for the mixer
            loop = struct.unpack_from('<I', new, 8)[0]
            new += new[16 + loop:17 + loop] if new[3] & 0x40 else b'\0'
        builder.write(address, new)
        changed += 1
    return changed


# ------------------------------------------------------------------- voices

VOICE_COLUMNS = ('group', 'slot', 'type', 'key', 'pan', 'sweep', 'a', *ADSR,
                 'keys')


def _voice_row(rom, group, voice):
    split = voice['type'] in SPLITS
    four = struct.pack('<I', voice['b'])
    return ((_hex(group), voice['slot'], '0x%02X' % voice['type'],
             voice['base_key'], voice['pan'], voice['byte3'],
             _hex(voice['a']))
            + (('', '', '', '') if split else tuple(four))
            + (_hex(voice['b']) if split else '',))


def _voice_bytes(row, what):
    kind = _int(row, 'type', 0, 255, what)
    if kind not in audio.TYPES:
        raise ValueError('%s: type 0x%02X is not a kind of voice' % (what, kind))
    if kind in SPLITS:
        second = _int(row, 'keys', 0, 0xFFFFFFFF, what)
    else:
        second = int.from_bytes(bytes(_int(row, n, 0, 255, what)
                                      for n in ADSR), 'little')
    return struct.pack('<4B2I', kind, _int(row, 'key', 0, 255, what),
                       _int(row, 'pan', 0, 255, what),
                       _int(row, 'sweep', 0, 255, what),
                       _int(row, 'a', 0, 0xFFFFFFFF, what), second)


def _voice_at(row):
    return int(row['group'], 0) + int(row['slot']) * audio.VOICE_REC


def _load_voices(found):
    return [(_voice_at(r), _voice_bytes(r, 'audio: voice %s %s'
                                        % (r['group'], r['slot'])))
            for r in _rows(found, 'voices') or ()]


def _keys_region(rom):
    """(start, end) of the key tables: from the last voice group to 128 keys
    past the highest pointer a keysplit voice holds."""
    start = max(at + group['count'] * audio.VOICE_REC
                for at, group in _groups(rom).items())
    end = max(v['b'] for _, v in _voices(rom)
              if v['type'] == audio.KEYSPLIT) + 128
    return start, end


def _waves(rom):
    return sorted({v['a'] for _, v in _voices(rom) if v['type'] == 3})


def export_voices(rom, folder):
    _write(folder, 'voices', VOICE_COLUMNS,
           [_voice_row(rom, at, voice) for at, voice in _voices(rom)])
    start, end = _keys_region(rom)
    _write(folder, 'keys',
           ('address', *('k%d' % i for i in range(KEYS_PER_ROW))),
           [(_hex(at), *rom[at - B:min(at + KEYS_PER_ROW, end) - B])
            for at in range(start, end, KEYS_PER_ROW)])
    _write(folder, 'waves', ('address', *('s%d' % i for i in range(2 * WAVE))),
           [(_hex(at), *(b >> s & 15 for b in rom[at - B:at - B + WAVE]
                         for s in (4, 0))) for at in _waves(rom)])


def _key_bytes(row):
    what = 'audio: keys %s' % row['address']
    out = []
    for i in range(KEYS_PER_ROW):
        if row.get('k%d' % i) in (None, ''):    # the last row is short
            break
        out.append(_int(row, 'k%d' % i, 0, 255, what))
    return bytes(out)


def _wave_bytes(row):
    what = 'audio: wave %s' % row['address']
    points = [_int(row, 's%d' % i, 0, 15, what) for i in range(2 * WAVE)]
    return bytes(a << 4 | b for a, b in zip(points[::2], points[1::2]))


def _load_keys(found):
    return [(int(r['address'], 0), _key_bytes(r))
            for r in _rows(found, 'keys') or ()]


def _load_waves(found):
    return [(int(r['address'], 0), _wave_bytes(r))
            for r in _rows(found, 'waves') or ()]


def _check_voice(rom, data, what, known):
    kind, _, _, _, a, second = struct.unpack('<4B2I', data)
    if kind in audio.PCM and a not in known['samples']:
        raise ValueError('%s: a is not the address of a sample' % what)
    if kind == 3 and a not in known['waves']:
        raise ValueError('%s: a is not the address of a wave' % what)
    if kind in (1, 2) and a > 3 or kind == 4 and a > 1:
        raise ValueError('%s: a is the duty 0..3 of a square, 0 or 1 of noise'
                         % what)
    if kind in SPLITS and a not in known['groups']:
        raise ValueError('%s: a is not the address of a voice group' % what)
    if kind == audio.KEYSPLIT:
        start, end = known['keys']      # the pointer may lie before the table
        if not start - 128 < second < end:
            raise ValueError('%s: keys is not in the key tables' % what)


def _apply_voices(builder, found):
    rom = builder.src
    changed = 0
    known = None
    for row in _rows(found, 'voices') or ():
        group, slot = int(row['group'], 0), int(row['slot'])
        what = 'audio: voice %s %d' % (_hex(group), slot)
        at, data = _voice_at(row), _voice_bytes(row, what)
        if known is None:
            known = {'samples': set(_samples(rom)), 'waves': set(_waves(rom)),
                     'groups': set(_groups(rom)), 'keys': _keys_region(rom),
                     'voices': {(g, v['slot']) for g, v in _voices(rom)}}
        if (group, slot) not in known['voices']:
            raise ValueError('%s: there is no such voice; rows cannot be '
                             'added' % what)
        if data == rom[at - B:at - B + audio.VOICE_REC]:
            continue
        _check_voice(rom, data, what, known)
        builder.write(at, data)
        changed += 1
    return changed


def _apply_rows(builder, rows, addresses, what, limit=None):
    """Write the rows that differ; each must be one of `addresses`, as long
    as there ({address: length}), its changed bytes at most `limit`."""
    rom = builder.src
    changed = 0
    for at, data in rows:
        old = rom[at - B:at - B + len(data)]
        if data == old and addresses.get(at) == len(data):
            continue
        if addresses.get(at) != len(data):
            raise ValueError('audio: %s %s: a row keeps its address and its '
                             'number of values' % (what, _hex(at)))
        if limit is not None and any(x != y and x > limit
                                     for x, y in zip(data, old)):
            raise ValueError('audio: %s %s: values are 0..%d'
                             % (what, _hex(at), limit))
        builder.write(at, data)
        changed += 1
    return changed


def _apply_keys(builder, found):
    rows = _load_keys(found)
    if not rows:
        return 0
    start, end = _keys_region(builder.src)
    lengths = {at: min(KEYS_PER_ROW, end - at)
               for at in range(start, end, KEYS_PER_ROW)}
    return _apply_rows(builder, rows, lengths, 'keys', 127)


def _apply_waves(builder, found):
    rows = _load_waves(found)
    if not rows:
        return 0
    return _apply_rows(builder, rows,
                       dict.fromkeys(_waves(builder.src), WAVE), 'wave')


# ------------------------------------------------------------------- tracks

#: event name -> command byte, for those that are not a wait or a note
CODES = {name: code for code, name in T.ONE_BYTE.items()}
CODES.update({'end': T.FINE, 'goto': T.GOTO, 'call': T.PATT,
              'return': T.PEND, 'repeat': T.REPT, 'memacc': T.MEMACC,
              'xcmd': T.XCMD, 'note_off': T.EOT, 'tie': T.TIE})
#: command byte -> how many values follow (least, most); a jump's is a label
ARGS = {T.FINE: (0, 0), T.PEND: (0, 0), T.GOTO: (1, 1), T.PATT: (1, 1),
        T.REPT: (2, 2), T.MEMACC: (3, 3), T.XCMD: (2, 2), T.EOT: (0, 1),
        T.TIE: (0, 2), **dict.fromkeys(T.ONE_BYTE, (1, 1))}
JUMPS = (T.GOTO, T.PATT, T.REPT)


def _headers(rom):
    """{header address: (the first slot that names it, header)}"""
    out = {}
    for song in audio.songs(rom):
        h = song['header']
        if h:
            out.setdefault(h['addr'], (song['index'], h))
    return out


def _track_lines(rom, start, label):
    lines = []
    for at, name, args in T.events(rom, start):
        running = rom[at - B] < 0x80        # the command byte is left out
        if name in ('goto', 'call', 'repeat'):
            args = args[:-1] + [label[args[-1]]]
        if at in label:
            lines.append(' %s:' % label[at])
        lines.append('  ' + ' '.join(
            [name + '~' * running] + [str(a) for a in args]))
    return lines


def _song_text(rom, slot, h):
    targets = sorted({args[-1] for start in h['track']
                      for _, name, args in T.events(rom, start)
                      if name in ('goto', 'call', 'repeat')})
    label = {at: 'L%d' % n for n, at in enumerate(targets, 1)}
    lines = ['# the song of slot %d (songs.tsv)' % slot,
             'header %s' % _hex(h['addr']),
             'blocks %d' % h['blocks'],
             'priority %d' % h['priority'],
             'reverb %d' % h['reverb'],
             'voices %s' % _hex(h['voicegroup'])]
    for start in h['track']:
        lines.append('track %s' % _hex(start))
        lines += _track_lines(rom, start, label)
    return '\n'.join(lines) + '\n'


class _Event:
    def __init__(self, where, words):
        self.where = where
        self.name = words[0].rstrip('~')
        self.running = words[0].endswith('~')
        self.label = None
        args = words[1:]
        if self.name in ('wait', 'note'):
            clocks = self._byte(args[0]) if args else -1
            index = T.CLOCKS.index(clocks) if clocks in T.CLOCKS else -1
            if index < (self.name == 'note'):
                self._fail('%s takes one of %s clocks' % (
                    self.name, ' '.join(map(str, T.CLOCKS))))
            self.code = (0x80 if self.name == 'wait' else T.TIE) + index
            args = args[1:]
            low, high = (0, 0) if self.name == 'wait' else (0, 3)
        else:
            if self.name not in CODES:
                self._fail('there is no event %r' % self.name)
            self.code = CODES[self.name]
            low, high = ARGS[self.code]
        if not low <= len(args) <= high:
            self._fail('%s takes %d..%d value(s)' % (self.name, low, high))
        if self.code in JUMPS:
            self.label = args[-1]
            args = args[:-1]
        self.args = [self._byte(a) for a in args]
        if self.name in ('note', 'tie', 'note_off') \
                and any(a > 0x7F for a in self.args):
            self._fail('key, velocity and gate are 0..127')

    def _fail(self, why):
        raise ValueError('%s: %s' % (self.where, why))

    def _byte(self, text):
        try:
            value = int(text, 0)
        except ValueError:
            self._fail('%r is not a number' % text)
        if not 0 <= value <= 255:
            self._fail('%d is not 0..255' % value)
        return value


def _parse_song(text, name):
    """{'header': .., .., 'tracks': [(address or None, {label: event number},
    [_Event])]}"""
    head, parts = {}, []
    seen = {}                           # most lines repeat: one _Event each
    for number, line in enumerate(text.split('\n'), 1):
        words = line.split('#')[0].split()
        where = 'audio: %s line %d' % (name, number)
        same = seen.get(line)
        if same is not None:
            parts[-1][2].append(same)
            continue
        if not words:
            continue
        if words[0] == 'track':
            parts.append((int(words[1], 0) if len(words) > 1 else None,
                          {}, []))
        elif not parts:
            if len(words) != 2:
                raise ValueError('%s: a name and a number' % where)
            head[words[0]] = int(words[1], 0)
        elif len(words) == 1 and words[0].endswith(':'):
            label = words[0][:-1]
            if any(label in p[1] for p in parts):
                raise ValueError('%s: label %s twice' % (where, label))
            parts[-1][1][label] = len(parts[-1][2])
        else:
            event = seen[line] = _Event(where, words)
            parts[-1][2].append(event)
    for key, most in (('header', 0xFFFFFFFF), ('voices', 0xFFFFFFFF),
                      ('blocks', 255), ('priority', 255), ('reverb', 255)):
        if not 0 <= head.get(key, -1) <= most:
            raise ValueError('audio: %s: %s is missing or too large'
                             % (name, key))
    if not 1 <= len(parts) <= 16:
        raise ValueError('audio: %s: a song has 1..16 tracks' % name)
    for _, _, events in parts:
        ends = [i for i, e in enumerate(events) if e.name == 'end']
        if ends != [len(events) - 1]:
            raise ValueError('audio: %s: every track closes with its one `end`'
                             % name)
    head['tracks'] = parts
    return head


def _encode(events):
    """(bytes of a track, [offset of each event], [(offset, label)])."""
    out, at, holes = bytearray(), [], []
    running, open_ = None, False        # open_: the last one takes more values
    for e in events:
        at.append(len(out))
        args = bytes(e.args)
        # a command byte may be left out only where it reads back the same
        omit = (e.running and running == e.code and args and args[0] < 0x80
                and not open_)
        if not omit:
            out.append(e.code)
            if e.code >= 0xBD:
                running = e.code
        out += args
        if e.label is not None:
            holes.append((len(out), e.label))
            out += bytes(4)
        most = {T.EOT: 1, T.TIE: 2}.get(e.code, 3 if e.code > T.TIE else 0)
        open_ = len(args) < most
    return out, at, holes


def _assemble(song, name):
    """[(address, bytes)] of the header and the tracks.  Each track is at the
    address its line names while all fit so, else one follows the other."""
    parts = [(start, labels, *_encode(events))
             for start, labels, events in song['tracks']]
    first = parts[0][0]
    if first is None:
        raise ValueError('audio: %s: the first track line needs its address'
                         % name)
    places, end = [], first
    for start, _, data, _, _ in parts:
        if start is not None and start < end:
            places, end = [], first     # something grew: pack them all
            for _, _, data, _, _ in parts:
                places.append(end)
                end += len(data)
            break
        places.append(end if start is None else start)
        end = places[-1] + len(data)
    if end > song['header']:
        raise ValueError('audio: %s: the tracks are %d bytes too long for '
                         'their block' % (name, end - song['header']))
    where = {}
    for place, (_, labels, _, at, _) in zip(places, parts):
        for label, number in labels.items():
            where[label] = place + at[number]
    out = []
    for place, (_, _, data, _, holes) in zip(places, parts):
        for offset, label in holes:
            if label not in where:
                raise ValueError('audio: %s: there is no label %s'
                                 % (name, label))
            struct.pack_into('<I', data, offset, where[label])
        out.append((place, bytes(data)))
    header = struct.pack('<4BI%dI' % len(places), len(places), song['blocks'],
                         song['priority'], song['reverb'], song['voices'],
                         *places)
    return [(song['header'], header)] + out


def export_songs(rom, folder):
    os.makedirs(os.path.join(folder, SONGS), exist_ok=True)
    for slot, h in _headers(rom).values():
        with open(os.path.join(folder, SONGS, '%03d.txt' % slot), 'w',
                  encoding='utf-8', newline='\n') as f:
            f.write(_song_text(rom, slot, h))
    rows, unused = [], set()
    for i in range(audio.SONG_COUNT):
        at = audio.SONG_TABLE - B + 8 * i
        header, player = struct.unpack_from('<IH', rom, at)
        rows.append((i, _hex(header), player))
        if audio.in_rom(rom, header) and not audio.song_header(rom, header):
            unused.add(header)
    _write(folder, 'songs', ('slot', 'header', 'player'), rows)
    _write(folder, 'unused', ('address', *('b%d' % i for i in range(UNUSED))),
           [(_hex(a), *rom[a - B:a - B + UNUSED]) for a in sorted(unused)])


def _song_files(found):
    """{slot: parsed song} of songs/NNN.txt."""
    out = {}
    for name in found.listdir(SONGS):
        if not name.endswith('.txt'):
            continue
        if not name[:-4].isdigit():
            raise ValueError('audio: %s/%s is not named by a slot'
                             % (SONGS, name))
        with open(found.find(SONGS + '/' + name), encoding='utf-8-sig') as f:
            out[int(name[:-4])] = _parse_song(f.read(), name)
    return out


def _load_songs(found):
    out = []
    for slot, song in sorted(_song_files(found).items()):
        out += _assemble(song, '%03d.txt' % slot)
    for row in _rows(found, 'songs') or ():
        at = audio.SONG_TABLE + 8 * int(row['slot'])
        out.append((at, struct.pack(
            '<IH', _int(row, 'header', 0, 0xFFFFFFFF, 'audio: slot'),
            _int(row, 'player', 0, 0xFFFF, 'audio: slot'))))
    for row in _rows(found, 'unused') or ():
        out.append((int(row['address'], 0), _unused_bytes(row)))
    return out


def _unused_bytes(row):
    return bytes(_int(row, 'b%d' % i, 0, 255, 'audio: unused')
                 for i in range(UNUSED))


def _apply_tracks(builder, found):
    """Each song whose file differs from the ROM, inside the block the ROM's
    song has.  The slots written are noted in builder.sound_edits."""
    rom = builder.src
    songs = _song_files(found)
    if not songs:
        return 0
    headers = _headers(rom)
    groups = set(_groups(rom))
    changed = 0
    for slot, song in sorted(songs.items()):
        name = '%03d.txt' % slot
        if song['header'] not in headers or headers[song['header']][0] != slot:
            raise ValueError('audio: %s: header is not the one of slot %d'
                             % (name, slot))
        h = headers[song['header']][1]
        made = _assemble(song, name)
        if all(rom[a - B:a - B + len(d)] == d for a, d in made):
            continue
        if min(a for a, _ in made[1:]) < min(h['track']):
            raise ValueError('audio: %s: a track starts before the song\'s '
                             'block at %s' % (name, _hex(min(h['track']))))
        if len(song['tracks']) > h['tracks']:
            raise ValueError('audio: %s: the header has room for %d track(s)'
                             % (name, h['tracks']))
        if song['voices'] != h['voicegroup'] and song['voices'] not in groups:
            raise ValueError('audio: %s: voices is not the address of a voice '
                             'group' % name)
        for address, data in made:
            builder.write(address, data)
        builder.sound_edits.update(
            s['index'] for s in audio.songs(rom)
            if s['header'] and s['header']['addr'] == song['header'])
        changed += 1
    return changed


def _apply_table(builder, found):
    rows = _rows(found, 'songs')
    if rows is None:
        return 0
    rom = builder.src
    headers = _headers(rom)
    changed = 0
    for row in rows:
        slot = _int(row, 'slot', 0, audio.SONG_COUNT - 1, 'audio: slot')
        what = 'audio: slot %d' % slot
        at = audio.SONG_TABLE + 8 * slot
        was = struct.unpack_from('<IH', rom, at - B)
        header = _int(row, 'header', 0, 0xFFFFFFFF, what)
        player = _int(row, 'player', 0, 0xFFFF, what)
        if (header, player) == was:
            continue
        if header != was[0] and header not in headers:
            raise ValueError('%s: header is not the address of a song' % what)
        if player not in midisong.MAX_TRACKS:
            raise ValueError('%s: player is 0..2' % what)
        if header in headers \
                and headers[header][1]['tracks'] > midisong.MAX_TRACKS[player]:
            raise ValueError('%s: player %d plays %d track(s)'
                             % (what, player, midisong.MAX_TRACKS[player]))
        builder.write(at, struct.pack('<IH', header, player))
        builder.sound_edits.add(slot)
        changed += 1
    return changed


def _apply_unused(builder, found):
    for row in _rows(found, 'unused') or ():
        at = int(row['address'], 0)
        if _unused_bytes(row) != builder.src[at - B:at - B + UNUSED]:
            raise ValueError('audio: unused.tsv: the bytes at %s only mark an '
                             'empty slot and are not written' % _hex(at))
    return 0


# ------------------------------------------------------------------- all of it

def export(rom, folder):
    export_samples(rom, folder)
    export_voices(rom, folder)
    export_songs(rom, folder)


def blocks(folder):
    """[(address, bytes)] of everything the files of `folder` hold."""
    found = _files(folder)
    return (_load_samples(found) + _load_voices(found) + _load_keys(found)
            + _load_waves(found) + _load_songs(found))


def overlay(image, folder):
    for address, data in blocks(folder):
        image[address - B:address - B + len(data)] = data


def apply(builder, folder):
    """Returns how many records changed."""
    found = _files(folder)
    builder.sound_edits = set()     # the slots changed, for the music step
    changed = sum(step(builder, found) for step in (
        _apply_samples, _apply_voices, _apply_keys, _apply_waves,
        _apply_tracks, _apply_table, _apply_unused))
    builder.log.append(('audio', folder, changed))
    return changed
