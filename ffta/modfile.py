"""`.fftamod`: a zip of what a workspace changes, and nothing else.

A spreadsheet keeps its changed and added rows, dialogue.txt and scripts.txt
their changed blocks, any other file is kept whole.  mod.json lists under
"removed" the files the workspace no longer has.  Layout: docs/workspace.md.

A workspace build also carries the same zip inside the image, in free space the
game never reads, so the built ROM can be opened again.
"""
import hashlib
import io
import json
import os
import re
import struct
import zipfile

from ffta.core.build import ROM_SHA1

BLOCKS = ('dialogue.txt', 'scripts.txt')
HEAD = re.compile(r'\[([^\]]*?\d+:\d+)')
# the block in a built image: magic, length of the zip, SHA-1 of the image as
# it is with the whole block still 0xFF
MAGIC = b'FFTAMOD1'
BLOCK = struct.Struct('<8sI20s')


def _read(path):
    with open(path, encoding='utf-8-sig') as f:
        return f.read()


# ------------------------------------------------------------- spreadsheets

def _notes(text):
    """The `#` lines above a sheet's header."""
    out = []
    for line in text.split('\n'):
        if not line.startswith('#'):
            break
        out.append(line)
    return ''.join(line + '\n' for line in out)


def _table(text):
    lines = [line.split('\t') for line in
             text[len(_notes(text)):].split('\n') if line]
    return lines[0], [dict(zip(lines[0], line)) for line in lines[1:]]


def _key(row, columns):
    return tuple(row.get(c, '') for c in columns)


def _key_columns(header, rows):
    """The shortest run of leading columns that names one row."""
    for n in range(1, len(header) + 1):
        if len({_key(r, header[:n]) for r in rows}) == len(rows):
            return header[:n]
    return header


def _text(header, rows):
    return ''.join('\t'.join(line) + '\n' for line in
                   [header] + [[r.get(c, '') for c in header] for r in rows])


def _rows_diff(was, now):
    header, old = _table(was)
    new_header, new = _table(now)
    key = _key_columns(header, old)
    by_key = {_key(r, key): r for r in old}
    every = set(header) | set(new_header)
    out = []
    for r in new:
        base = by_key.get(_key(r, key))
        if base is None or any(r.get(c, '') != base.get(c, '') for c in every):
            out.append(r)
    return _notes(now) + _text(new_header, out) if out else None


def _rows_merge(was, part):
    header, rows = _table(was)
    key = _key_columns(header, rows)
    part_header, changed = _table(part)
    header = header + [c for c in part_header if c not in header]
    at = {_key(r, key): i for i, r in enumerate(rows)}
    for r in changed:
        k = _key(r, key)
        if k in at:
            rows[at[k]] = dict(rows[at[k]], **r)
        else:
            rows.append(r)
    return _notes(was) + _text(header, rows)


# -------------------------------------------------------------- text blocks

def _blocks(text):
    """(preamble, {key: block}) of a file whose blocks start with [..n:m ..]."""
    preamble, out, key, lines = [], {}, None, []
    for line in text.split('\n') + [None]:
        m = line is not None and HEAD.match(line)
        if m or line is None:
            if key is None:
                preamble = lines
            else:
                out[key] = '\n'.join(lines).rstrip('\n')
            key, lines = m and m.group(1), []
        lines.append(line)
    return '\n'.join(preamble).rstrip('\n'), out


def _blocks_diff(was, now):
    old = _blocks(was)[1]
    out = [b for k, b in _blocks(now)[1].items() if old.get(k) != b]
    return '\n\n'.join(out) + '\n' if out else None


def _blocks_merge(was, part):
    preamble, blocks = _blocks(was)
    blocks.update(_blocks(part)[1])
    return '\n\n'.join(([preamble] if preamble else [])
                       + list(blocks.values())) + '\n'


def _kind(rel):
    if rel.endswith('.tsv'):
        return _rows_diff, _rows_merge
    if rel in BLOCKS:
        return _blocks_diff, _blocks_merge
    return None


# -------------------------------------------------------------- the archive

def pack(ws, status):
    """(files, the .fftamod as bytes) of what `status` says was changed.  The
    same changes give the same bytes."""
    files = {}
    for rel in status['modified'] + status['added']:
        kind = _kind(rel) if rel in status['modified'] else None
        if kind:
            part = kind[0](_read(os.path.join(ws.original, rel)),
                           _read(ws.at(rel)))
            if part is None:
                continue
            files[rel] = part.encode('utf-8')
        else:
            with open(ws.at(rel), 'rb') as f:
                files[rel] = f.read()
    mod = dict(ws.mod, rom_sha1=hashlib.sha1(ws.rom).hexdigest(),
               removed=status['missing'])
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, 'w') as z:
        for rel, data in [('mod.json', json.dumps(mod, indent=2))] \
                + sorted(files.items()):
            entry = zipfile.ZipInfo(rel, (1980, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(entry, data)
    return sorted(files), packed.getvalue()


def save(ws, out):
    """Write the workspace's changes to `out`.  Returns (files, status)."""
    status = ws.status()
    files, data = pack(ws, status)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, 'wb') as f:
        f.write(data)
    return files, status


def embed(builder, data):
    """Put a packed .fftamod into the image being built.  Call it last: the
    SHA-1 kept beside it covers everything written so far."""
    digest = hashlib.sha1(builder.result()).digest()
    builder.alloc(BLOCK.pack(MAGIC, len(data), digest) + data)


def embedded(rom):
    """The .fftamod inside a built image, or None if it holds none.
    ValueError if the image was changed after it was built: the workspace in
    it no longer says what the image holds."""
    at = rom.rfind(MAGIC)
    if at < 0 or at + BLOCK.size > len(rom):
        return None
    _, size, digest = BLOCK.unpack_from(rom, at)
    end = at + BLOCK.size + size
    if end > len(rom):
        return None
    blank = hashlib.sha1(rom[:at])
    blank.update(b'\xFF' * (end - at))
    blank.update(rom[end:])
    if blank.digest() != digest:
        raise ValueError('this image was changed after the workspace built it; '
                         'opening its workspace would lose those changes')
    return rom[at + BLOCK.size:end]


def source(path):
    """The .fftamod at `path`, or the one inside the built image there."""
    with open(path, 'rb') as f:
        data = f.read()
    if data[0xAC:0xB0] != b'AFXE':
        return data
    held = embedded(data)
    if held is None:
        raise ValueError('this image holds no workspace: it was not built by '
                         'one, or was built before images kept it')
    return held


def _safe(rel):
    """A name that stays inside the workspace and out of its own folders."""
    parts = rel.split('/')
    if '\\' in rel or ':' in rel or parts[0] == 'build' or any(
            not p or p.startswith('.') for p in parts):
        raise ValueError('refusing the file name %r' % rel)
    return rel


def read_mod(z, rom=None):
    """mod.json of an open .fftamod; with `rom`, it must be the one the mod
    was made on: the shipped ROM, or the modded image under "base_sha1"."""
    mod = json.loads(z.read('mod.json'))
    made_on = mod.pop('rom_sha1', None)
    if made_on != mod.get('base_sha1', ROM_SHA1) or (
            rom is not None and hashlib.sha1(rom).hexdigest() != made_on):
        raise ValueError('this mod was made for another ROM (SHA-1 %s)'
                         % made_on)
    for name in z.namelist() + mod.get('removed', []):
        _safe(name.rstrip('/'))
    return mod


def made_on_modded(path):
    """Whether the .fftamod or built image at `path` needs a modded image;
    False if it cannot be read, which opening it then reports."""
    try:
        with zipfile.ZipFile(io.BytesIO(source(path))) as z:
            return 'base_sha1' in json.loads(z.read('mod.json'))
    except (zipfile.BadZipFile, KeyError, ValueError, OSError):
        return False


def overlay(z, folder):
    """Put the files of an open .fftamod over a fresh workspace."""
    mod = read_mod(z)
    removed = mod.pop('removed', [])
    names = [n for n in z.namelist()
             if n != 'mod.json' and not n.endswith('/')]
    for rel in names:
        path = os.path.join(folder, *rel.split('/'))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        data = z.read(rel)
        kind = _kind(rel)
        if kind and os.path.exists(path):
            data = kind[1](_read(path),
                           data.decode('utf-8-sig')).encode('utf-8')
        with open(path, 'wb') as f:
            f.write(data)
    for rel in removed:
        path = os.path.join(folder, *rel.split('/'))
        if os.path.isfile(path):
            os.remove(path)
    with open(os.path.join(folder, 'mod.json'), 'w', encoding='utf-8') as f:
        json.dump(mod, f, indent=2)
    return names
