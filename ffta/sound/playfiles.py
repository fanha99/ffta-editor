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
from ffta.sound import audio, midisong

#: kind -> (file, the columns that name a row)
TABLES = {'samples': ('samples.tsv', ('address',)),
          'voices': ('voices.tsv', ('group', 'slot')),
          'keys': ('keys.tsv', ('address',)),
          'waves': ('waves.tsv', ('address',))}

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
    ROM's sample, which says whose rate counts when the two disagree."""
    address = int(row['address'], 0)
    what = 'audio: sample %s' % _hex(address)
    rate, data = midisong.read_wav(found.find(_wav_name(address)))
    looped = _int(row, 'loops', 0, 1, what)
    pitch = _int(row, 'pitch', 1024, 0xFFFFFFFF, what)
    loop = _int(row, 'loop_start', 0, len(data), what)
    if rate != pitch // 1024:
        if was is not None and pitch == was[0] and rate != was[0] // 1024:
            pitch = rate * 1024             # a new recording: its own rate
        elif was is not None and rate != was[0] // 1024:
            raise ValueError('%s: the WAV is at %d Hz and pitch says %d'
                             % (what, rate, pitch // 1024))
    return struct.pack('<4I', looped << 30, pitch, loop, len(data)) + data


def _load_samples(found):
    rows = _rows(found, 'samples')
    return [(int(r['address'], 0), _sample_bytes(found, r))
            for r in rows or ()]


def _apply_samples(builder, found):
    rows = _rows(found, 'samples')
    if rows is None:
        return 0
    rom = builder.src
    known = _samples(rom)
    order = sorted(known)
    changed = 0
    for row in rows:
        address = int(row['address'], 0)
        if address not in known:
            raise ValueError('audio: there is no sample at %s; rows cannot be '
                             'added' % _hex(address))
        s = known[address]
        was = struct.unpack_from('<4I', rom, address - B)
        new = _sample_bytes(found, row, (was[1],))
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
    for at, data in _load_voices(found):
        old = rom[at - B:at - B + audio.VOICE_REC]
        if data == old:
            continue
        if known is None:
            known = {'samples': set(_samples(rom)), 'waves': set(_waves(rom)),
                     'groups': set(_groups(rom)), 'keys': _keys_region(rom),
                     'voices': {g + v['slot'] * audio.VOICE_REC
                                for g, v in _voices(rom)}}
        what = 'audio: the voice at %s' % _hex(at)
        if at not in known['voices']:
            raise ValueError('%s: there is no such voice; rows cannot be '
                             'added' % what)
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


# ------------------------------------------------------------------- all of it

def export(rom, folder):
    export_samples(rom, folder)
    export_voices(rom, folder)


def blocks(folder):
    """[(address, bytes)] of everything the files of `folder` hold."""
    found = _files(folder)
    return (_load_samples(found) + _load_voices(found) + _load_keys(found)
            + _load_waves(found))


def overlay(image, folder):
    for address, data in blocks(folder):
        image[address - B:address - B + len(data)] = data


def apply(builder, folder):
    """Returns how many records changed."""
    found = _files(folder)
    changed = sum(step(builder, found) for step in (
        _apply_samples, _apply_voices, _apply_keys, _apply_waves))
    builder.log.append(('audio', folder, changed))
    return changed
