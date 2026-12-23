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
TABLES = {'samples': ('samples.tsv', ('address',))}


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


# ------------------------------------------------------------------- all of it

def export(rom, folder):
    export_samples(rom, folder)


def blocks(folder):
    """[(address, bytes)] of everything the files of `folder` hold."""
    found = _files(folder)
    return _load_samples(found)


def overlay(image, folder):
    for address, data in blocks(folder):
        image[address - B:address - B + len(data)] = data


def apply(builder, folder):
    """Returns how many records changed."""
    found = _files(folder)
    changed = _apply_samples(builder, found)
    builder.log.append(('audio', folder, changed))
    return changed
