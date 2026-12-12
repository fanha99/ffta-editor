#!/usr/bin/env python3
"""FFTA's own LZSS-family codec (the one func_0800543C implements).

Written from the documented stream format, not ported from any source:
  header   big-endian u32 = decompressed length
  commands
    c & 0x80   len = ((c>>3)&15)+3          disp = ((c&7)<<8) + b + 1
    c & 0x40   len = (c&63)+1               literal run, len bytes follow
    c & 0x20   len = (c&31)+2               zero fill
    c & 0x10   h = b; len = ((c&15) | ((h>>2)&0x30)) + 4
                                            disp = (((h&63)<<8) | b) + 1
    c == 0     len = b+5;  h = b;           disp = ((h<<8) | b) + 1
    c == 1     len = b+3                    0xFF fill
    c == 2     len = b+3                    zero fill
Back-references copy byte by byte, so they may overlap their own output.

compress() emits the same command set.  Every command it writes is derived from
the decoder above by inverting it bit for bit, and `roundtrip` below asserts
that decompress(compress(x)) == x.  That is the only correctness claim made
here: the streams are accepted by our decoder, which reproduces func_0800543C
on all 162 real tile resources.  A stream this encoder emits has not been run
on hardware or in an emulator.
"""


def decompress(buf, off=0, limit=1 << 22):
    size = int.from_bytes(buf[off:off+4], 'big')
    if size > limit:
        raise ValueError(f"implausible output size {size}")
    p = off + 4
    out = bytearray()

    def backref(disp, length):
        if disp > len(out):
            raise ValueError("back-reference before start of output")
        for _ in range(length):
            out.append(out[-disp])

    while len(out) < size:
        c = buf[p]; p += 1
        if c & 0x80:
            disp = ((c & 7) << 8) + buf[p] + 1; p += 1
            backref(disp, ((c >> 3) & 15) + 3)
        elif c & 0x40:
            n = (c & 63) + 1
            out += buf[p:p+n]; p += n
        elif c & 0x20:
            out += b'\0' * ((c & 31) + 2)
        elif c & 0x10:
            h = buf[p]; p += 1
            n = ((c & 15) | ((h >> 2) & 0x30)) + 4
            disp = (((h & 63) << 8) | buf[p]) + 1; p += 1
            backref(disp, n)
        elif c == 0:
            n = buf[p] + 5; p += 1
            h = buf[p]; p += 1
            disp = ((h << 8) | buf[p]) + 1; p += 1
            backref(disp, n)
        elif c == 1:
            out += b'\xff' * (buf[p] + 3); p += 1
        elif c == 2:
            out += b'\0' * (buf[p] + 3); p += 1
        else:
            raise ValueError(f"unknown command 0x{c:02X} at 0x{p-1:X}")
    return bytes(out[:size]), p - off


# ---------------------------------------------------------------- encoder

MAX_LITERAL = 64            # 0x40 | (n-1)
MAX_SHORT_LEN, MAX_SHORT_DISP = 18, 2048        # 0x80
MAX_MED_LEN, MAX_MED_DISP = 67, 16384           # 0x10
MAX_LONG_LEN, MAX_LONG_DISP = 260, 65536        # 0x00
MAX_FILL = 258              # 0x01 / 0x02 with a count byte


def _emit_match(out, length, disp):
    """The cheapest command that can express (length, disp). Returns True."""
    d = disp - 1
    if length <= MAX_SHORT_LEN and disp <= MAX_SHORT_DISP and length >= 3:
        out.append(0x80 | (((length - 3) & 15) << 3) | ((d >> 8) & 7))
        out.append(d & 0xFF)
    elif length <= MAX_MED_LEN and disp <= MAX_MED_DISP and length >= 4:
        m = length - 4
        out.append(0x10 | (m & 15))
        out.append((((m >> 4) & 3) << 6) | ((d >> 8) & 63))
        out.append(d & 0xFF)
    elif length <= MAX_LONG_LEN and disp <= MAX_LONG_DISP and length >= 5:
        out.append(0x00)
        out.append(length - 5)
        out.append((d >> 8) & 0xFF)
        out.append(d & 0xFF)
    else:
        return False
    return True


def _flush(out, data, start, end):
    """Literal bytes [start, end) as 0x40 runs of at most 64."""
    while start < end:
        n = min(MAX_LITERAL, end - start)
        out.append(0x40 | (n - 1))
        out += data[start:start + n]
        start += n


def _run(data, i, byte):
    n = 0
    while i + n < len(data) and data[i + n] == byte:
        n += 1
    return n


def compress(data, level=3):
    """Compress to FFTA's LZSS. level caps the hash-chain search per position."""
    data = bytes(data)
    out = bytearray(len(data).to_bytes(4, 'big'))
    chains = {}
    pending = 0          # start of the un-emitted literal run
    i = 0
    n = len(data)
    while i < n:
        best_len, best_disp, fill = 0, 0, None

        # runs of 0x00 and 0xFF have dedicated commands and beat any match
        if data[i] == 0:
            r = min(_run(data, i, 0), MAX_FILL)
            if r >= 2:
                best_len, fill = r, 0
        elif data[i] == 0xFF:
            r = min(_run(data, i, 0xFF), MAX_FILL)
            if r >= 3:
                best_len, fill = r, 0xFF

        # longest back-reference
        if i + 3 <= n:
            key = data[i:i + 3]
            cand = chains.get(key)
            if cand:
                lo = i - MAX_LONG_DISP
                for pos in reversed(cand[-level * 16:]):
                    if pos < lo:
                        break
                    disp = i - pos
                    L = 0
                    cap = min(MAX_LONG_LEN, n - i)
                    while L < cap and data[pos + L] == data[i + L]:
                        L += 1
                    # a length must be expressible together with its distance
                    while L >= 3 and not _expressible(L, disp):
                        L -= 1
                    if L > best_len:
                        best_len, best_disp, fill = L, disp, None
                        if L >= cap:
                            break

        if best_len >= 2 and (fill is not None or best_len >= 3):
            _flush(out, data, pending, i)
            if fill == 0:
                if best_len <= 33:
                    out.append(0x20 | (best_len - 2))
                else:
                    out.append(0x02)
                    out.append(best_len - 3)
            elif fill == 0xFF:
                out.append(0x01)
                out.append(best_len - 3)
            else:
                _emit_match(out, best_len, best_disp)
            for k in range(i, i + best_len):
                if k + 3 <= n:
                    chains.setdefault(data[k:k + 3], []).append(k)
            i += best_len
            pending = i
        else:
            if i + 3 <= n:
                chains.setdefault(data[i:i + 3], []).append(i)
            i += 1
    _flush(out, data, pending, n)
    return bytes(out)


def _expressible(length, disp):
    if 3 <= length <= MAX_SHORT_LEN and disp <= MAX_SHORT_DISP:
        return True
    if 4 <= length <= MAX_MED_LEN and disp <= MAX_MED_DISP:
        return True
    if 5 <= length <= MAX_LONG_LEN and disp <= MAX_LONG_DISP:
        return True
    return False


def roundtrip(data, level=3):
    """compress then decompress; raises if the result is not identical."""
    enc = compress(data, level)
    dec, used = decompress(enc)
    if dec != bytes(data):
        raise AssertionError("round-trip mismatch (%d bytes in, %d out)"
                             % (len(data), len(dec)))
    if used != len(enc):
        raise AssertionError("encoder emitted %d bytes, decoder consumed %d"
                             % (len(enc), used))
    return enc
