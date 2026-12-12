#!/usr/bin/env python3
"""Write and apply IPS and BPS patches.

A patch carries only the bytes you changed, so it can be shared without
shipping the game. Prefer BPS: it stores a CRC32 of the source ROM, the target
ROM and the patch itself, so applying it to the wrong file fails loudly instead
of producing a broken ROM. IPS has no checksums at all and cannot address
beyond 16 MiB.

Both writers here are paired with an applier, and `verify` applies what was
just written and byte-compares the result against the intended target. Nothing
in this module reports success without that check having passed.

BPS action stream: a varint per action, `action = x & 3`, `length = (x >> 2) + 1`
    0 SourceRead  copy `length` from source at the current output offset
    1 TargetRead  `length` literal bytes follow
    2 SourceCopy  signed varint delta, then copy from source
    3 TargetCopy  signed varint delta, then copy from target
followed by three little-endian u32 checksums: source, target, patch.
"""
import struct
import sys
import zlib

IPS_MAX = 0xFFFFFF          # three-byte offsets
IPS_EOF = 0x454F46          # the offset that would spell "EOF"


# ------------------------------------------------------------------ varints

def _enc_num(n):
    out = bytearray()
    while True:
        x = n & 0x7F
        n >>= 7
        if n == 0:
            out.append(0x80 | x)
            return bytes(out)
        out.append(x)
        n -= 1


def _dec_num(buf, p):
    data, shift = 0, 1
    while True:
        x = buf[p]; p += 1
        data += (x & 0x7F) * shift
        if x & 0x80:
            return data, p
        shift <<= 7
        data += shift


def _enc_signed(n):
    return _enc_num((abs(n) << 1) | (1 if n < 0 else 0))


def _dec_signed(buf, p):
    v, p = _dec_num(buf, p)
    return (-(v >> 1) if v & 1 else (v >> 1)), p


# ---------------------------------------------------------------------- runs

def _runs(src, dst):
    """(offset, length, same) spans covering dst, comparing against src."""
    n = len(dst)
    m = min(len(src), n)
    spans = []
    i = 0
    while i < m:
        same = src[i] == dst[i]
        j = i
        while j < m and (src[j] == dst[j]) == same:
            j += 1
        spans.append((i, j - i, same))
        i = j
    if n > m:
        spans.append((m, n - m, False))
    return spans


# ----------------------------------------------------------------------- BPS

def make_bps(src, dst, metadata=b''):
    if not isinstance(src, (bytes, bytearray)) or not isinstance(dst, (bytes, bytearray)):
        raise TypeError("src and dst must be bytes")
    body = bytearray()
    body += b'BPS1'
    body += _enc_num(len(src))
    body += _enc_num(len(dst))
    body += _enc_num(len(metadata))
    body += metadata
    for off, length, same in _runs(src, dst):
        while length:
            n = min(length, 1 << 20)
            if same:
                body += _enc_num(((n - 1) << 2) | 0)          # SourceRead
            else:
                body += _enc_num(((n - 1) << 2) | 1)          # TargetRead
                body += dst[off:off + n]
            off += n
            length -= n
    body += struct.pack('<I', zlib.crc32(src) & 0xFFFFFFFF)
    body += struct.pack('<I', zlib.crc32(dst) & 0xFFFFFFFF)
    body += struct.pack('<I', zlib.crc32(bytes(body)) & 0xFFFFFFFF)
    return bytes(body)


def apply_bps(src, patch):
    if patch[:4] != b'BPS1':
        raise ValueError("not a BPS patch")
    if zlib.crc32(patch[:-4]) & 0xFFFFFFFF != struct.unpack_from('<I', patch, len(patch) - 4)[0]:
        raise ValueError("patch checksum mismatch - the patch file is corrupt")
    src_crc, dst_crc = struct.unpack_from('<II', patch, len(patch) - 12)
    p = 4
    src_size, p = _dec_num(patch, p)
    dst_size, p = _dec_num(patch, p)
    meta_size, p = _dec_num(patch, p)
    p += meta_size
    if len(src) != src_size:
        raise ValueError("source is %d bytes, patch expects %d" % (len(src), src_size))
    if zlib.crc32(src) & 0xFFFFFFFF != src_crc:
        raise ValueError("source ROM checksum mismatch - wrong ROM for this patch")
    end = len(patch) - 12
    out = bytearray()
    s_rel = t_rel = 0
    while p < end:
        x, p = _dec_num(patch, p)
        action, length = x & 3, (x >> 2) + 1
        if action == 0:
            out += src[len(out):len(out) + length]
        elif action == 1:
            out += patch[p:p + length]; p += length
        elif action == 2:
            d, p = _dec_signed(patch, p)
            s_rel += d
            out += src[s_rel:s_rel + length]
            s_rel += length
        else:
            d, p = _dec_signed(patch, p)
            t_rel += d
            for _ in range(length):
                out.append(out[t_rel]); t_rel += 1
    if len(out) != dst_size:
        raise ValueError("produced %d bytes, patch declares %d" % (len(out), dst_size))
    if zlib.crc32(bytes(out)) & 0xFFFFFFFF != dst_crc:
        raise ValueError("result checksum mismatch")
    return bytes(out)


# ----------------------------------------------------------------------- IPS

def make_ips(src, dst):
    if len(dst) > IPS_MAX + 1:
        raise ValueError("IPS cannot address past 16 MiB; use BPS")
    if len(dst) < len(src):
        raise ValueError("IPS cannot shrink a file (%d -> %d); use BPS"
                         % (len(src), len(dst)))
    out = bytearray(b'PATCH')
    for off, length, same in _runs(src, dst):
        if same:
            continue
        while length:
            start = off
            n = min(length, 0xFFFF)
            # an offset that spells "EOF" would end the patch early
            if start == IPS_EOF:
                start -= 1
                n = min(n + 1, 0xFFFF)
                if start < 0:
                    raise ValueError("cannot encode a change at offset 0")
            out += start.to_bytes(3, 'big') + n.to_bytes(2, 'big')
            out += dst[start:start + n]
            consumed = start + n - off
            off += consumed
            length -= consumed
    out += b'EOF'
    return bytes(out)


def apply_ips(src, patch):
    if patch[:5] != b'PATCH':
        raise ValueError("not an IPS patch")
    out = bytearray(src)
    p = 5
    while True:
        if patch[p:p + 3] == b'EOF':
            break
        off = int.from_bytes(patch[p:p + 3], 'big'); p += 3
        size = int.from_bytes(patch[p:p + 2], 'big'); p += 2
        if size == 0:                       # RLE record
            count = int.from_bytes(patch[p:p + 2], 'big'); p += 2
            byte = patch[p]; p += 1
            chunk = bytes([byte]) * count
        else:
            chunk = patch[p:p + size]; p += size
        if off + len(chunk) > len(out):
            out += bytes(off + len(chunk) - len(out))
        out[off:off + len(chunk)] = chunk
    return bytes(out)


# -------------------------------------------------------------------- verify

def verify(src, dst, fmt='bps', metadata=b''):
    """Build a patch, apply it, and confirm it reproduces dst exactly."""
    if fmt == 'bps':
        patch = make_bps(src, dst, metadata)
        got = apply_bps(src, patch)
    elif fmt == 'ips':
        patch = make_ips(src, dst)
        got = apply_ips(src, patch)
    else:
        raise ValueError("fmt must be 'bps' or 'ips'")
    if got != bytes(dst):
        raise AssertionError("%s patch does not reproduce the target" % fmt.upper())
    return patch


if __name__ == '__main__':
    if len(sys.argv) >= 4:
        src = open(sys.argv[1], 'rb').read()
        dst = open(sys.argv[2], 'rb').read()
        fmt = 'ips' if sys.argv[3].lower().endswith('.ips') else 'bps'
        patch = verify(src, dst, fmt)
        open(sys.argv[3], 'wb').write(patch)
        print('%s: %d bytes, verified by re-applying it to the source'
              % (sys.argv[3], len(patch)))
    else:
        print('usage: patch.py <original.gba> <modified.gba> <out.bps|out.ips>')
