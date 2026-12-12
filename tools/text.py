#!/usr/bin/env python3
"""FFTA text decoder.

Encoding, derived by frequency analysis and confirmed against known strings:
  0x80 <code>        one character
  0x81 <code>        character from a second bank (0x08 = '&')
  0x40 0x73          space
  0x40 0x3C <n>      kerning adjust, renders as nothing
  0x40 0x3E <n>      wide space
  0x01               switch to single-byte mode: each later byte is <code>+1
  0x00               end of string

Character codes:
  0xB0..0xC9 'A'..'Z'   0xCA..0xE3 'a'..'z'   0x30..0x39 '0'..'9'
  0xE4 '.'  0xEA '?'  0xEB '!'  0xEC ','  0xF4 '\\''  0xFE '-'
"""
import struct, sys

B = 0x08000000
PUNCT = {0xE4: '.', 0xEA: '?', 0xEB: '!', 0xEC: ',', 0xF4: "'", 0xFE: '-'}
BANK1 = {0x08: '&'}


def char(code):
    if 0xB0 <= code <= 0xC9:
        return chr(ord('A') + code - 0xB0)
    if 0xCA <= code <= 0xE3:
        return chr(ord('a') + code - 0xCA)
    if 0x30 <= code <= 0x39:
        return chr(ord('0') + code - 0x30)
    return PUNCT.get(code, f'{{{code:02X}}}')


def decode(rom, addr, limit=4096):
    o = addr - B
    out = []
    single = False
    while limit > 0:
        b = rom[o]
        if b == 0x00:
            break
        if b == 0x80:
            out.append(char(rom[o+1])); o += 2
        elif b == 0x81:
            out.append(BANK1.get(rom[o+1], f'{{81:{rom[o+1]:02X}}}')); o += 2
        elif b == 0x40:
            k = rom[o+1]
            if k == 0x73:
                out.append(' '); o += 2
            elif k in (0x3C, 0x3E):
                out.append(' ' if k == 0x3E else ''); o += 3
            else:
                out.append(f'{{40:{k:02X}}}'); o += 2
        elif b == 0x01:
            single = True; o += 1
        elif single:
            out.append(char(b - 1)); o += 1
        else:
            out.append(f'{{{b:02X}}}'); o += 1
        limit -= 1
    return ''.join(out)


def pointer_table(rom, addr, lo=0x08000000, hi=0x09000000, cap=20000):
    ptrs, prev = [], None
    for n in range(cap):
        off = addr - B + n * 4
        if off + 4 > len(rom):
            break
        v = struct.unpack_from('<I', rom, off)[0]
        if not (lo <= v < hi) or (prev is not None and v < prev):
            break
        ptrs.append(v); prev = v
    return ptrs


if __name__ == '__main__':
    import re, json, os
    rom = open(sys.argv[1], 'rb').read()
    clean = re.compile(r'^[A-Za-z0-9 \'\-,.!?&]*$')
    os.makedirs('assets/text', exist_ok=True)
    total = ok = 0
    for name, addr in (('missions', 0x0855A64C), ('clans', 0x08565F14)):
        ptrs = pointer_table(rom, addr, 0x08500000, 0x08600000)
        strs = [decode(rom, p) for p in ptrs]
        total += len(strs)
        ok += sum(1 for s in strs if clean.match(s))
        json.dump({'table': f'0x{addr:08X}', 'count': len(strs),
                   'strings': strs}, open(f'assets/text/{name}.json', 'w'), indent=1)
        print(f"{name:10s} {len(strs):4d} strings -> assets/text/{name}.json")
    print(f"\nfully decoded: {ok}/{total} ({100*ok/total:.1f}%)")
    print("\nsample:")
    import json as j
    for s in j.load(open('assets/text/missions.json'))['strings'][:6]:
        print(f"   {s!r}")
