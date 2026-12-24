#!/usr/bin/env python3
"""What a modded image changes, compared with the shipped ROM.

    python -m ffta.modreport MOD.gba [-o REPORT.txt] [--full] [--asm]

Game data is read with the workspace's extractors and compared record by
record.  Code is compared byte by byte: the report says where it changed, and
which routine that is when docs/code-map.md names it, not what the change does.
--full lists every changed record; --asm adds the instructions before and after
(needs capstone).  `--rom PATH` names the shipped ROM.
"""
import argparse
import bisect
import contextlib
import glob
import hashlib
import io
import os
import re
import struct
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

from ffta import export_assets, modfile, workspace
from ffta.core.build import ROM_SHA1, allow_base
from ffta.core.rompath import MISSING, default_rom
from ffta.gamedata import index, stats

B = 0x08000000
CODE_END = 0x148000         # the shipped code and its literal pools end here
PACKAGE = os.path.dirname(os.path.abspath(__file__))
CODE_MAP = os.path.join(os.path.dirname(PACKAGE), 'docs', 'code-map.md')
LIMIT = 15                  # lines of one list, without --full


def runs(a, b, gap=8):
    """[(start, end)] where a and b differ, over their common length; runs
    fewer than `gap` equal bytes apart are one."""
    out = []
    n = min(len(a), len(b))
    for block in range(0, n, 0x1000):
        if a[block:block + 0x1000] == b[block:block + 0x1000]:
            continue
        for i in range(block, min(block + 0x1000, n)):
            if a[i] != b[i]:
                if out and i - out[-1][1] <= gap:
                    out[-1][1] = i + 1
                else:
                    out.append([i, i + 1])
    return [tuple(r) for r in out]


def words(rom, end):
    return struct.unpack_from('<%dI' % (end // 4), rom)


# ------------------------------------------------------------------ names

def routines(rom):
    """(sorted routine starts, {start: what docs/code-map.md says it does}).
    A start is a `push {.., lr}` or the target of a BL; a routine with neither
    counts as part of the one before it."""
    starts, told = set(), {}
    half = struct.unpack_from('<%dH' % (CODE_END // 2), rom)
    for i in range(len(half) - 1):
        hi, lo = half[i], half[i + 1]
        if hi & 0xFF00 == 0xB500:       # reached only by pointer, or by BL
            starts.add(B + i * 2)
        if hi & 0xF800 == 0xF000 and lo & 0xF800 == 0xF800:     # a Thumb BL
            off = (hi & 0x7FF) << 12 | (lo & 0x7FF) << 1
            off -= (off & 0x400000) << 1
            to = i * 2 + 4 + off
            if 0 <= to < CODE_END and half[to // 2] & 0xFE00 == 0xB400:
                starts.add(B + to)
    if os.path.exists(CODE_MAP):
        with open(CODE_MAP, encoding='utf-8') as f:
            for line in f:
                cells = line.split('|')
                if len(cells) < 4:
                    continue
                for a in re.findall(r'`(0[8][01][0-9A-F]{5})`', cells[1]):
                    told[int(a, 16)] = cells[2].strip()
    return sorted(starts | set(told)), told


def tool_addresses():
    """{ROM data address: 'file NAME'} of every address a tool assigns to a
    name; where two do, the first in gamedata/ order wins."""
    out = {}
    for path in sorted(glob.glob(os.path.join(PACKAGE, '**', '*.py'),
                                 recursive=True),
                       key=lambda p: (os.sep + 'gamedata' + os.sep not in p, p)):
        if path == os.path.abspath(__file__):
            continue
        name = os.path.relpath(path, PACKAGE).replace(os.sep, '/')
        with open(path, encoding='utf-8') as f:
            for line in f:
                first = re.match(r'([A-Z][A-Z0-9_]*)\b[^=]*=', line)
                if not first:
                    continue
                for a in re.findall(r'\b0x(0[89][0-9A-Fa-f]{6})\b', line):
                    at = int(a, 16)
                    if at >= B + CODE_END:
                        out.setdefault(at, '%s %s' % (name, first.group(1)))
    return out


# ------------------------------------------------------------------ bytes

def pointer_changes(old, new):
    """[(code address, was, now)]: a literal that held an address and now
    holds another one inside the image."""
    out = []
    for i, (x, y) in enumerate(zip(words(old, CODE_END),
                                   words(new, CODE_END))):
        if x != y and B <= y < B + len(new) and x >> 24 in (2, 3, 8):
            out.append((B + i * 4, x, y))
    return out


def new_blocks(old, new, changed):
    """[(start, end, [addresses that point into it])] written over free space."""
    free = []
    for a, b in changed:
        if a >= CODE_END and old[a:b] == b'\xff' * (b - a):
            if free and a - free[-1][1] <= 256:
                free[-1][1] = b
            else:
                free.append([a, b])
    starts = [a for a, _ in free]
    refs = [[] for _ in free]
    for i, w in enumerate(words(new, len(new))):
        at = w - B
        if 0 <= at < len(new):
            k = bisect.bisect_right(starts, at) - 1
            if k >= 0 and at < free[k][1] and not free[k][0] <= i * 4 < free[k][1]:
                refs[k].append(B + i * 4)
    return [(a, b, r) for (a, b), r in zip(free, refs)]


def data_blocks(old, changed, named):
    """[(block start, bytes changed, name)] of changes to shipped data.  A
    block starts where the code or a tool holds its address."""
    starts = sorted({w for w in words(old, CODE_END)
                     if B + CODE_END <= w < B + len(old)} | set(named))
    totals = {}
    for a, b in changed:
        if a < CODE_END or old[a:b] == b'\xff' * (b - a):
            continue
        k = bisect.bisect_right(starts, B + a) - 1
        at = starts[k] if k >= 0 else B + CODE_END
        totals[at] = totals.get(at, 0) + sum(1 for _ in range(a, b))
    return [(at, n, named.get(at, '')) for at, n in sorted(totals.items())]


# ------------------------------------------------------------------ records

def extract(path, out, modded, step):
    """Run in a worker: one extraction step of the image at `path`."""
    with open(path, 'rb') as f:
        rom = f.read()
    failed = []
    if modded:
        try:
            allow_base(rom)
        except ValueError as e:
            if step == export_assets.STEPS[0]:      # say it once
                failed.append(('writing tools', str(e)))
    with contextlib.redirect_stdout(io.StringIO()):
        export_assets.export(rom, out, failed, only=step)
    return failed


def row_changes(was, now):
    """Lines saying which rows of one spreadsheet differ, cell by cell."""
    header, old = modfile._table(was)
    new_header, new = modfile._table(now)
    key = modfile._key_columns(header, old)
    before = {modfile._key(r, key): r for r in old}
    out = []
    for r in new:
        k = modfile._key(r, key)
        base = before.pop(k, None)
        label = ' '.join(k) + (' ' + r['name'] if r.get('name')
                               and 'name' not in key else '')
        if base is None:
            out.append('added   %s' % label)
            continue
        cells = ['%s %s -> %s' % (c, base.get(c, ''), r.get(c, ''))
                 for c in new_header if r.get(c, '') != base.get(c, '')]
        if cells:
            out.append('%s: %s' % (label, ', '.join(cells)))
    out += ['removed %s' % ' '.join(k) for k in before]
    return out


def sheet_changes(was, now):
    """({file: [lines]}, [other files that differ]) of two extracted folders."""
    old, new = workspace._files(was), workspace._files(now)
    sheets, other = {}, []

    def read(path):
        with open(path, 'rb') as f:
            return f.read()

    # thousands of files just written: opening them one by one is slow on
    # Windows, where each is scanned at its first open
    with ThreadPoolExecutor(32) as pool:
        data = {p: pool.submit(read, p) for p in
                (os.path.join(d, rel) for rel in old.keys() & new.keys() for d in (was, now))}

    for rel in sorted(old.keys() | new.keys()):
        if workspace.read_only(rel):
            continue
        a, b = os.path.join(was, rel), os.path.join(now, rel)
        if rel not in old or rel not in new:
            other.append('%s (%s)' % (rel, 'new' if rel in new else 'gone'))
            continue
        x, y = data[a].result(), data[b].result()
        if x == y:
            continue
        if rel.endswith('.tsv'):
            lines = row_changes(x.decode('utf-8-sig').replace('\r', ''),
                                y.decode('utf-8-sig').replace('\r', ''))
        elif rel in modfile.BLOCKS:
            before = modfile._blocks(x.decode('utf-8-sig'))[1]
            after = modfile._blocks(y.decode('utf-8-sig'))[1]
            lines = ['[%s]' % k for k in after if before.get(k) != after[k]]
            lines += ['removed [%s]' % k for k in before if k not in after]
        else:
            other.append(rel)
            continue
        if lines:
            sheets[rel] = lines
    return sheets, other


# ------------------------------------------------------------------ report

def disassemble(rom, a, b):
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    md.skipdata = True
    return ['%08X  %s %s' % (i.address, i.mnemonic, i.op_str)
            for i in md.disasm(rom[a:b], B + a)]


def report(original_path, mod_path, full=False, asm=False):
    with open(original_path, 'rb') as f:
        old = f.read()
    with open(mod_path, 'rb') as f:
        new = f.read()
    if hashlib.sha1(old).hexdigest() != ROM_SHA1:
        raise SystemExit('%s is not the shipped ROM (SHA-1 %s)'
                         % (original_path, ROM_SHA1))
    if len(new) < len(old):
        raise SystemExit('%s is shorter than the ROM' % mod_path)

    changed = runs(old, new)
    named = tool_addresses()
    starts, told = routines(old)
    moved = pointer_changes(old, new)
    blocks = new_blocks(old, new, changed)

    with tempfile.TemporaryDirectory() as temp:
        folders = [os.path.join(temp, n) for n in ('original', 'mod')]
        with ProcessPoolExecutor(min(8, os.cpu_count() or 2)) as pool:
            jobs = [[pool.submit(extract, path, folder, modded, step)
                     for step in export_assets.STEPS]
                    for path, folder, modded in
                    zip((original_path, mod_path), folders, (False, True))]
            failed = [[f for j in side for f in j.result()] for side in jobs]
        sheets, other = sheet_changes(*folders)

    out = []

    def section(title, lines, indent='  ', limit=None):
        out.append('')
        out.append('== %s' % title)
        shown = lines if full or not limit else lines[:limit]
        out.extend(indent + x for x in shown or ['none'])
        if len(lines) > len(shown):
            out.append('%s... %d more (--full)' % (indent, len(lines) - len(shown)))

    out.append('%s: %d bytes, SHA-1 %s'
               % (os.path.basename(mod_path), len(new),
                  hashlib.sha1(new).hexdigest()))
    if len(new) > len(old):
        out.append('%d bytes longer than the ROM' % (len(new) - len(old)))

    # literals the tools follow themselves (index.py, the write side of stats)
    followed = {a for a, _ in index.ANCHORS.values()}
    followed |= set(stats.JOB_LITERALS) | set(stats.ABILITY_LITERALS)
    warnings = ['the code reads %s at %08X now, the tools still at %08X: what '
                'they show there is the old copy' % (named[was], now, was)
                for at, was, now in moved
                if was in named and at not in followed]
    warnings = sorted(set(warnings))
    warnings += ['%s: could not be read: %s' % f for f in failed[1]]
    warnings += ['shipped ROM, %s: %s' % f for f in failed[0]]
    section('Warnings', warnings)

    section('Records changed, by sheet',
            ['%-28s %d' % (rel, len(x)) for rel, x in sheets.items()])
    for rel, lines in sheets.items():
        section(rel, lines, limit=LIMIT)
    section('Pictures, maps and music that differ', other, limit=LIMIT)

    section('Addresses in the code that changed',
            ['at %08X: %08X -> %08X%s%s' % (
                at, was, now, '  (%s)' % named[was] if was in named else '',
                '  into a new block' if any(a <= now - B < b
                                            for a, b, _ in blocks) else '')
             for at, was, now in moved])

    inside = {at - B + k for at, _, _ in moved for k in range(4)}
    code = {}
    for a, b in changed:
        if a >= CODE_END or all(i in inside or old[i] == new[i]
                                for i in range(a, b)):
            continue
        k = bisect.bisect_right(starts, B + a) - 1
        code.setdefault(starts[k] if k >= 0 else B, []).append((a, b))
    lines = []
    for start, found in sorted(code.items()):
        lines.append('routine %08X  %s' % (start, told.get(start, '(not in code-map)')))
        for a, b in found:
            lines.append('    %08X  %d bytes' % (B + a, b - a))
            if asm:
                lo, hi = a & ~1, (b + 1) & ~1
                lines += ['      was %s' % x for x in disassemble(old, lo, hi)]
                lines += ['      now %s' % x for x in disassemble(new, lo, hi)]
    section('Code changed: %d routines' % len(code), lines)

    section('New blocks in free space', [
        '%08X  %6d bytes  %s' % (B + a, b - a, 'pointed at from %s' % ', '.join(
            '%08X' % r for r in refs[:4]) + (' ...' if len(refs) > 4 else '')
            if refs else 'nothing points at it')
        for a, b, refs in blocks], limit=None)

    section('Shipped data changed, by block (includes the records above)',
            ['%08X  %7d bytes  %s' % x
             for x in data_blocks(old, changed, named)], limit=40)
    return '\n'.join(out) + '\n'


def main(argv):
    ap = argparse.ArgumentParser(prog='python -m ffta.modreport',
                                 description=__doc__.split('\n')[0])
    ap.add_argument('mod')
    ap.add_argument('-o', '--out')
    ap.add_argument('--rom')
    ap.add_argument('--full', action='store_true')
    ap.add_argument('--asm', action='store_true')
    args = ap.parse_args(argv)
    rom = args.rom or default_rom()
    for path in (rom, args.mod):
        if not os.path.isfile(path):
            raise SystemExit('not found: %s%s' % (
                path, ': ' + MISSING if path == rom else ''))
    text = report(rom, args.mod, args.full, args.asm)
    if args.out:
        with open(args.out, 'w', encoding='utf-8') as f:
            f.write(text)
        print('-> %s' % args.out)
    else:
        sys.stdout.reconfigure(errors='replace')
        print(text, end='')


if __name__ == '__main__':
    main(sys.argv[1:])
