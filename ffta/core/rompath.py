"""Where the ROM is when no path is given: FFTA_ROM, else the copy in rom/."""
import os

NAME = 'Final Fantasy Tactics Advance (USA).gba'
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
HERE = os.path.join(ROOT, 'rom', NAME)
MISSING = 'copy it to rom/%s, or give --rom PATH' % NAME


def default_rom():
    return os.environ.get('FFTA_ROM') or HERE


def take_rom(argv):
    """(ROM path, the other arguments) of a command line with `--rom PATH`."""
    argv = list(argv)
    path = default_rom()
    if '--rom' in argv:
        i = argv.index('--rom')
        path = argv[i + 1]
        del argv[i:i + 2]
    if not os.path.isfile(path):
        raise SystemExit('ROM not found at %s: %s' % (path, MISSING))
    return path, argv
