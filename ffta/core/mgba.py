#!/usr/bin/env python3
"""Run a GBA image on the mGBA libretro core, without a window.

    python -m ffta.core.mgba frames ROM [--frames N] [--out img.ppm]
        [--demo] [--input FILE] [--sav FILE] [--dump-at F,F]

The arguments and the report line are those of gba-recomp's `recomp frames`,
so the boot tests run on either.  --input is a "gba-input v1" script of
"frame KEYINPUT" lines (active low, held until the next line).  --sav is read
before the first frame and written back after the last.  --dump-at also reports
those frames and writes img_F.ppm for each.  unhandled_swis is always 0: the
core does not report it.

The core is thirdparty/mGBA/libretro/mgba_libretro.dll, or $FFTA_MGBA_CORE.
It keeps its state in globals: one game per process.
"""
import argparse
import ctypes as C
import hashlib
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CORE = os.environ.get('FFTA_MGBA_CORE') or os.path.join(
    ROOT, 'thirdparty', 'mGBA', 'libretro',
    'mgba_libretro' + ('.dll' if os.name == 'nt' else '.so'))
RUNNER = os.path.abspath(__file__)


def command(emulator):
    """The argv prefix for an emulator path: this file needs Python."""
    if emulator.lower().endswith('.py'):
        return [sys.executable, emulator]
    return [emulator]


# libretro.h
ENV_GET_CAN_DUPE, ENV_SET_PIXEL_FORMAT = 3, 10
ENV_GET_INPUT_BITMASKS = 51 | 0x10000
RGB565, XRGB8888 = 2, 1
SAVE_RAM, JOYPAD_MASK = 0, 256
# KEYINPUT bit -> RETRO_DEVICE_ID_JOYPAD_*: A B Select Start Right Left Up
# Down R L
PAD = (8, 0, 2, 3, 7, 6, 4, 5, 11, 10)

# offsets in mGBA's GBASerializedState
STATE_PC, STATE_CPSR, STATE_DISPCNT = 0x5C, 0x60, 0x400


class GameInfo(C.Structure):
    _fields_ = [('path', C.c_char_p), ('data', C.c_void_p),
                ('size', C.c_size_t), ('meta', C.c_char_p)]


ENVIRONMENT = C.CFUNCTYPE(C.c_bool, C.c_uint, C.c_void_p)
VIDEO = C.CFUNCTYPE(None, C.c_void_p, C.c_uint, C.c_uint, C.c_size_t)
AUDIO = C.CFUNCTYPE(None, C.c_int16, C.c_int16)
AUDIO_BATCH = C.CFUNCTYPE(C.c_size_t, C.c_void_p, C.c_size_t)
INPUT_POLL = C.CFUNCTYPE(None)
INPUT_STATE = C.CFUNCTYPE(C.c_int16, C.c_uint, C.c_uint, C.c_uint, C.c_uint)


class Core:
    def __init__(self, path, rom):
        if not os.path.isfile(path):
            raise SystemExit('no mGBA core at %s (see thirdparty/README.md)'
                             % path)
        self.lib = lib = C.CDLL(path)
        lib.retro_get_memory_data.restype = C.c_void_p
        lib.retro_get_memory_data.argtypes = [C.c_uint]
        lib.retro_get_memory_size.restype = C.c_size_t
        lib.retro_get_memory_size.argtypes = [C.c_uint]
        lib.retro_serialize_size.restype = C.c_size_t
        lib.retro_serialize.argtypes = [C.c_void_p, C.c_size_t]
        lib.retro_load_game.restype = C.c_bool
        self.keys = 0x3FF
        self.format = 0
        self.want = False
        self.picture = None
        # the callbacks must stay referenced while the core holds them
        self.callbacks = (
            ENVIRONMENT(self._environment), VIDEO(self._video),
            AUDIO(lambda left, right: None),
            AUDIO_BATCH(lambda data, frames: frames),
            INPUT_POLL(lambda: None), INPUT_STATE(self._input))
        for name, callback in zip(
                ('environment', 'video_refresh', 'audio_sample',
                 'audio_sample_batch', 'input_poll', 'input_state'),
                self.callbacks):
            getattr(lib, 'retro_set_' + name)(callback)
        lib.retro_init()
        with open(rom, 'rb') as f:
            blob = f.read()
        self.rom = C.create_string_buffer(blob, len(blob))
        info = GameInfo(os.fsencode(os.path.abspath(rom)),
                        C.cast(self.rom, C.c_void_p), len(blob), None)
        if not lib.retro_load_game(C.byref(info)):
            raise SystemExit('mGBA cannot load %s' % rom)

    def _environment(self, what, data):
        if what == ENV_SET_PIXEL_FORMAT:
            self.format = C.cast(data, C.POINTER(C.c_int))[0]
            return self.format in (RGB565, XRGB8888)
        if what == ENV_GET_CAN_DUPE:
            C.cast(data, C.POINTER(C.c_bool))[0] = True
            return True
        return what == ENV_GET_INPUT_BITMASKS

    def _video(self, data, width, height, pitch):
        if self.want and data:
            self.picture = (width, height, pitch,
                            C.string_at(data, pitch * height))

    def _input(self, port, device, index, button):
        if port:
            return 0
        held = 0
        for bit, pad in enumerate(PAD):
            if not self.keys >> bit & 1:
                held |= 1 << pad
        return held if button == JOYPAD_MASK else held >> button & 1

    def save_memory(self):
        size = self.lib.retro_get_memory_size(SAVE_RAM)
        return self.lib.retro_get_memory_data(SAVE_RAM), size

    def state(self):
        size = self.lib.retro_serialize_size()
        buf = C.create_string_buffer(size)
        if not self.lib.retro_serialize(buf, size):
            raise SystemExit('mGBA cannot save its state')
        return buf.raw

    def load_state(self, blob):
        """Go back to where `state` was taken."""
        self.lib.retro_unserialize.argtypes = [C.c_char_p, C.c_size_t]
        self.lib.retro_unserialize.restype = C.c_bool
        if not self.lib.retro_unserialize(blob, len(blob)):
            raise SystemExit('mGBA cannot load its state')

    def rgb(self):
        width, height, pitch, data = self.picture
        out = bytearray()
        if self.format == XRGB8888:
            for y in range(height):
                row = data[y * pitch:y * pitch + width * 4]
                for x in range(0, len(row), 4):
                    out += bytes((row[x + 2], row[x + 1], row[x]))
        else:
            five = [v << 3 | v >> 2 for v in range(32)]
            six = [v << 2 | v >> 4 for v in range(64)]
            for y in range(height):
                for p in struct.unpack_from('<%dH' % width, data, y * pitch):
                    out += bytes((five[p >> 11], six[p >> 5 & 63],
                                  five[p & 31]))
        return width, height, bytes(out)


def demo_keys(frame):
    """gba-recomp's --demo: periodic Start, then A taps."""
    phase = frame % 180
    if frame >= 240 and phase < 10:
        return 0x3F7
    if frame >= 240 and 60 <= phase < 70:
        return 0x3FE
    return 0x3FF


def read_input(path):
    with open(path) as f:
        lines = f.read().split('\n')
    if lines[0].strip() != 'gba-input v1':
        raise SystemExit('%s is not a gba-input v1 script' % path)
    return {int(frame): int(mask, 16)
            for frame, mask in (l.split() for l in lines[1:] if l.strip())}


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('verb', choices=('frames',))
    ap.add_argument('rom')
    ap.add_argument('--frames', type=int, default=600)
    ap.add_argument('--out')
    ap.add_argument('--demo', action='store_true')
    ap.add_argument('--input')
    ap.add_argument('--sav')
    ap.add_argument('--dump-at', default='')
    args = ap.parse_args(argv)

    script = read_input(args.input) if args.input else {}
    core = Core(CORE, args.rom)
    saved = b''
    if args.sav and os.path.exists(args.sav):
        with open(args.sav, 'rb') as f:
            saved = f.read()
    if saved:
        address, size = core.save_memory()
        C.memmove(address, saved, min(size, len(saved)))

    marks = {int(f) for f in args.dump_at.split(',') if f}
    held = 0x3FF
    # keys set before the first frame still apply
    for frame in sorted(f for f in script if f <= 0):
        held = script[frame]
    for frame in range(1, args.frames + 1):
        held = script.get(frame, held)
        core.keys = demo_keys(frame) if args.demo else held
        core.want = frame == args.frames or frame in marks
        core.lib.retro_run()
        if not core.want:
            continue
        width, height, rgb = core.rgb()
        state = core.state()
        pc, cpsr = struct.unpack_from('<II', state, STATE_PC)
        dispcnt = struct.unpack_from('<H', state, STATE_DISPCNT)[0]
        print('frames: %d  hash: %s  dispcnt: 0x%04x  pc: 0x%08x  '
              'mode: 0x%02x  unhandled_swis: 0'
              % (frame, hashlib.sha1(rgb).hexdigest()[:16], dispcnt, pc,
                 cpsr & 0x1F))
        if args.out:
            stem, ext = os.path.splitext(args.out)
            path = args.out if frame == args.frames else \
                '%s_%d%s' % (stem, frame, ext)
            with open(path, 'wb') as f:
                f.write(b'P6\n%d %d\n255\n' % (width, height) + rgb)

    if args.sav and saved:
        address, size = core.save_memory()
        with open(args.sav, 'wb') as f:
            f.write(C.string_at(address, min(size, len(saved))))
    sys.stdout.flush()
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
